"""The watched Plex libraries, read once into a folder index (research R8). Import checks share a
cached index for five minutes; a scan or a preview reads a fresh one."""

from datetime import datetime, timedelta

from triage.adapters.types import Plex, PlexLibrary, ServiceError
from triage.core import clock
from triage.core.settings import AppSettings
from triage.domain.match_check import LibraryIndex

MAX_AGE = timedelta(minutes=5)

SERVER_ID_AGE = timedelta(minutes=10)

_cache: dict[tuple[str, tuple[str, ...], str], tuple[datetime, LibraryIndex]] = {}
_server_ids: dict[str, tuple[datetime, str]] = {}


def clear_cache() -> None:
    _cache.clear()
    _server_ids.clear()


async def server_id(plex: Plex, settings: AppSettings) -> str | None:
    """The Plex server's id, for the "Open in Plex" links; none while Plex does not answer."""
    now = clock.now()
    cached = _server_ids.get(settings.plex.url)
    if cached is not None and now - cached[0] < SERVER_ID_AGE:
        return cached[1]
    try:
        machine = await plex.server_id()
    except ServiceError:
        return None
    _server_ids[settings.plex.url] = (now, machine)
    return machine


async def watched_libraries(plex: Plex, settings: AppSettings, plex_type: str) -> list[PlexLibrary]:
    """The libraries of this type the check reads: those chosen, or all of them when none is."""
    chosen = set(settings.plex.libraries)
    return [
        lib for lib in await plex.libraries() if lib.type == plex_type and (not chosen or lib.id in chosen)
    ]


async def load_index(
    plex: Plex, settings: AppSettings, plex_type: str, *, max_age: timedelta | None = MAX_AGE
) -> tuple[LibraryIndex, datetime]:
    """The index of the watched libraries of this type and when it was read. ``max_age=None``
    always reads Plex again."""
    key = (settings.plex.url, tuple(settings.plex.libraries), plex_type)
    now = clock.now()
    cached = _cache.get(key)
    if cached is not None and max_age is not None and now - cached[0] < max_age:
        return cached[1], cached[0]
    libraries = await watched_libraries(plex, settings, plex_type)
    items = [item for library in libraries for item in await plex.library_items(library.id)]
    index = LibraryIndex.build(libraries, items)
    _cache[key] = (now, index)
    return index, now
