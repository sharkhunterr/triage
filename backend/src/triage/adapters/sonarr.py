"""Sonarr API v3, read-only (contracts/external-services.md): Triage never writes to Sonarr."""

from datetime import datetime
from typing import Any

import httpx

from triage.adapters.http import parse_time, request_json, timed_check
from triage.adapters.types import (
    ImportEvent,
    NamingConfig,
    RootFolder,
    ServiceCheck,
    ServiceError,
    SonarrSeries,
)

SERVICE = "Sonarr"
IMPORTED = "downloadFolderImported"


def _id(value: Any) -> int | None:
    return value if isinstance(value, int) and value > 0 else None


def parse_series(data: dict[str, Any]) -> SonarrSeries:
    return SonarrSeries(
        id=int(data["id"]),
        title=data.get("title") or "?",
        year=data.get("year") or None,
        tvdb_id=_id(data.get("tvdbId")),
        tmdb_id=_id(data.get("tmdbId")),
        imdb_id=data.get("imdbId") or None,
        path=data.get("path") or None,
        root_folder_path=data.get("rootFolderPath") or None,
        overview=data.get("overview") or None,
        poster_url=data.get("remotePoster")
        or next(
            (i.get("remoteUrl") for i in data.get("images") or [] if i.get("coverType") == "poster"), None
        ),
        runtime=_id(data.get("runtime")),
        title_slug=str(data["titleSlug"]) if data.get("titleSlug") else None,
    )


def parse_imports(data: Any, key: str) -> list[ImportEvent]:
    """Import events of a ``history/since`` answer (Radarr: ``movieId``, Sonarr: ``seriesId``)."""
    return [
        ImportEvent(int(record[key]), parse_time(record.get("date")))
        for record in data or []
        if isinstance(record, dict) and record.get("eventType") == IMPORTED and _id(record.get(key))
    ]


def since_param(since: datetime) -> str:
    return since.isoformat().replace("+00:00", "Z")


class SonarrClient:
    def __init__(self, url: str, api_key: str, client: httpx.AsyncClient | None = None) -> None:
        self._client = client or httpx.AsyncClient(timeout=30)
        self._base = url.rstrip("/")
        self._headers = {"X-Api-Key": api_key}

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return await request_json(
            self._client, SERVICE, "GET", f"{self._base}{path}", headers=self._headers, params=params
        )

    async def check(self) -> ServiceCheck:
        async def call() -> str:
            status = await self._get("/api/v3/system/status")
            return f"Sonarr {status.get('version', '?')}"

        return await timed_check(SERVICE, call)

    async def root_folders(self) -> list[RootFolder]:
        return [
            RootFolder(
                path=r["path"], accessible=bool(r.get("accessible", True)), free_space=r.get("freeSpace")
            )
            for r in await self._get("/api/v3/rootfolder") or []
        ]

    async def series_list(self) -> list[SonarrSeries]:
        return [parse_series(s) for s in await self._get("/api/v3/series") or []]

    async def series(self, series_id: int) -> SonarrSeries | None:
        try:
            return parse_series(await self._get(f"/api/v3/series/{int(series_id)}"))
        except ServiceError as exc:
            if exc.message == "not found":
                return None
            raise

    async def history_since(self, since: datetime) -> list[ImportEvent]:
        data = await self._get("/api/v3/history/since", {"date": since_param(since), "eventType": IMPORTED})
        return parse_imports(data, "seriesId")

    async def naming_config(self) -> NamingConfig:
        data = await self._get("/api/v3/config/naming") or {}
        return NamingConfig(data.get("seriesFolderFormat") or None)
