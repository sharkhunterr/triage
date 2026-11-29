"""Health of the connected services (Plex and Sonarr included, 002 FR-001) and of the categories'
libraries (FR-022h, FR-030)."""

import re
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from triage.adapters.types import Adapters, RootFolder, ServiceCheck, ServiceError
from triage.core import clock
from triage.core.settings import same_folder
from triage.models import Category

CACHE_SECONDS = 60.0


@dataclass
class ServiceState:
    state: str  # ok | down | disabled
    detail: str
    checked_at: datetime | None


class HealthCache:
    """Probes are cached for a minute so the status page never hammers the services."""

    def __init__(self) -> None:
        self._entries: dict[str, tuple[float, ServiceState]] = {}

    async def check(self, adapters: Adapters) -> dict[str, ServiceState]:
        services: dict[str, Any] = {
            "radarr": adapters.radarr,
            "tmdb": adapters.tmdb,
            "ollama": adapters.ollama,
            "seerr": adapters.seerr,
            "smtp": adapters.mailer,
            "sonarr": adapters.sonarr,
            "plex": adapters.plex,
        }
        result: dict[str, ServiceState] = {}
        now = time.monotonic()
        for name, adapter in services.items():
            if adapter is None:
                result[name] = ServiceState("disabled", "", None)
                continue
            cached = self._entries.get(name)
            if cached is not None and now - cached[0] < CACHE_SECONDS:
                result[name] = cached[1]
                continue
            try:
                check: ServiceCheck = await adapter.check()
            except ServiceError as exc:
                check = ServiceCheck(False, exc.message)
            state = ServiceState("ok" if check.ok else "down", check.detail, clock.now())
            self._entries[name] = (now, state)
            result[name] = state
        return result

    def clear(self) -> None:
        self._entries.clear()


def folder_warnings(categories: list[Category], folders: list[RootFolder]) -> list[dict[str, str]]:
    warnings = []
    for category in categories:
        path = category.root_folder_path
        if not path:
            continue
        match = next((f for f in folders if same_folder(f.path, path)), None)
        if match is None:
            warnings.append({"category": category.name, "path": path, "problem": "missing"})
        elif not match.accessible:
            warnings.append({"category": category.name, "path": path, "problem": "inaccessible"})
    return warnings


# ---------------------------------------------------------------------- naming tip (002 US6, R6)
# Plex matches a folder for sure when its name carries the id: "Dune (2021) {tmdb-438631}".
_MOVIE_HINT = re.compile(r"\{\s*(tmdb|imdb)-\{\s*(tmdbid|imdbid)(:[^}]*)?\s*\}\s*\}", re.IGNORECASE)
_SERIES_HINT = re.compile(
    r"\{\s*(tvdb|tmdb|imdb)-\{\s*(tvdbid|tmdbid|imdbid)(:[^}]*)?\s*\}\s*\}", re.IGNORECASE
)
NAMING_HINT = {"radarr": "{tmdb-{TmdbId}}", "sonarr": "{tvdb-{TvdbId}}"}


def has_plex_id_hint(service: str, folder_format: str | None) -> bool:
    """The Radarr movie folder format (or Sonarr series folder format) names the folder with an id
    Plex reads: ``{tmdb-{TmdbId}}``/``{imdb-{ImdbId}}`` for movies, ``{tvdb-{TvdbId}}`` (or TMDB,
    IMDb) for series."""
    if not folder_format:
        return False
    pattern = _MOVIE_HINT if service == "radarr" else _SERIES_HINT
    return pattern.search(folder_format) is not None


async def naming_tips(adapters: Adapters) -> list[dict[str, str]]:
    """A tip per connected manager whose folders lack the id Plex matches on. Only while Plex is
    connected: without it the tip has no purpose. A manager that does not answer gives no tip."""
    if adapters.plex is None:
        return []
    tips: list[dict[str, str]] = []
    for service, manager in (("radarr", adapters.radarr), ("sonarr", adapters.sonarr)):
        if manager is None:
            continue
        try:
            folder_format = (await manager.naming_config()).folder_format
        except ServiceError:
            continue
        if not has_plex_id_hint(service, folder_format):
            tips.append(
                {
                    "key": "naming_hint_missing",
                    "service": service,
                    "detail": folder_format or "",
                    "hint": NAMING_HINT[service],
                }
            )
    return tips
