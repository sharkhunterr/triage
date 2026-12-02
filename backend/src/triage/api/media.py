"""What a title looks like, shared by the movie sorting and the Plex check (#45): its TMDB sheet
(overview, stills, cast with their photos) and still images from its file when Plex has it (#44).
Best effort: without TMDB or Plex, the parts they give are just left out."""

from typing import Annotated

from fastapi import APIRouter, Path, Query, Response
from pydantic import BaseModel

from triage.adapters.types import Adapters, ServiceError
from triage.api.deps import AdaptersDep, Db, Owner, Settings, State
from triage.api.settings import ServiceUnavailable
from triage.core.errors import NotFound
from triage.core.settings import AppSettings
from triage.domain import match_check as mc
from triage.domain.classify import tmdb_details, wiki_facts
from triage.domain.paths import Mapping, normalize, translate
from triage.models import MovieRef
from triage.worker import match_frames
from triage.worker.plex_index import load_index

router = APIRouter(tags=["media"], dependencies=[Owner])

TMDB_IMAGE = "https://image.tmdb.org/t/p"


class CastOut(BaseModel):
    name: str
    character: str | None = None
    photo_url: str | None = None


class WikiOut(BaseModel):
    extract: str | None = None  # the opening of its Wikipedia article
    url: str | None = None
    types: list[str] = []  # what Wikidata says it is: "animated film"…


class TitleSheet(BaseModel):
    tmdb_id: int | None = None
    title: str | None = None
    year: int | None = None
    overview: str | None = None
    runtime: int | None = None  # minutes
    genres: list[str] = []
    poster_url: str | None = None
    images: list[str] = []  # TMDB file paths, to put behind https://image.tmdb.org/t/p/<size>
    cast: list[CastOut] = []
    wiki: WikiOut | None = None


class FrameOut(BaseModel):
    url: str  # Triage's own address of the image, never Plex's
    at_s: int  # where in the file


class FramesOut(BaseModel):
    frames: list[FrameOut]


async def title_sheet(db: Db, adapters: Adapters, settings: AppSettings, tmdb_id: int | None) -> TitleSheet:
    try:
        details = await tmdb_details(db, adapters, tmdb_id, settings.tmdb.language)
        await db.commit()
    except ServiceError:
        details = None
    if details is None:
        return TitleSheet(tmdb_id=tmdb_id)
    try:
        wiki = await wiki_facts(db, adapters, tmdb_id, details)
        await db.commit()
    except ServiceError:
        wiki = None
    return TitleSheet(
        wiki=WikiOut(
            extract=wiki.extract,
            url=wiki.url if (wiki.url or "").startswith("https://") else None,
            types=list(wiki.types),
        )
        if wiki and (wiki.extract or wiki.types)
        else None,
        tmdb_id=tmdb_id,
        title=details.title,
        year=details.year,
        overview=details.overview,
        runtime=details.runtime,
        genres=list(details.genres),
        poster_url=details.poster_url if (details.poster_url or "").startswith("https://") else None,
        images=list(details.images),
        cast=[
            CastOut(
                name=c.name,
                character=c.character,
                photo_url=f"{TMDB_IMAGE}/w185{c.photo}" if c.photo and c.photo.startswith("/") else None,
            )
            for c in details.cast
        ],
    )


async def frames_of(
    adapters: Adapters, settings: AppSettings, state: State, rating_key: str, folder: str | None
) -> FramesOut:
    """The frames of a Plex item's file (the one in ``folder``), taken on the first call."""
    count = settings.match_check.frames
    if count == 0 or adapters.plex is None:
        return FramesOut(frames=[])
    try:
        part = await adapters.plex.part(rating_key, folder)
        if part is None:
            return FramesOut(frames=[])
        frames = await match_frames.frames_for(adapters.plex, state.config.data_dir, part, count)
    except ServiceError as exc:
        raise ServiceUnavailable(f"{exc.service}: {exc.message}") from exc
    return FramesOut(
        frames=[FrameOut(url=f"/api/v1/plex/frames/{part.id}/{count}/{f.index}", at_s=f.at_s) for f in frames]
    )


class TmdbHitOut(BaseModel):
    tmdb_id: int
    title: str
    year: int | None = None
    poster_url: str | None = None
    overview: str | None = None


@router.get("/titles/search", response_model=list[TmdbHitOut])
async def search_titles(
    q: Annotated[str, Query(min_length=1, max_length=200)],
    adapters: AdaptersDep,
    year: Annotated[int | None, Query(ge=1870, le=2100)] = None,
) -> list[TmdbHitOut]:
    """Movies on TMDB by title (#46): to define the title a file really is."""
    if adapters.tmdb is None:
        raise ServiceUnavailable("Connect TMDB first", code="tmdb_not_configured")
    try:
        hits = await adapters.tmdb.search(q.strip(), year)
    except ServiceError as exc:
        raise ServiceUnavailable(f"{exc.service}: {exc.message}") from exc
    return [
        TmdbHitOut(
            tmdb_id=h.tmdb_id,
            title=h.title,
            year=h.year,
            poster_url=h.poster_url if (h.poster_url or "").startswith("https://") else None,
            overview=h.overview,
        )
        for h in hits
    ]


@router.get("/titles/movie/{tmdb_id}", response_model=TitleSheet)
async def movie_title(
    tmdb_id: Annotated[int, Path(ge=1, le=99_999_999)], db: Db, settings: Settings, adapters: AdaptersDep
) -> TitleSheet:
    """A movie's TMDB sheet: overview, stills, the first-billed actors with their photos."""
    return await title_sheet(db, adapters, settings, tmdb_id)


@router.get("/movies/{radarr_id}/media", response_model=TitleSheet)
async def movie_media(radarr_id: int, db: Db, settings: Settings, adapters: AdaptersDep) -> TitleSheet:
    """The TMDB sheet of a Radarr movie, to see at a glance whether Radarr matched the right one."""
    ref = await db.get(MovieRef, radarr_id)
    return await title_sheet(db, adapters, settings, ref.tmdb_id if ref else None)


@router.get("/movies/{radarr_id}/frames", response_model=FramesOut)
async def movie_frames(radarr_id: int, settings: Settings, adapters: AdaptersDep, state: State) -> FramesOut:
    """Still images of a Radarr movie's file, when Plex has it; none otherwise (not downloaded yet,
    not in Plex, Plex not connected)."""
    if adapters.radarr is None or adapters.plex is None or settings.match_check.frames == 0:
        return FramesOut(frames=[])
    try:
        movie = await adapters.radarr.movie(radarr_id)
        if movie is None or not movie.has_file or not movie.path:
            return FramesOut(frames=[])
        mappings = [Mapping(m.plex_prefix, m.manager_prefix) for m in settings.path_mappings]
        folder = normalize(translate(movie.path, mappings, to="plex")[0])
        index, _ = await load_index(adapters.plex, settings, mc.PLEX_TYPE[mc.MOVIE])
    except ServiceError:
        return FramesOut(frames=[])  # best effort: the sheet shows without them
    items = index.items_in(folder, mc.PLEX_TYPE[mc.MOVIE])
    if len(items) != 1:
        return FramesOut(frames=[])
    return await frames_of(adapters, settings, state, items[0].rating_key, folder)


@router.get("/plex/frames/{part_id}/{count}/{index}", response_class=Response)
async def plex_frame(
    part_id: Annotated[int, Path(ge=1, le=999_999_999_999)],
    count: Annotated[int, Path(ge=1, le=30)],
    index: Annotated[int, Path(ge=0, le=29)],
    state: State,
) -> Response:
    """One frame already taken: read from Triage's disk only."""
    path = match_frames.frame_path(state.config.data_dir, part_id, count, index)
    if path is None:
        raise NotFound("No such frame")
    return Response(
        path.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"}
    )
