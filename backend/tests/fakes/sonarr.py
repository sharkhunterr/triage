from datetime import datetime
from typing import Any

from triage.adapters.types import (
    ImportEvent,
    NamingConfig,
    RootFolder,
    ServiceCheck,
    ServiceError,
    SonarrSeries,
)


class FakeSonarr:
    """A Sonarr library in memory — read-only like the real adapter: there is no write to call."""

    def __init__(self, root_folders: list[str] | None = None) -> None:
        self.folders = [RootFolder(path=p) for p in (root_folders or ["/tv"])]
        self.library: dict[int, SonarrSeries] = {}
        self.history: list[tuple[int, datetime]] = []  # (series id, import date)
        self.naming = NamingConfig("{Series TitleYear}")
        self.calls: list[tuple[str, Any]] = []
        self.down = False

    def add(
        self,
        series_id: int,
        title: str,
        year: int = 2005,
        folder: str = "/tv",
        *,
        tvdb: int | None = None,
        tmdb: int | None = None,
        imdb: str | None = None,
        path: str | None = None,
    ) -> SonarrSeries:
        series = SonarrSeries(
            id=series_id,
            title=title,
            year=year,
            tvdb_id=tvdb if tvdb is not None else series_id * 1000,
            tmdb_id=tmdb,
            imdb_id=imdb,
            path=path or f"{folder}/{title}",
            root_folder_path=folder,
        )
        self.library[series_id] = series
        return series

    def _guard(self, call: str, arg: Any = None) -> None:
        self.calls.append((call, arg))
        if self.down:
            raise ServiceError("Sonarr", "unreachable (ConnectError)")

    async def check(self) -> ServiceCheck:
        if self.down:
            return ServiceCheck(False, "unreachable (ConnectError)")
        return ServiceCheck(True, "Sonarr 4.0.11")

    async def root_folders(self) -> list[RootFolder]:
        self._guard("root_folders")
        return list(self.folders)

    async def series_list(self) -> list[SonarrSeries]:
        self._guard("series_list")
        return list(self.library.values())

    async def series(self, series_id: int) -> SonarrSeries | None:
        self._guard("series", series_id)
        return self.library.get(series_id)

    async def history_since(self, since: datetime) -> list[ImportEvent]:
        self._guard("history_since", since)
        return [ImportEvent(sid, at) for sid, at in self.history if at >= since]

    async def naming_config(self) -> NamingConfig:
        self._guard("naming_config")
        return self.naming
