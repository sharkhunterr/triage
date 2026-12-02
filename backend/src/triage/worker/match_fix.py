"""Corrections in Plex (US2, US4; research R2; Constitution 1.1.0 Principle I).

The only writes Triage makes to Plex: ``match`` (Plex's own Fix Match) and ``unmatch``. Each one is
checked by reading the item again: a correction counts only when Plex now carries the expected
external id; otherwise the item is put back as it was and the correction is recorded as failed.
Every correction keeps the previous match, so it can be undone from the interface.
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from triage.adapters.types import ExternalIds, Plex, PlexCandidate, PlexItem, ServiceError
from triage.core import clock
from triage.core.activity import note, step
from triage.core.settings import AppSettings
from triage.domain import audit
from triage.domain import match_check as mc
from triage.domain.match_judge import MANAGER_WRONG, stored_verdict
from triage.models import MatchCheck, PlexCorrection, WorkItem
from triage.worker import queue
from triage.worker.match import FIXED, IGNORED, OPEN, current_check, enqueue_check
from triage.worker.runner import JobContext

log = logging.getLogger(__name__)

FIX, UNDO = "match_fix", "match_undo"
OWNER, TRIAGE = "owner", "triage"
FIXABLE = (mc.WRONG_MATCH, mc.UNMATCHED)
APPLIED, FAILED, UNDONE, UNDO_FAILED = "applied", "failed", "undone", "undo_failed"
# Plex applies a match in the background: the item is read again for about a minute.
POST_CHECK_WAITS: tuple[float, ...] = (1, 2, 3, 4, 5, 5, 10, 10, 10, 10)

# Why a correction did not happen (shown to the owner, plex.fixError.<code>).
NO_CANDIDATE = "no_candidate"
SEVERAL = "several_candidates"
UNKNOWN_CANDIDATE = "candidate_unknown"
NOT_APPLIED = "not_applied"  # Plex accepted the change but the item kept its match
PLEX_ERROR = "plex_error"
ITEM_GONE = "item_gone"
REVERT_FAILED = "revert_failed"  # the item could not be put back as it was


# ---------------------------------------------------------------------------------- pure helpers
def search_titles(kind: str, ids: ExternalIds) -> list[str]:
    """Plex's Fix Match searches by id: IMDb then TMDB for movies, TVDB then TMDB for series."""
    order = (("imdb", ids.imdb), ("tmdb", ids.tmdb)) if kind == mc.MOVIE else (
        ("tvdb", ids.tvdb), ("tmdb", ids.tmdb),
    )  # fmt: skip
    return [f"{name}-{value}" for name, value in order if value]


def carries(kind: str, expected: ExternalIds, found: ExternalIds) -> bool:
    """The Plex item now carries one of the expected ids (the comparison of the check)."""
    for key in mc.ID_KINDS[kind]:
        ours, theirs = getattr(expected, key), getattr(found, key)
        if ours is not None and theirs is not None and str(ours).casefold() == str(theirs).casefold():
            return True
    return False


def fixable(check: MatchCheck) -> bool:
    """A problem a correction can settle: one Plex item, wrong or unmatched, still open."""
    items = [i for i in check.plex_items if isinstance(i, dict)]
    return (
        check.state == OPEN and check.outcome in FIXABLE and len(items) == 1 and check.superseded_by is None
    )


def label(title: str | None, year: int | None) -> str:
    return f"{title or '?'} ({year})" if year else (title or "?")


# ---------------------------------------------------------------------------------- Plex reads
async def _agent(plex: Plex, library_id: str | None) -> str:
    for library in await plex.libraries():
        if library.id == library_id:
            return library.agent
    return ""


async def candidates(plex: Plex, check: MatchCheck, ids: ExternalIds | None = None) -> list[PlexCandidate]:
    """What Plex's Fix Match finds for the expected ids (or ``ids``: a title the owner defined),
    once each, in search order."""
    item = next(i for i in check.plex_items if isinstance(i, dict))
    rating_key = str(item["rating_key"])
    agent = await _agent(plex, item.get("library_id"))
    found: dict[str, PlexCandidate] = {}
    for title in search_titles(check.kind, ids or ExternalIds(**check.manager_ids)):
        for candidate in await plex.matches(rating_key, title, agent):
            found.setdefault(candidate.guid, candidate)
    return list(found.values())


async def _settled(plex: Plex, rating_key: str, ok: Callable[[PlexItem], bool]) -> PlexItem | None:
    """The item once Plex shows the change, read again for about a minute; none if it never does."""
    for pause in (0.0, *POST_CHECK_WAITS):
        if pause:
            await asyncio.sleep(pause)
        item = await plex.item(rating_key)
        if item is not None and ok(item):
            return item
    return None


async def _put_back(plex: Plex, rating_key: str, guid: str, title: str, year: int | None) -> None:
    if guid.startswith("local://"):
        await plex.unmatch(rating_key)
    else:
        await plex.match(rating_key, guid, title, year)


# ---------------------------------------------------------------------------------- queueing
async def enqueue_fix(
    db: AsyncSession,
    check: MatchCheck,
    actor: str,
    candidate_guid: str | None = None,
    *,
    certain_only: bool = False,
    defined: dict[str, Any] | None = None,
) -> WorkItem | None:
    """Queue a correction of this check, once. ``certain_only``: applied only when Plex finds a
    single title ("Fix all certain" of a scan); otherwise left for the owner without a trace."""
    if await queue.has_open(db, FIX, check_id=check.id):
        return None
    ref: dict[str, Any] = {"check_id": check.id, "actor": actor}
    if candidate_guid:
        ref["candidate_guid"] = candidate_guid
    if certain_only:
        ref["certain_only"] = True
    if defined:
        ref["defined"] = defined  # both apps hold a wrong title: Plex takes this one (#46)
    return await queue.enqueue(db, FIX, ref)


def manager_suspect(check: MatchCheck) -> bool:
    """The evidence says Radarr/Sonarr hold the wrong title (#38): a Plex fix would make it worse."""
    return stored_verdict((check.facts or {}).get("judge")) == MANAGER_WRONG


def auto_fix_allowed(check: MatchCheck, settings: AppSettings) -> bool:
    """Automatic mode corrects alone only a new arrival's wrong or unmatched item, never one the
    owner put back, never what does not match the request, never during a scan (FR-019, FR-022),
    never when Radarr/Sonarr seem to be the wrong side (#38)."""
    return (
        settings.match_check.correction_mode == "fix_auto"
        and fixable(check)
        and not check.request_mismatch
        and not check.auto_fix_blocked
        and not manager_suspect(check)
        and check.trigger != "scan"
        and check.scan_id is None
    )


# ---------------------------------------------------------------------------------- the jobs
async def _audit(
    db: AsyncSession, check: MatchCheck, actor: str, action: str, before: str, after: str, **extra: Any
) -> None:
    await audit.record(
        db,
        actor=actor,
        action=action,
        radarr_id=check.manager_id if check.kind == mc.MOVIE else None,
        from_path=before[:500],
        to_path=after[:500],
        match_check_id=check.id,
        **extra,
    )


async def match_fix_job(ctx: JobContext, item: WorkItem) -> None:
    ref = dict(item.ref)
    check = await ctx.db.get(MatchCheck, int(ref["check_id"]))
    actor = OWNER if ref.get("actor") != TRIAGE else TRIAGE
    plex = ctx.adapters.plex
    if check is None or plex is None:
        return
    note(title=check.manager_title, radarr_id=check.manager_id if check.kind == mc.MOVIE else None)
    mode = ctx.settings.match_check.correction_mode
    allowed = (
        auto_fix_allowed(check, ctx.settings) if actor == TRIAGE else (mode != "report" and fixable(check))
    )
    if not allowed:
        # the owner settled it, a newer check replaced it, or the mode changed meanwhile
        note(outcome="skipped")
        return
    rating_key = str(next(i for i in check.plex_items if isinstance(i, dict))["rating_key"])
    defined = ref.get("defined") if isinstance(ref.get("defined"), dict) else None
    expected = (
        ExternalIds(tmdb=defined.get("tmdb"), imdb=defined.get("imdb"))
        if defined
        else ExternalIds(**check.manager_ids)
    )
    with step("plex_search") as searching:
        before = await plex.item(rating_key)  # Plex down: the job is tried again later
        found = await candidates(plex, check, expected if defined else None) if before is not None else []
        searching.detail = str(len(found))
    if before is None:
        check.facts = {**check.facts, "last_fix_error": ITEM_GONE}
        await enqueue_check(ctx.db, ctx.settings, check.kind, check.manager_id, "recheck")
        note(outcome=FAILED)
        return
    if defined is None and carries(check.kind, expected, before.ids):
        # already right (fixed in Plex meanwhile): a fresh check closes the problem
        await enqueue_check(ctx.db, ctx.settings, check.kind, check.manager_id, "after_fix")
        note(outcome="skipped")
        return

    wanted = ref.get("candidate_guid")
    target: PlexCandidate | None = None
    refusal: str | None = None
    if wanted:
        target = next((c for c in found if c.guid == wanted), None)
        refusal = None if target else UNKNOWN_CANDIDATE
    elif len(found) == 1 or (defined and found):
        target = found[0]  # a defined title: Plex's first answer for its ids
    else:
        refusal = NO_CANDIDATE if not found else SEVERAL
    correction = PlexCorrection(
        match_check_id=check.id,
        rating_key=rating_key,
        previous_guid=before.guid[:300],
        previous_title=before.title[:300],
        previous_year=before.year,
        target_ids=expected.as_dict(),
        new_guid=target.guid[:300] if target else None,
        new_title=target.title[:300] if target else None,
        new_year=target.year if target else None,
        actor=actor,
        state=FAILED,
        error=refusal,
        created_at=clock.now(),
        undone_at=None,
    )
    if refusal is not None:
        if actor == TRIAGE or ref.get("certain_only"):
            # not certain: no change made alone, the problem waits for the owner
            check.facts = {**check.facts, "auto_fix": refusal}
            note(outcome="skipped")
            return
        ctx.db.add(correction)
        check.facts = {**check.facts, "last_fix_error": refusal}
        before_label = label(before.title, before.year)
        await _audit(
            ctx.db, check, actor, "plex_fix_failed", before_label, "", result="failed", detail=refusal
        )
        note(outcome=FAILED)
        return

    assert target is not None
    after: PlexItem | None = None
    detail: str | None = None
    try:
        with step("plex_match"):
            await plex.match(rating_key, target.guid, target.title, target.year)
        with step("plex_verify"):
            after = await _settled(plex, rating_key, lambda i: carries(check.kind, expected, i.ids))
        error = None if after is not None else NOT_APPLIED
    except ServiceError as exc:
        error, detail = PLEX_ERROR, exc.message
    ctx.db.add(correction)
    if after is not None:
        correction.state, correction.error = APPLIED, None
        correction.new_guid = after.guid[:300]
        correction.new_title, correction.new_year = after.title[:300], after.year
        if defined:
            # Plex holds the defined title; Radarr/Sonarr still the wrong one, to fix there (Triage
            # never writes to them): the problem leaves the list, the owner's word kept
            check.state = IGNORED
            check.facts = {**check.facts, "owner_verdict": MANAGER_WRONG, "defined": defined}
        else:
            check.state = FIXED
        action = "plex_define" if defined else "plex_auto_fix" if actor == TRIAGE else "plex_fix"
        await _audit(
            ctx.db, check, actor, action, label(before.title, before.year), label(after.title, after.year)
        )
        await ctx.db.flush()
        await enqueue_check(ctx.db, ctx.settings, check.kind, check.manager_id, "after_fix")
        log.info(
            "plex match corrected",
            extra={"match_check_id": check.id, "rating_key": rating_key, "actor": actor},
        )
        note(outcome=APPLIED)
        return

    # not applied: whatever Plex did is put back, and the reason kept for the owner
    try:
        now = await plex.item(rating_key)
        if now is not None and now.guid != before.guid:
            await _put_back(plex, rating_key, before.guid, before.title, before.year)
    except ServiceError as exc:
        error, detail = REVERT_FAILED, exc.message
    correction.error = error
    check.facts = {**check.facts, "last_fix_error": error}
    await _audit(
        ctx.db,
        check,
        actor,
        "plex_fix_failed",
        label(before.title, before.year),
        label(target.title, target.year),
        result="failed",
        detail=detail or error,
    )
    log.warning("plex match correction failed", extra={"match_check_id": check.id, "error": error})
    note(outcome=FAILED)


async def match_undo_job(ctx: JobContext, item: WorkItem) -> None:
    correction = await ctx.db.get(PlexCorrection, int(item.ref["correction_id"]))
    plex = ctx.adapters.plex
    if correction is None or plex is None or correction.state != APPLIED:
        return
    check = await ctx.db.get(MatchCheck, correction.match_check_id)
    assert check is not None
    note(title=check.manager_title, radarr_id=check.manager_id if check.kind == mc.MOVIE else None)
    actor = str(item.ref.get("actor") or OWNER)
    if correction.action == "poster":  # the poster shown before is selected again (#48)
        from triage.worker.match_poster import undo_poster  # a cycle otherwise

        await undo_poster(ctx, correction, check, actor)
        return
    if correction.action == "split":  # a split is undone by merging its parts back (#43)
        from triage.worker.match_split import undo_split  # a cycle otherwise

        await undo_split(ctx, correction, check, actor)
        return
    previous = correction.previous_guid

    def restored(found: PlexItem) -> bool:
        return found.unmatched if previous.startswith("local://") else found.guid == previous

    error: str | None = None
    detail: str | None = None
    try:
        with step("plex_match"):
            await _put_back(
                plex, correction.rating_key, previous, correction.previous_title, correction.previous_year
            )
        with step("plex_verify"):
            back = await _settled(plex, correction.rating_key, restored)
        if back is None:
            error = NOT_APPLIED
    except ServiceError as exc:
        error, detail = PLEX_ERROR, exc.message
    after = label(correction.new_title, correction.new_year)
    before = label(correction.previous_title, correction.previous_year)
    if error is None:
        correction.state, correction.undone_at, correction.error = UNDONE, clock.now(), None
        if correction.actor == TRIAGE:
            await block_auto_fix(ctx.db, check)
        await _audit(ctx.db, check, actor, "plex_undo", after, before)
        await enqueue_check(ctx.db, ctx.settings, check.kind, check.manager_id, "recheck")
        note(outcome=UNDONE)
        return
    correction.state, correction.error = UNDO_FAILED, error
    await _audit(ctx.db, check, actor, "plex_undo", after, before, result="failed", detail=detail or error)
    note(outcome=UNDO_FAILED)


async def block_auto_fix(db: AsyncSession, check: MatchCheck) -> None:
    """The owner undid an automatic correction: this item is never corrected automatically again."""
    check.auto_fix_blocked = True
    current = await current_check(db, check.kind, check.manager_id)
    if current is not None:
        current.auto_fix_blocked = True
    await db.flush()


async def enqueue_undo(db: AsyncSession, correction: PlexCorrection, actor: str = OWNER) -> WorkItem | None:
    if await queue.has_open(db, UNDO, correction_id=correction.id):
        return None
    return await queue.enqueue(db, UNDO, {"correction_id": correction.id, "actor": actor})
