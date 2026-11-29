"""The Plex match check API (contracts/http-api.md — Settings & connections, Plex tab)."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from triage.api.deps import AdaptersDep, Owner, Settings
from triage.api.settings import ServiceUnavailable
from triage.core.settings import PathMapping
from triage.domain import match_check as mc
from triage.domain.paths import Mapping, normalize, translate
from triage.worker.plex_index import load_index

router = APIRouter(tags=["plex"], dependencies=[Owner])


# ---------------------------------------------------------------------- libraries and path mapping
class PlexLibraryOut(BaseModel):
    id: str
    title: str
    type: str  # movie | show
    agent: str
    watched: bool


class MappingOut(BaseModel):
    plex_prefix: str
    manager_prefix: str


class PreviewItem(BaseModel):
    rating_key: str
    title: str
    year: int | None
    library_id: str


class PreviewBody(BaseModel):
    manager: Literal["radarr", "sonarr"]
    path: str | None = None  # a Radarr/Sonarr folder; none: one of the manager's items is the example
    path_mappings: list[PathMapping] | None = None  # the mappings being edited; none: the saved ones


class PreviewOut(BaseModel):
    path: str | None
    plex_path: str | None
    manager_path: str | None
    mapping: MappingOut | None
    plex_item: PreviewItem | None


@router.get("/plex/libraries", response_model=list[PlexLibraryOut])
async def plex_libraries(settings: Settings, adapters: AdaptersDep) -> list[PlexLibraryOut]:
    if adapters.plex is None:
        raise ServiceUnavailable("Connect Plex first", code="plex_not_configured")
    chosen = set(settings.plex.libraries)
    return [
        PlexLibraryOut(
            id=lib.id, title=lib.title, type=lib.type, agent=lib.agent, watched=not chosen or lib.id in chosen
        )
        for lib in await adapters.plex.libraries()
    ]


async def _example(body: PreviewBody, adapters: AdaptersDep) -> str | None:
    """One folder of the manager, to show the mapping on a real case."""
    if body.manager == "radarr":
        if adapters.radarr is None:
            raise ServiceUnavailable("Connect Radarr first", code="radarr_not_configured")
        paths = [m.path for m in await adapters.radarr.movies()]
    else:
        if adapters.sonarr is None:
            raise ServiceUnavailable("Connect Sonarr first", code="sonarr_not_configured")
        paths = [s.path for s in await adapters.sonarr.series_list()]
    return next((p for p in sorted(p for p in paths if p)), None)


@router.post("/plex/path-preview", response_model=PreviewOut)
async def path_preview(body: PreviewBody, settings: Settings, adapters: AdaptersDep) -> PreviewOut:
    """A Radarr/Sonarr folder translated to Plex and back, and the Plex item found there, if any."""
    if adapters.plex is None:
        raise ServiceUnavailable("Connect Plex first", code="plex_not_configured")
    path = normalize(body.path) if body.path and body.path.strip() else await _example(body, adapters)
    if not path:
        return PreviewOut(path=None, plex_path=None, manager_path=None, mapping=None, plex_item=None)
    source = body.path_mappings if body.path_mappings is not None else settings.path_mappings
    mappings = [Mapping(m.plex_prefix, m.manager_prefix) for m in source]
    plex_path, mapping = translate(path, mappings, to="plex")
    manager_path, _ = translate(plex_path, mappings, to="manager")
    kind = mc.MOVIE if body.manager == "radarr" else mc.SERIES
    index, _ = await load_index(adapters.plex, settings, mc.PLEX_TYPE[kind], max_age=None)
    found = next(iter(index.items_in(plex_path, mc.PLEX_TYPE[kind])), None)
    return PreviewOut(
        path=path,
        plex_path=plex_path,
        manager_path=manager_path,
        mapping=MappingOut(**mapping.as_dict()) if mapping else None,
        plex_item=(
            PreviewItem(
                rating_key=found.rating_key, title=found.title, year=found.year, library_id=found.library_id
            )
            if found
            else None
        ),
    )
