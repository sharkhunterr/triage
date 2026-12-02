"""Replacing a wrong title in Radarr by the right one (#49; Constitution 2.0.0 Principle I).

Radarr cannot change the title of a movie it holds: the entry is removed (never a file, never an
import exclusion), the right title added on the same folder with the same profile and settings
(no release search: the file is already there), and the folder read again. It counts only when
Radarr then holds the file under the right title; otherwise the previous title is put back the
same way. Only on the owner's action; undone by the reverse replacement.
"""

import asyncio
import logging
from typing import Any

from triage.adapters.types import Radarr, ServiceError
from triage.core import clock
from triage.core.activity import note, skip, step
from triage.domain import match_check as mc
from triage.models import MatchCheck, RadarrReplacement, WorkItem
from triage.worker import match_fix as mf
from triage.worker import queue
from triage.worker.match import FIXED, OPEN, enqueue_check
from triage.worker.runner import JobContext

log = logging.getLogger(__name__)

REPLACE = "match_replace"
UNDO = "match_replace_undo"
FILE_WAITS = (2.0, 5.0, 10.0, 20.0)  # how long Radarr has to find the file again
GONE = "movie_gone"  # the movie left Radarr meanwhile
CHANGED = "changed_meanwhile"  # Radarr no longer holds the wrong title
REFUSED = "add_refused"  # Radarr refused the right title (already in its library?)
PREVIOUS_GONE = "previous_gone"  # the wrong title left TMDB: it could not be put back, so nothing is done
NO_FILE = "file_not_taken"  # Radarr did not find the file under the right title
RESTORE_FAILED = "restore_failed"  # and the previous title could not be added back: to re-add by hand
RADARR_ERROR = "radarr_error"

_ERRORS = {REFUSED, NO_FILE, GONE, CHANGED, RESTORE_FAILED, PREVIOUS_GONE}


async def enqueue_replace(db: Any, check: MatchCheck, tmdb_id: int, actor: str = mf.OWNER) -> WorkItem | None:
    if await queue.has_open(db, REPLACE, check_id=check.id):
        return None
    return await queue.enqueue(db, REPLACE, {"check_id": check.id, "tmdb_id": tmdb_id, "actor": actor})


async def _took_file(radarr: Radarr, movie_id: int) -> bool:
    for pause in (0.0, *FILE_WAITS):
        if pause:
            await asyncio.sleep(pause)
        movie = await radarr.movie(movie_id)
        if movie is not None and movie.has_file:
            return True
    return False


async def swap(
    radarr: Radarr, old_id: int, like: dict[str, Any], tmdb_id: int
) -> tuple[int | None, str | None]:
    """Remove ``old_id`` (files kept), add ``tmdb_id`` on its folder, rescan, check the file is
    taken; on failure the entry described by ``like`` comes back. Both titles are looked up and
    the right one checked absent from Radarr before anything is removed. Returns the new movie
    id and the error, if any."""
    with step("radarr_lookup") as looking:
        try:
            found = await radarr.lookup(tmdb_id)
            previous = like.get("tmdbId")
            back = await radarr.lookup(previous) if isinstance(previous, int) else None
            present = found is not None and any(m.tmdb_id == tmdb_id for m in await radarr.movies())
        except ServiceError as exc:
            looking.detail = exc.message
            raise
    # nothing touched in any of these: the activity says why
    if found is None:
        skip("radarr_remove", "right_title_unknown")
        return None, REFUSED
    if back is None:
        skip("radarr_remove", PREVIOUS_GONE)  # no way back if anything failed
        return None, PREVIOUS_GONE
    if present:
        skip("radarr_remove", "already_in_radarr")
        return None, REFUSED
    with step("radarr_remove"):
        await radarr.remove_keeping_files(old_id)
    try:
        with step("radarr_add"):
            added = await radarr.add_at(found, like)
    except ServiceError as exc:
        return None, await _restore(radarr, back, like, REFUSED if not exc.retryable else RADARR_ERROR)
    with step("radarr_rescan"):
        await radarr.rescan(added.id)
        taken = await _took_file(radarr, added.id)
    if taken:
        return added.id, None
    # the file stays where it is; the previous title comes back on it
    try:
        await radarr.remove_keeping_files(added.id)
    except ServiceError:
        return None, RESTORE_FAILED
    return None, await _restore(radarr, back, like, NO_FILE)


async def _restore(radarr: Radarr, back: dict[str, Any], like: dict[str, Any], error: str) -> str:
    """The previous title back on its folder: ``error`` when it is, RESTORE_FAILED otherwise."""
    try:
        again = await radarr.add_at(back, like)
        await radarr.rescan(again.id)
    except ServiceError:
        log.error(
            "radarr title could not be put back",
            extra={"tmdb_id": back.get("tmdbId"), "path": like.get("path")},
        )
        return RESTORE_FAILED
    return error


async def match_replace_job(ctx: JobContext, item: WorkItem) -> None:
    check = await ctx.db.get(MatchCheck, int(item.ref["check_id"]))
    radarr = ctx.adapters.radarr
    if check is None or radarr is None or check.kind != mc.MOVIE:
        return
    note(title=check.manager_title, radarr_id=check.manager_id)
    tmdb_id = int(item.ref["tmdb_id"])
    actor = mf.OWNER if item.ref.get("actor") != mf.TRIAGE else mf.TRIAGE
    if ctx.settings.match_check.correction_mode == "report":
        note(outcome="skipped")
        return
    like = await radarr.entry(check.manager_id)  # Radarr down: the job is tried again later
    replacement = RadarrReplacement(
        match_check_id=check.id,
        old_movie_id=check.manager_id,
        old_tmdb_id=(like or {}).get("tmdbId"),
        old_title=check.manager_title[:300],
        old_year=check.manager_year,
        new_movie_id=None,
        new_tmdb_id=tmdb_id,
        new_title=None,
        new_year=None,
        folder=str((like or {}).get("path") or check.manager_folder)[:500],
        actor=actor,
        state=mf.FAILED,
        error=None,
        created_at=clock.now(),
        undone_at=None,
    )
    ctx.db.add(replacement)
    before = mf.label(check.manager_title, check.manager_year)
    error: str | None = None
    new_id: int | None = None
    if like is None:
        error = GONE
    elif like.get("tmdbId") != (check.manager_ids or {}).get("tmdb") or like.get("tmdbId") == tmdb_id:
        error = CHANGED
    elif not like.get("path"):
        error = GONE
    else:
        try:
            new_id, error = await swap(radarr, check.manager_id, like, tmdb_id)
        except ServiceError:
            error = RADARR_ERROR  # failed before anything was removed: nothing to put back
    if new_id is not None:
        movie = await radarr.movie(new_id)
        replacement.state = mf.APPLIED
        replacement.new_movie_id = new_id
        replacement.new_title = movie.title[:300] if movie else None
        replacement.new_year = movie.year if movie else None
        if check.state == OPEN:
            check.state = FIXED
        after = mf.label(replacement.new_title, replacement.new_year)
        await mf._audit(ctx.db, check, actor, "radarr_replace", before, after)
        await ctx.db.flush()
        await enqueue_check(ctx.db, ctx.settings, mc.MOVIE, new_id, "after_fix")
        log.info("radarr title replaced", extra={"match_check_id": check.id, "radarr_id": new_id})
        note(outcome=mf.APPLIED)
        return
    replacement.error = error
    check.facts = {**check.facts, "last_replace_error": error if error in _ERRORS else "radarr_error"}
    await mf._audit(ctx.db, check, actor, "radarr_replace_failed", before, "", result="failed", detail=error)
    log.warning("radarr replacement failed", extra={"match_check_id": check.id, "error": error})
    note(outcome=mf.FAILED)


async def enqueue_undo(db: Any, replacement: RadarrReplacement, actor: str) -> WorkItem | None:
    if await queue.has_open(db, UNDO, replacement_id=replacement.id):
        return None
    return await queue.enqueue(db, UNDO, {"replacement_id": replacement.id, "actor": actor})


async def match_replace_undo_job(ctx: JobContext, item: WorkItem) -> None:
    """The reverse replacement: the previous title back on the folder, the file taken again."""
    replacement = await ctx.db.get(RadarrReplacement, int(item.ref["replacement_id"]))
    radarr = ctx.adapters.radarr
    if replacement is None or radarr is None or replacement.state != mf.APPLIED:
        return
    check = await ctx.db.get(MatchCheck, replacement.match_check_id)
    if check is None:
        return
    note(title=replacement.new_title or check.manager_title, radarr_id=replacement.new_movie_id)
    actor = str(item.ref.get("actor") or mf.OWNER)
    after = mf.label(replacement.new_title, replacement.new_year)
    before = mf.label(replacement.old_title, replacement.old_year)
    error: str | None = None
    back_id: int | None = None
    like = await radarr.entry(replacement.new_movie_id or 0)
    if like is None or not replacement.old_tmdb_id:
        error = GONE
    else:
        try:
            back_id, error = await swap(radarr, int(like["id"]), like, replacement.old_tmdb_id)
        except ServiceError as exc:
            error = exc.message
    if back_id is not None:
        replacement.state, replacement.undone_at, replacement.error = mf.UNDONE, clock.now(), None
        await mf._audit(ctx.db, check, actor, "radarr_unreplace", after, before)
        await enqueue_check(ctx.db, ctx.settings, mc.MOVIE, back_id, "recheck")
        note(outcome=mf.UNDONE)
        return
    replacement.state, replacement.error = mf.UNDO_FAILED, error
    await mf._audit(ctx.db, check, actor, "radarr_unreplace", after, before, result="failed", detail=error)
    note(outcome=mf.UNDO_FAILED)
