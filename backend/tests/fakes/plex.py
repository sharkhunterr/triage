from dataclasses import replace
from typing import Any

from triage.adapters.types import (
    ExternalIds,
    PlexCandidate,
    PlexItem,
    PlexLibrary,
    PlexPart,
    PlexPoster,
    ServiceCheck,
    ServiceError,
)

MACHINE = "fake-plex-machine-id"
MOVIES = PlexLibrary("1", "Films", "movie", "tv.plex.agents.movie", ("/data/movies",))
SHOWS = PlexLibrary("2", "Séries", "show", "tv.plex.agents.series", ("/data/tv",))


class FakePlex:
    """A Plex server in memory. Records every call, so tests can prove what was never written.

    Scriptable: ``down`` (outage), ``candidates`` (what a Fix Match search finds, by search title),
    ``titles`` (what an item becomes once matched to a guid), ``ignore_matches`` (the PUT answers
    but the item keeps its match), ``fail_matches`` (Plex refuses the PUT)."""

    def __init__(self) -> None:
        self.libraries_list = [MOVIES, SHOWS]
        self.items: dict[str, PlexItem] = {}
        self.calls: list[tuple[str, Any]] = []
        self.down = False
        self.candidates: dict[str, list[PlexCandidate]] = {}
        self.titles: dict[str, tuple[str, int | None, ExternalIds]] = {}
        self.ignore_matches = False
        self.fail_matches = False
        self.posters: dict[str, tuple[bytes, str]] = {}
        self.parts: dict[str, PlexPart] = {}  # rating key -> the file frames are taken from
        self.no_ffmpeg = False
        self.poster_lists: dict[str, list[PlexPoster]] = {}  # rating key -> the posters offered

    # ------------------------------------------------------------------ seeding
    def add_movie(
        self,
        rating_key: str,
        title: str,
        year: int | None,
        *folders: str,
        guid: str | None = None,
        library: str = "1",
        **ids: Any,
    ) -> PlexItem:
        item = PlexItem(
            rating_key,
            library,
            "movie",
            title,
            year,
            guid or f"plex://movie/{rating_key}",
            ExternalIds(**ids),
            folders,
        )
        self.items[rating_key] = item
        return item

    def add_show(
        self,
        rating_key: str,
        title: str,
        year: int | None,
        folder: str,
        *,
        guid: str | None = None,
        library: str = "2",
        **ids: Any,
    ) -> PlexItem:
        item = PlexItem(
            rating_key,
            library,
            "show",
            title,
            year,
            guid or f"plex://show/{rating_key}",
            ExternalIds(**ids),
            (folder,),
        )
        self.items[rating_key] = item
        return item

    def _guard(self, call: str, arg: Any = None) -> None:
        self.calls.append((call, arg))
        if self.down:
            raise ServiceError("Plex", "unreachable (ConnectError)")

    @property
    def writes(self) -> list[tuple[str, Any]]:
        return [
            (call, arg)
            for call, arg in self.calls
            if call in ("match", "unmatch", "split", "merge", "select_poster")
        ]

    # ------------------------------------------------------------------ reads
    async def check(self) -> ServiceCheck:
        if self.down:
            return ServiceCheck(False, "unreachable (ConnectError)")
        return ServiceCheck(True, "Plex 1.41.3")

    async def server_id(self) -> str:
        self._guard("server_id")
        return MACHINE

    async def libraries(self) -> list[PlexLibrary]:
        self._guard("libraries")
        return list(self.libraries_list)

    async def library_items(self, library_id: str) -> list[PlexItem]:
        self._guard("library_items", library_id)
        return [i for i in self.items.values() if i.library_id == library_id]

    async def item(self, rating_key: str) -> PlexItem | None:
        self._guard("item", rating_key)
        return self.items.get(rating_key)

    async def matches(self, rating_key: str, title: str, agent: str) -> list[PlexCandidate]:
        self._guard("matches", {"rating_key": rating_key, "title": title, "agent": agent})
        return list(self.candidates.get(title, []))

    async def poster_choices(self, rating_key: str) -> list[PlexPoster]:
        self._guard("poster_choices", rating_key)
        return list(self.poster_lists.get(rating_key, []))

    async def select_poster(self, rating_key: str, poster: str) -> None:
        self._guard("select_poster", {"rating_key": rating_key, "poster": poster})
        offered = self.poster_lists.get(rating_key, [])
        if not any(p.rating_key == poster for p in offered):
            raise ServiceError("Plex", "answered HTTP 404", retryable=False, missing=True)
        self.poster_lists[rating_key] = [replace(p, selected=p.rating_key == poster) for p in offered]
        if rating_key in self.posters:  # what Plex now shows
            self.posters[rating_key] = (poster.encode(), "image/jpeg")

    async def part(self, rating_key: str, folder: str | None = None) -> PlexPart | None:
        self._guard("part", {"rating_key": rating_key, "folder": folder})
        return self.parts.get(rating_key)

    async def frame(self, part: PlexPart, at_s: int, width: int) -> bytes | None:
        self._guard("frame", {"part": part.id, "at_s": at_s, "width": width})
        if self.no_ffmpeg:
            raise ServiceError("ffmpeg", "not installed", retryable=False)
        return b"\xff\xd8" + f"{part.id}@{at_s}".encode()

    # ------------------------------------------------------------------ writes
    async def match(self, rating_key: str, guid: str, name: str, year: int | None) -> None:
        self._guard("match", {"rating_key": rating_key, "guid": guid, "name": name, "year": year})
        if self.fail_matches:
            raise ServiceError("Plex", "answered HTTP 500", retryable=False)
        item = self.items.get(rating_key)
        if item is None:
            raise ServiceError("Plex", "not found", retryable=False)
        if self.ignore_matches:
            return
        title, known_year, ids = self.titles.get(guid, (name, year, ExternalIds()))
        self.items[rating_key] = replace(item, guid=guid, title=title, year=known_year, ids=ids)

    async def unmatch(self, rating_key: str) -> None:
        self._guard("unmatch", rating_key)
        item = self.items.get(rating_key)
        if item is None:
            raise ServiceError("Plex", "not found", retryable=False)
        self.items[rating_key] = replace(item, guid=f"local://{rating_key}", ids=ExternalIds())

    async def split(self, rating_key: str) -> None:
        """Like Plex: the item keeps its first folder; each other folder becomes an item of its
        own, not matched yet (Plex's agent matches it a moment later). ``ignore_matches``: no-op."""
        self._guard("split", rating_key)
        item = self.items.get(rating_key)
        if item is None:
            raise ServiceError("Plex", "not found", retryable=False)
        if self.ignore_matches or len(item.folders) < 2:
            return
        self.items[rating_key] = replace(item, folders=item.folders[:1], files=item.files[:1])
        for n, folder in enumerate(item.folders[1:], start=1):
            key = f"{rating_key}{n:02d}"
            name = folder.rstrip("/").rsplit("/", 1)[-1]
            self.items[key] = replace(
                item,
                rating_key=key,
                title=name,
                year=None,
                guid=f"local://{key}",
                ids=ExternalIds(),
                folders=(folder,),
                files=(),
            )

    async def merge(self, rating_key: str, others: list[str]) -> None:
        self._guard("merge", {"rating_key": rating_key, "ids": list(others)})
        item = self.items.get(rating_key)
        if item is None:
            raise ServiceError("Plex", "not found", retryable=False)
        folders = list(item.folders)
        for key in others:
            other = self.items.pop(key, None)
            if other is not None:
                folders += [f for f in other.folders if f not in folders]
        self.items[rating_key] = replace(item, folders=tuple(folders))

    async def poster(self, rating_key: str) -> tuple[bytes, str] | None:
        self._guard("poster", rating_key)
        return self.posters.get(rating_key)

    def web_url(self, rating_key: str, server_id: str) -> str:
        return f"http://plex.test/web/index.html#!/server/{server_id}/details?key=%2Flibrary%2Fmetadata%2F{rating_key}"
