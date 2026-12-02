"""Radarr API v3. Moving a movie only changes its root folder through the movie editor; the
movie entry is never removed or re-added, so request portals keep tracking it (research R2)."""

from datetime import datetime
from typing import Any

import httpx

from triage.adapters.http import parse_time, request_json, timed_check
from triage.adapters.sonarr import IMPORTED, parse_imports, since_param
from triage.adapters.types import (
    ImportEvent,
    NamingConfig,
    RadarrMovie,
    RootFolder,
    ServiceCheck,
    ServiceError,
)

SERVICE = "Radarr"
_REMOVED_FROM_TMDB = "was not found, it may have been removed from TMDb"  # Radarr's lookup answer


def parse_movie(data: dict[str, Any]) -> RadarrMovie:
    language = data.get("originalLanguage") or {}
    poster = data.get("remotePoster") or next(
        (i.get("remoteUrl") for i in data.get("images") or [] if i.get("coverType") == "poster"), None
    )
    return RadarrMovie(
        id=int(data["id"]),
        tmdb_id=data.get("tmdbId") or None,
        title=data.get("title") or "?",
        year=data.get("year") or None,
        root_folder_path=data.get("rootFolderPath"),
        genres=tuple(data.get("genres") or ()),
        keywords=tuple(data.get("keywords") or ()),
        studio=data.get("studio") or None,
        certification=data.get("certification") or None,
        original_language=language.get("name") if isinstance(language, dict) else None,
        overview=data.get("overview") or None,
        poster_url=poster,
        has_file=bool(data.get("hasFile")),
        added=parse_time(data.get("added")),
        imdb_id=data.get("imdbId") or None,
        path=data.get("path") or None,
        runtime=_positive(data.get("runtime")),
        file_name=(data.get("movieFile") or {}).get("relativePath") or None,
        file_runtime_s=parse_run_time(((data.get("movieFile") or {}).get("mediaInfo") or {}).get("runTime")),
        other_titles=_other_titles(data),
    )


def _other_titles(data: dict[str, Any]) -> tuple[str, ...]:
    """The original title and the alternative ones, once each, without the title itself."""
    titles = [data.get("originalTitle")]
    titles += [t.get("title") for t in data.get("alternateTitles") or [] if isinstance(t, dict)]
    own = data.get("title")
    return tuple(dict.fromkeys(t for t in titles if isinstance(t, str) and t and t != own))


def _positive(value: Any) -> int | None:
    return value if isinstance(value, int) and value > 0 else None


def parse_run_time(value: Any) -> int | None:
    """Radarr's media info length, "1:48:12" or "01:48:12.345", in seconds."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parts = [float(p) for p in value.split(":")]
    except ValueError:
        return None
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + part
    return round(seconds) or None


class RadarrClient:
    def __init__(self, url: str, api_key: str, client: httpx.AsyncClient | None = None) -> None:
        self._client = client or httpx.AsyncClient(timeout=30)
        self._base = url.rstrip("/")
        self._headers = {"X-Api-Key": api_key}

    async def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        return await request_json(
            self._client, SERVICE, method, f"{self._base}{path}", headers=self._headers, **kwargs
        )

    async def check(self) -> ServiceCheck:
        async def call() -> str:
            status = await self._call("GET", "/api/v3/system/status")
            return f"Radarr {status.get('version', '?')}"

        return await timed_check(SERVICE, call)

    async def root_folders(self) -> list[RootFolder]:
        data = await self._call("GET", "/api/v3/rootfolder")
        return [
            RootFolder(
                path=r["path"], accessible=bool(r.get("accessible", True)), free_space=r.get("freeSpace")
            )
            for r in data or []
        ]

    async def movies(self) -> list[RadarrMovie]:
        return [parse_movie(m) for m in await self._call("GET", "/api/v3/movie") or []]

    async def movie(self, movie_id: int) -> RadarrMovie | None:
        try:
            return parse_movie(await self._call("GET", f"/api/v3/movie/{movie_id}"))
        except ServiceError as exc:
            if exc.message == "not found":
                return None
            raise

    async def move(self, movie_id: int, root_folder_path: str) -> None:
        # Exactly the editor call of Radarr's own "Move to root folder" — never delete anything.
        await self._call(
            "PUT",
            "/api/v3/movie/editor",
            json={
                "movieIds": [movie_id],
                "rootFolderPath": root_folder_path,
                "moveFiles": True,
                "deleteFiles": False,
                "addImportExclusion": False,
            },
        )

    async def entry(self, movie_id: int) -> dict[str, Any] | None:
        """The movie as Radarr stores it: what a replacement copies (profile, folder, tags…)."""
        try:
            data = await self._call("GET", f"/api/v3/movie/{movie_id}")
        except ServiceError as exc:
            if exc.message == "not found":
                return None
            raise
        return data if isinstance(data, dict) else None

    async def remove_keeping_files(self, movie_id: int) -> None:
        """Write (#49): the entry only — never a file, never an import exclusion."""
        await self._call(
            "DELETE",
            f"/api/v3/movie/{movie_id}",
            params={"deleteFiles": "false", "addImportExclusion": "false"},
        )

    async def lookup(self, tmdb_id: int) -> dict[str, Any] | None:
        """The title as Radarr would add it (its TMDB lookup); None when unknown, including a title
        TMDB removed (Radarr answers HTTP 500 with its MovieNotFoundException then)."""
        try:
            found = await self._call("GET", "/api/v3/movie/lookup/tmdb", params={"tmdbId": tmdb_id})
        except ServiceError as exc:
            if exc.missing or exc.message == "not found" or _REMOVED_FROM_TMDB in exc.message:
                return None
            raise
        return found if isinstance(found, dict) and found.get("tmdbId") == tmdb_id else None

    async def add_at(self, found: dict[str, Any], like: dict[str, Any]) -> RadarrMovie:
        """Write (#49): add the looked-up title on the folder, profile and settings of ``like``,
        without searching for a release: the file already in the folder is the one wanted."""
        payload = {
            **{k: v for k, v in found.items() if k not in ("id", "movieFile", "hasFile")},
            "qualityProfileId": like.get("qualityProfileId"),
            "rootFolderPath": like.get("rootFolderPath"),
            "path": like.get("path"),
            "monitored": bool(like.get("monitored", True)),
            "minimumAvailability": like.get("minimumAvailability") or "released",
            "tags": like.get("tags") or [],
            "addOptions": {"searchForMovie": False, "monitor": "movieOnly"},
        }
        return parse_movie(await self._call("POST", "/api/v3/movie", json=payload))

    async def rescan(self, movie_id: int) -> None:
        """Radarr reads the movie's folder again: the file there is taken back."""
        await self._call("POST", "/api/v3/command", json={"name": "RescanMovie", "movieId": movie_id})

    async def history_since(self, since: datetime) -> list[ImportEvent]:
        """Movies imported since ``since`` (the fallback when no webhook is set up)."""
        data = await self._call(
            "GET", "/api/v3/history/since", params={"date": since_param(since), "eventType": IMPORTED}
        )
        return parse_imports(data, "movieId")

    async def naming_config(self) -> NamingConfig:
        data = await self._call("GET", "/api/v3/config/naming") or {}
        return NamingConfig(data.get("movieFolderFormat") or None)
