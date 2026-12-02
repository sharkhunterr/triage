"""Plex showing another title's poster (#48; Constitution 1.3.0 Principle I).

Typically Radarr held the wrong title and wrote its poster file in the folder; Plex, matched to the
right title, shows that local file. In the "fix" poster mode Triage selects, among the posters Plex
itself offers, its agent's for the matched title; the previous choice is kept for the undo, and an
undone poster is never changed again by Triage. Only when Plex's match is the right one (the
evidence says Radarr/Sonarr is wrong, or the owner said so). Never a file: the poster file stays.
"""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from triage.adapters.types import ServiceError
from triage.core import clock
from triage.core.activity import note, step
from triage.core.settings import AppSettings
from triage.domain import match_check as mc
from triage.domain.match_judge import MANAGER_WRONG, stored_verdict
from triage.models import MatchCheck, PlexCorrection, WorkItem
from triage.worker import match_fix as mf
from triage.worker import queue
from triage.worker.runner import JobContext

log = logging.getLogger(__name__)

POSTER = "match_poster"
NO_POSTER = "no_poster"  # Plex offers no poster of its own for the title


def shows_other_poster(check: MatchCheck) -> bool:
    art = (check.facts or {}).get("artwork")
    return isinstance(art, dict) and art.get("shows") == "manager"


def plex_is_right(check: MatchCheck) -> bool:
    facts = check.facts or {}
    return (
        facts.get("owner_verdict") == MANAGER_WRONG
        or bool(facts.get("defined"))
        or stored_verdict(facts.get("judge")) == MANAGER_WRONG
    )


async def poster_fix_allowed(db: AsyncSession, check: MatchCheck, settings: AppSettings) -> bool:
    items = [i for i in check.plex_items if isinstance(i, dict)]
    if (
        settings.match_check.poster_mode != "fix"
        or len(items) != 1
        or check.superseded_by is not None
        or not shows_other_poster(check)
        or not plex_is_right(check)
    ):
        return False
    # once per item: a poster the owner put back is never changed again by Triage
    done = await db.scalar(
        select(PlexCorrection.id).where(
            PlexCorrection.rating_key == str(items[0]["rating_key"]), PlexCorrection.action == "poster"
        )
    )
    return done is None


async def maybe_fix_poster(db: AsyncSession, check: MatchCheck, settings: AppSettings) -> WorkItem | None:
    if not await poster_fix_allowed(db, check, settings) or await queue.has_open(
        db, POSTER, check_id=check.id
    ):
        return None
    return await queue.enqueue(db, POSTER, {"check_id": check.id})


async def match_poster_job(ctx: JobContext, item: WorkItem) -> None:
    check = await ctx.db.get(MatchCheck, int(item.ref["check_id"]))
    plex = ctx.adapters.plex
    if check is None or plex is None:
        return
    note(title=check.manager_title, radarr_id=check.manager_id if check.kind == mc.MOVIE else None)
    if not await poster_fix_allowed(ctx.db, check, ctx.settings):
        note(outcome="skipped")
        return
    plex_item = next(i for i in check.plex_items if isinstance(i, dict))
    rating_key = str(plex_item["rating_key"])
    title = str(plex_item.get("title") or "?")
    year = plex_item.get("year") if isinstance(plex_item.get("year"), int) else None
    with step("plex_search"):
        offered = await plex.poster_choices(rating_key)  # Plex down: the job is tried again later
    current = next((p for p in offered if p.selected), None)
    target = next((p for p in offered if not p.local and not p.selected), None)
    correction = PlexCorrection(
        match_check_id=check.id,
        rating_key=rating_key,
        previous_guid=(current.rating_key if current else "")[:300],
        previous_title=title[:300],
        previous_year=year,
        target_ids={},
        new_guid=target.rating_key[:300] if target else None,
        new_title=title[:300],
        new_year=year,
        actor=mf.TRIAGE,
        action="poster",
        poster_keys={
            "previous": current.rating_key if current else None,
            "new": target.rating_key if target else None,
        },
        state=mf.FAILED,
        error=None,
        created_at=clock.now(),
        undone_at=None,
    )
    ctx.db.add(correction)
    label = mf.label(title, year)
    error: str | None = None if target else NO_POSTER
    detail: str | None = None
    if target is not None:
        try:
            with step("plex_match"):
                await plex.select_poster(rating_key, target.rating_key)
            with step("plex_verify"):
                now = await plex.poster_choices(rating_key)
                if not any(p.selected and p.rating_key == target.rating_key for p in now):
                    error = mf.NOT_APPLIED
        except ServiceError as exc:
            error, detail = mf.PLEX_ERROR, exc.message
    if error is None:
        correction.state = mf.APPLIED
        check.facts = {**check.facts, "artwork": {**check.facts["artwork"], "fixed": True}}
        await mf._audit(ctx.db, check, mf.TRIAGE, "plex_poster", label, label)
        log.info("plex poster selected", extra={"match_check_id": check.id, "rating_key": rating_key})
        note(outcome=mf.APPLIED)
        return
    correction.error = error
    await mf._audit(
        ctx.db, check, mf.TRIAGE, "plex_poster_failed", label, "", result="failed", detail=detail or error
    )
    note(outcome=mf.FAILED)


async def undo_poster(ctx: JobContext, correction: PlexCorrection, check: MatchCheck, actor: str) -> None:
    """Show again the poster Plex showed before."""
    plex = ctx.adapters.plex
    assert plex is not None
    previous = (correction.poster_keys or {}).get("previous")
    label = mf.label(correction.previous_title, correction.previous_year)
    error: str | None = None
    detail: str | None = None
    if not previous:
        error = mf.NOT_APPLIED
    else:
        try:
            with step("plex_match"):
                await plex.select_poster(correction.rating_key, str(previous))
            with step("plex_verify"):
                now = await plex.poster_choices(correction.rating_key)
                if not any(p.selected and p.rating_key == previous for p in now):
                    error = mf.NOT_APPLIED
        except ServiceError as exc:
            error, detail = mf.PLEX_ERROR, exc.message
    if error is None:
        correction.state, correction.undone_at, correction.error = mf.UNDONE, clock.now(), None
        await mf._audit(ctx.db, check, actor, "plex_poster_undone", label, label)
        note(outcome=mf.UNDONE)
        return
    correction.state, correction.error = mf.UNDO_FAILED, error
    await mf._audit(
        ctx.db, check, actor, "plex_poster_undone", label, label, result="failed", detail=detail or error
    )
    note(outcome=mf.UNDO_FAILED)
