"""Splitting a Plex item that merged two titles (#43; Constitution 1.2.0 Principle I).

When the evidence says Plex joined two different titles, each in its own Radarr/Sonarr folder, the
owner may split the item — Plex's own "Split". Never automatic. The split counts only when the
folder of the check is then an item of its own; it is recorded with the parts it made, so that
undoing it merges them back. Plex's agent then matches each part: the next check tells whether
the part now holds the right title.
"""

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from triage.adapters.types import Plex, PlexItem, ServiceError
from triage.core import clock
from triage.core.activity import note, step
from triage.core.settings import AppSettings
from triage.domain import match_check as mc
from triage.domain.paths import Mapping, is_under, normalize, translate
from triage.models import MatchCheck, PlexCorrection, WorkItem
from triage.worker import match_fix as mf
from triage.worker import queue
from triage.worker.match import FIXED, OPEN, enqueue_check
from triage.worker.plex_index import load_index
from triage.worker.runner import JobContext

log = logging.getLogger(__name__)

SPLIT = "match_split"


def splittable(check: MatchCheck) -> bool:
    """An open merged item whose other folder is another title's, the evidence against Plex."""
    merge = (check.facts or {}).get("merge")
    items = [i for i in check.plex_items if isinstance(i, dict)]
    return (
        check.state == OPEN
        and check.outcome == mc.MERGED
        and check.superseded_by is None
        and len(items) == 1
        and isinstance(merge, dict)
        and merge.get("cause") == mc.PLEX_MERGED
    )


def split_allowed(check: MatchCheck, settings: AppSettings) -> bool:
    return settings.match_check.correction_mode != "report" and splittable(check)


async def enqueue_split(db: AsyncSession, check: MatchCheck) -> WorkItem | None:
    if await queue.has_open(db, SPLIT, check_id=check.id):
        return None
    return await queue.enqueue(db, SPLIT, {"check_id": check.id, "actor": mf.OWNER})


def _folder(check: MatchCheck, settings: AppSettings) -> str:
    """The check's folder as Plex sees it."""
    stored = (check.facts or {}).get("plex_folder")
    if isinstance(stored, str) and stored:
        return normalize(stored)
    mappings = [Mapping(m.plex_prefix, m.manager_prefix) for m in settings.path_mappings]
    return normalize(translate(check.manager_folder, mappings, to="plex")[0])


async def _parts(plex: Plex, settings: AppSettings, kind: str, folders: tuple[str, ...]) -> list[PlexItem]:
    """The items that now hold the merged item's folders, read afresh from Plex."""
    index, _ = await load_index(plex, settings, mc.PLEX_TYPE[kind], max_age=None)
    found: dict[str, PlexItem] = {}
    for folder in folders:
        for item in index.items_in(folder, mc.PLEX_TYPE[kind]):
            found[item.rating_key] = item
    return list(found.values())


async def match_split_job(ctx: JobContext, item: WorkItem) -> None:
    check = await ctx.db.get(MatchCheck, int(item.ref["check_id"]))
    plex = ctx.adapters.plex
    if check is None or plex is None:
        return
    note(title=check.manager_title, radarr_id=check.manager_id if check.kind == mc.MOVIE else None)
    if not split_allowed(check, ctx.settings):
        note(outcome="skipped")  # settled meanwhile, a newer check, or the mode changed
        return
    rating_key = str(next(i for i in check.plex_items if isinstance(i, dict))["rating_key"])
    folder = _folder(check, ctx.settings)
    before = await plex.item(rating_key)  # Plex down: the job is tried again later
    if before is None:
        check.facts = {**check.facts, "last_fix_error": mf.ITEM_GONE}
        await enqueue_check(ctx.db, ctx.settings, check.kind, check.manager_id, "recheck")
        note(outcome=mf.FAILED)
        return
    correction = PlexCorrection(
        match_check_id=check.id,
        rating_key=rating_key,
        previous_guid=before.guid[:300],
        previous_title=before.title[:300],
        previous_year=before.year,
        target_ids=dict(check.manager_ids or {}),
        new_guid=None,
        new_title=None,
        new_year=None,
        actor=mf.OWNER,
        action="split",
        split_keys=None,
        state=mf.FAILED,
        error=None,
        created_at=clock.now(),
        undone_at=None,
    )
    ctx.db.add(correction)

    def alone(parts: list[PlexItem]) -> PlexItem | None:
        # the check's folder is now an item that holds nothing else
        own = [p for p in parts if any(is_under(normalize(f), folder) for f in p.folders)]
        if len(own) == 1 and all(is_under(normalize(f), folder) for f in own[0].folders):
            return own[0]
        return None

    parts: list[PlexItem] = []
    mine: PlexItem | None = None
    error: str | None = None
    detail: str | None = None
    try:
        with step("plex_match"):
            await plex.split(rating_key)
        with step("plex_verify"):
            for pause in (0.0, *mf.POST_CHECK_WAITS):
                if pause:
                    await asyncio.sleep(pause)
                parts = await _parts(plex, ctx.settings, check.kind, before.folders)
                mine = alone(parts)
                if mine is not None:
                    break
        error = None if mine is not None else mf.NOT_APPLIED
    except ServiceError as exc:
        error, detail = mf.PLEX_ERROR, exc.message
    before_label = mf.label(before.title, before.year)
    if mine is not None:
        correction.state = mf.APPLIED
        correction.split_keys = sorted(p.rating_key for p in parts if p.rating_key != rating_key)
        correction.new_guid = mine.guid[:300]
        correction.new_title, correction.new_year = mine.title[:300], mine.year
        check.state = FIXED
        await mf._audit(ctx.db, check, mf.OWNER, "plex_split", before_label, mf.label(mine.title, mine.year))
        await ctx.db.flush()
        await enqueue_check(ctx.db, ctx.settings, check.kind, check.manager_id, "after_fix")
        log.info("plex item split", extra={"match_check_id": check.id, "rating_key": rating_key})
        note(outcome=mf.APPLIED)
        return
    # not applied: whatever parts Plex made are merged back
    made = [p.rating_key for p in parts if p.rating_key != rating_key]
    if made:
        try:
            await plex.merge(rating_key, made)
        except ServiceError as exc:
            error, detail = mf.REVERT_FAILED, exc.message
    correction.error = error
    check.facts = {**check.facts, "last_fix_error": error}
    await mf._audit(
        ctx.db,
        check,
        mf.OWNER,
        "plex_split_failed",
        before_label,
        "",
        result="failed",
        detail=detail or error,
    )
    log.warning("plex split failed", extra={"match_check_id": check.id, "error": error})
    note(outcome=mf.FAILED)


async def undo_split(ctx: JobContext, correction: PlexCorrection, check: MatchCheck, actor: str) -> None:
    """Merge the parts of a split back into the item, and check that it holds them again."""
    plex = ctx.adapters.plex
    assert plex is not None
    keys = [str(k) for k in (correction.split_keys or [])]
    error: str | None = None
    detail: str | None = None
    try:
        with step("plex_match"):
            await plex.merge(correction.rating_key, keys)
        with step("plex_verify"):
            back = await plex.item(correction.rating_key)
            if back is None or len(back.folders) < 2:
                error = mf.NOT_APPLIED
    except ServiceError as exc:
        error, detail = mf.PLEX_ERROR, exc.message
    after = mf.label(correction.new_title, correction.new_year)
    before = mf.label(correction.previous_title, correction.previous_year)
    if error is None:
        correction.state, correction.undone_at, correction.error = mf.UNDONE, clock.now(), None
        await mf._audit(ctx.db, check, actor, "plex_unsplit", after, before)
        await enqueue_check(ctx.db, ctx.settings, check.kind, check.manager_id, "recheck")
        note(outcome=mf.UNDONE)
        return
    correction.state, correction.error = mf.UNDO_FAILED, error
    await mf._audit(
        ctx.db, check, actor, "plex_unsplit", after, before, result="failed", detail=detail or error
    )
    note(outcome=mf.UNDO_FAILED)
