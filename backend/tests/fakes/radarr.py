from dataclasses import replace
from datetime import datetime
from typing import Any

from triage.adapters.types import (
    ImportEvent,
    NamingConfig,
    RadarrMovie,
    RootFolder,
    ServiceCheck,
    ServiceError,
)


class FakeRadarr:
    """A Radarr library in memory. Records every call so tests can prove what never happened
    (no delete, no re-add)."""

    def __init__(self, root_folders: list[str] | None = None) -> None:
        self.folders = [
            RootFolder(path=p)
            for p in (root_folders or ["/media/intake", "/media/films", "/media/animation"])
        ]
        self.library: dict[int, RadarrMovie] = {}
        self.history: list[tuple[int, datetime]] = []  # (movie id, import date)
        self.naming = NamingConfig("{Movie Title} ({Release Year})")
        self.calls: list[tuple[str, Any]] = []
        self.down = False
        self.ignore_moves = False
        self.fail_moves = False
        # replacements (#49): what TMDB knows by id, the folders whose file a rescan finds, and
        # titles Radarr refuses to add (already in its library elsewhere)
        self.catalog: dict[int, tuple[str, int | None]] = {}
        self.files_on_disk: set[str] = set()
        self.refuse_add: set[int] = set()
        self.profiles: dict[int, int] = {}  # movie id -> its quality profile

    def add(self, movie_id: int, title: str, folder: str = "/media/intake", **fields: Any) -> RadarrMovie:
        year = fields.pop("year", 2000)
        movie = RadarrMovie(
            id=movie_id,
            tmdb_id=fields.pop("tmdb_id", movie_id * 10),
            title=title,
            year=year,
            root_folder_path=folder,
            path=fields.pop("path", f"{folder}/{title} ({year})"),
            **{k: tuple(v) if isinstance(v, list) else v for k, v in fields.items()},
        )
        self.library[movie_id] = movie
        return movie

    def _guard(self, call: str, arg: Any = None) -> None:
        self.calls.append((call, arg))
        if self.down:
            raise ServiceError("Radarr", "unreachable (ConnectError)")

    async def check(self) -> ServiceCheck:
        if self.down:
            return ServiceCheck(False, "unreachable (ConnectError)")
        return ServiceCheck(True, "Radarr 6.2.1")

    async def root_folders(self) -> list[RootFolder]:
        self._guard("root_folders")
        return list(self.folders)

    async def movies(self) -> list[RadarrMovie]:
        self._guard("movies")
        return list(self.library.values())

    async def movie(self, movie_id: int) -> RadarrMovie | None:
        self._guard("movie", movie_id)
        return self.library.get(movie_id)

    async def move(self, movie_id: int, root_folder_path: str) -> None:
        self._guard(
            "move", {"movieIds": [movie_id], "rootFolderPath": root_folder_path, "deleteFiles": False}
        )
        if self.fail_moves:
            raise ServiceError("Radarr", "answered HTTP 503")
        if movie_id not in self.library:
            raise ServiceError("Radarr", "not found", retryable=False)
        if not self.ignore_moves:
            self.library[movie_id] = replace(self.library[movie_id], root_folder_path=root_folder_path)

    async def entry(self, movie_id: int) -> dict[str, Any] | None:
        self._guard("entry", movie_id)
        movie = self.library.get(movie_id)
        if movie is None:
            return None
        return {
            "id": movie.id,
            "tmdbId": movie.tmdb_id,
            "title": movie.title,
            "path": movie.path,
            "rootFolderPath": movie.root_folder_path,
            "qualityProfileId": self.profiles.get(movie_id, 4),
            "monitored": True,
            "minimumAvailability": "released",
            "tags": [7],
        }

    async def remove_keeping_files(self, movie_id: int) -> None:
        self._guard("remove_keeping_files", movie_id)
        if self.library.pop(movie_id, None) is None:
            raise ServiceError("Radarr", "not found", retryable=False)

    async def lookup(self, tmdb_id: int) -> dict[str, Any] | None:
        self._guard("lookup", tmdb_id)
        if tmdb_id not in self.catalog:
            return None
        title, year = self.catalog[tmdb_id]
        return {"tmdbId": tmdb_id, "title": title, "year": year}

    async def add_at(self, found: dict[str, Any], like: dict[str, Any]) -> RadarrMovie:
        tmdb_id = int(found["tmdbId"])
        self._guard(
            "add_at", {"tmdb_id": tmdb_id, "path": like.get("path"), "profile": like.get("qualityProfileId")}
        )
        if tmdb_id in self.refuse_add or any(m.tmdb_id == tmdb_id for m in self.library.values()):
            raise ServiceError("Radarr", "answered HTTP 400", retryable=False)
        title, year = self.catalog[tmdb_id]
        new_id = max([*self.library, 100]) + 1
        movie = RadarrMovie(
            id=new_id,
            tmdb_id=tmdb_id,
            title=title,
            year=year,
            root_folder_path=like.get("rootFolderPath"),
            path=like.get("path"),
            has_file=False,
        )
        self.library[new_id] = movie
        self.profiles[new_id] = int(like.get("qualityProfileId") or 0)
        return movie

    async def rescan(self, movie_id: int) -> None:
        self._guard("rescan", movie_id)
        movie = self.library.get(movie_id)
        if movie is not None and movie.path in self.files_on_disk:
            self.library[movie_id] = replace(movie, has_file=True)

    async def history_since(self, since: datetime) -> list[ImportEvent]:
        self._guard("history_since", since)
        return [ImportEvent(mid, at) for mid, at in self.history if at >= since]

    async def naming_config(self) -> NamingConfig:
        self._guard("naming_config")
        return self.naming

    @property
    def moves(self) -> list[dict[str, Any]]:
        return [arg for call, arg in self.calls if call == "move"]
