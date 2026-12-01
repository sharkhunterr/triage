"""Seerr's Plex links (#40): what Seerr marks available, and whether Plex holds it under that id.

A title available in Seerr (Radarr/Sonarr have it) without its "Play on Plex" link means Plex holds
no item with that id: a wrong match, an unidentified item, or files not picked up yet. Each poll
hour, those titles get a Plex match check of their own, without a whole scan. The link also shows
as a fact on each check. Read-only towards Seerr (Constitution I); only when Seerr's media server
is Plex.
"""

import logging
from datetime import datetime, timedelta

from triage.adapters.types import Seerr, SeerrMedia, SeerrRequest, ServiceError
from triage.core import clock
from triage.core.settings import AppSettings
from triage.domain import match_check as mc
from triage.models import Setting
from triage.worker.runner import JobContext

log = logging.getLogger(__name__)

INDEX_AGE = timedelta(minutes=10)  # one read serves the checks of a scan or a burst of imports
EVERY = timedelta(hours=1)  # how often the missing links are looked for
RECHECK_AFTER = timedelta(days=1)  # a check that found nothing wrong is looked at again at most daily
CURSOR_KEY = "seerr_plex_links"

Index = dict[tuple[str, str, int], SeerrMedia]
Requests = dict[int, SeerrRequest]
_cache: dict[str, tuple[datetime, Index | None]] = {}
_requests: dict[str, tuple[datetime, Requests]] = {}


def clear_cache() -> None:
    _cache.clear()
    _requests.clear()


async def request_index(
    seerr: Seerr | None, settings: AppSettings, *, max_age: timedelta | None = INDEX_AGE
) -> Requests | None:
    """Each requested movie's latest request, by TMDB id: one read serves a whole scan (``max_age``
    none: read now). None without Seerr or while it does not answer (a check never waits for it)."""
    if seerr is None:
        return None
    now = clock.now()
    cached = _requests.get(settings.seerr.url)
    if cached is not None and max_age is not None and now - cached[0] < max_age:
        return cached[1]
    try:
        found = await seerr.movie_requests()
    except ServiceError as exc:
        log.warning("request portal unavailable for the match check", extra={"error": exc.message})
        return None
    _requests[settings.seerr.url] = (now, found)
    return found


async def seerr_index(
    seerr: Seerr | None, settings: AppSettings, *, max_age: timedelta | None = INDEX_AGE
) -> Index | None:
    """Seerr's available titles by (kind, id kind, id); none without Seerr, when its media server is
    not Plex, or while it does not answer (a check never waits for Seerr)."""
    if seerr is None:
        return None
    now = clock.now()
    cached = _cache.get(settings.seerr.url)
    if cached is not None and max_age is not None and now - cached[0] < max_age:
        return cached[1]
    try:
        index: Index | None = None
        if await seerr.plex_server():
            index = {}
            for media in await seerr.available_media():
                if media.tmdb_id:
                    index[(media.kind, "tmdb", media.tmdb_id)] = media
                if media.tvdb_id:
                    index[(media.kind, "tvdb", media.tvdb_id)] = media
    except ServiceError as exc:
        log.warning("Seerr's Plex links unavailable", extra={"error": exc.message})
        return None
    _cache[settings.seerr.url] = (now, index)
    return index


def lookup(index: Index | None, item: mc.ManagerItem) -> SeerrMedia | None:
    """The title in Seerr: a movie by its TMDB id, a series by its TVDB id, else its TMDB id."""
    if not index:
        return None
    if item.kind == mc.MOVIE:
        return index.get((mc.MOVIE, "tmdb", item.ids.tmdb)) if item.ids.tmdb else None
    if item.ids.tvdb and (found := index.get((mc.SERIES, "tvdb", item.ids.tvdb))):
        return found
    return index.get((mc.SERIES, "tmdb", item.ids.tmdb)) if item.ids.tmdb else None


async def poll_seerr_links(ctx: JobContext) -> None:
    """Once an hour: each title available in Seerr without its Plex link gets a check, unless it is
    already an open problem or was checked within the day."""
    from triage.worker.match import OPEN, current_check, enqueue_check  # a cycle otherwise

    settings, adapters = ctx.settings, ctx.adapters
    if not settings.match_check.enabled or adapters.plex is None or adapters.seerr is None:
        return
    row = await ctx.db.get(Setting, CURSOR_KEY)
    last = datetime.fromisoformat(row.value["at"]) if row and isinstance(row.value, dict) else None
    now = clock.now()
    if last is not None and now - last < EVERY:
        return
    index = await seerr_index(adapters.seerr, settings, max_age=None)
    unlinked = {m for m in (index or {}).values() if not m.plex_linked}
    queued = 0
    try:
        if any(m.kind == mc.MOVIE for m in unlinked) and adapters.radarr is not None:
            by_tmdb = {m.tmdb_id: m.id for m in await adapters.radarr.movies() if m.tmdb_id}
            targets = [(mc.MOVIE, by_tmdb.get(m.tmdb_id or -1)) for m in unlinked if m.kind == mc.MOVIE]
        else:
            targets = []
        if any(m.kind == mc.SERIES for m in unlinked) and adapters.sonarr is not None:
            series = await adapters.sonarr.series_list()
            by_tvdb = {s.tvdb_id: s.id for s in series if s.tvdb_id}
            by_tmdb_tv = {s.tmdb_id: s.id for s in series if s.tmdb_id}
            targets += [
                (mc.SERIES, by_tvdb.get(m.tvdb_id or -1) or by_tmdb_tv.get(m.tmdb_id or -1))
                for m in unlinked
                if m.kind == mc.SERIES
            ]
    except ServiceError as exc:
        log.warning("Seerr's Plex links: Radarr/Sonarr unavailable", extra={"error": exc.message})
        return
    for kind, manager_id in targets:
        if manager_id is None:
            continue  # in Seerr, not in Radarr/Sonarr (removed since): nothing to check
        current = await current_check(ctx.db, kind, manager_id)
        if current is not None and (current.state == OPEN or now - current.checked_at < RECHECK_AFTER):
            continue
        if await enqueue_check(ctx.db, settings, kind, manager_id, "seerr") is not None:
            queued += 1
    value = {"at": now.isoformat(), "unlinked": len(unlinked), "queued": queued}
    if row is None:
        ctx.db.add(Setting(key=CURSOR_KEY, value=value))
    else:
        row.value = value
    await ctx.db.flush()
    if queued:
        log.info("Seerr's missing Plex links queued checks", extra={"queued": queued})
