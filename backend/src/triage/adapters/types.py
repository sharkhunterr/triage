"""What Triage needs from each external service, independent of how it is reached.

Real clients live next to this module; tests use fakes with the same methods
(Constitution VIII). Only the calls listed in contracts/external-services.md exist here.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol


class ServiceError(Exception):
    """A call to an external service failed. ``retryable`` is false for errors that will not
    fix themselves (bad API key, unknown movie). ``missing``: the service answered that what was
    asked for does not exist (HTTP 404), which is an answer, not an outage."""

    def __init__(self, service: str, message: str, *, retryable: bool = True, missing: bool = False) -> None:
        super().__init__(f"{service}: {message}")
        self.service = service
        self.message = message
        self.retryable = retryable
        self.missing = missing


@dataclass(frozen=True)
class RootFolder:
    path: str
    accessible: bool = True
    free_space: int | None = None


@dataclass(frozen=True)
class RadarrMovie:
    id: int
    tmdb_id: int | None
    title: str
    year: int | None
    root_folder_path: str | None
    genres: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    studio: str | None = None
    certification: str | None = None
    original_language: str | None = None
    overview: str | None = None
    poster_url: str | None = None
    has_file: bool = False
    added: datetime | None = None
    imdb_id: str | None = None
    path: str | None = None  # the movie's own folder, where its files are
    runtime: int | None = None  # minutes, the official runtime of the title Radarr holds (TMDB)
    file_name: str | None = None  # the movie file, relative to its folder
    file_runtime_s: int | None = None  # the real length of that file (Radarr's media info)
    other_titles: tuple[str, ...] = ()  # its original and alternative titles (other languages)


@dataclass(frozen=True)
class ExternalIds:
    """The identifiers a title is known by outside any one app (TMDB, IMDb, TVDB)."""

    tmdb: int | None = None
    imdb: str | None = None
    tvdb: int | None = None

    def as_dict(self) -> dict[str, int | str | None]:
        return {"tmdb": self.tmdb, "imdb": self.imdb, "tvdb": self.tvdb}


@dataclass(frozen=True)
class SonarrSeries:
    id: int
    title: str
    year: int | None
    tvdb_id: int | None
    tmdb_id: int | None
    imdb_id: str | None
    path: str | None
    root_folder_path: str | None
    overview: str | None = None
    poster_url: str | None = None
    runtime: int | None = None  # minutes, one episode
    title_slug: str | None = None  # its address in Sonarr's web interface (/series/<slug>)


@dataclass(frozen=True)
class ImportEvent:
    """One file Radarr or Sonarr imported: the movie or the series it belongs to."""

    item_id: int
    date: datetime | None


@dataclass(frozen=True)
class NamingConfig:
    folder_format: str | None  # Radarr movieFolderFormat / Sonarr seriesFolderFormat


@dataclass(frozen=True)
class PlexLibrary:
    id: str
    title: str
    type: str  # movie | show (other kinds are never watched)
    agent: str
    locations: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlexItem:
    """A movie or a show as Plex holds it: what it is matched to, and where its files are."""

    rating_key: str
    library_id: str
    type: str  # movie | show
    title: str
    year: int | None
    guid: str  # plex://movie/…, local://… (unmatched), com.plexapp.agents.*://… (legacy agents)
    ids: ExternalIds
    folders: tuple[str, ...]  # movie: each file's folder; show: the series folder(s)
    duration_ms: int | None = None  # movie: the real length of its file
    files: tuple[str, ...] = ()  # movie: the file names (without their folder)
    thumb: str | None = None  # Plex's own poster path (/library/metadata/…/thumb/…)
    summary: str | None = None

    @property
    def unmatched(self) -> bool:
        return self.guid.startswith("local://") or "agents.none://" in self.guid


@dataclass(frozen=True)
class PlexPart:
    """One media file of a Plex item, as Plex serves it (#44): its id, its download path
    (``/library/parts/{id}/{stamp}/file.ext``) and its length."""

    id: str
    key: str
    duration_ms: int | None


@dataclass(frozen=True)
class PlexPoster:
    """A poster Plex offers for an item (#48): from its agent, a local file, an upload…"""

    rating_key: str  # what selecting it sends back to Plex
    provider: str | None
    selected: bool

    @property
    def local(self) -> bool:
        """A file next to the media (Radarr's poster.jpg, for one)."""
        return (self.provider or "") in (
            "local",
            "com.plexapp.agents.localmedia",
        ) or self.rating_key.startswith("file://")


@dataclass(frozen=True)
class PlexCandidate:
    """A title Plex proposes for a correction (Fix Match search)."""

    guid: str
    title: str
    year: int | None
    score: int | None = None


@dataclass(frozen=True)
class CastMember:
    """An actor of a title, as TMDB lists them (billing order)."""

    name: str
    character: str | None = None
    photo: str | None = None  # TMDB profile path, behind https://image.tmdb.org/t/p/<size>


@dataclass(frozen=True)
class TmdbDetails:
    genres: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    companies: tuple[str, ...] = ()
    certifications: tuple[str, ...] = ()
    original_language: str | None = None
    overview: str | None = None
    title: str | None = None  # in the configured language, when TMDB has a translation
    images: tuple[str, ...] = ()  # backdrop file paths, stills without text first
    wikidata_id: str | None = None  # "Q3286391": where Wikidata and Wikipedia describe the movie
    runtime: int | None = None  # minutes
    poster_url: str | None = None
    year: int | None = None  # of the release date
    cast: tuple[CastMember, ...] = ()  # the first-billed actors (#45)
    imdb_id: str | None = None


@dataclass(frozen=True)
class TmdbHit:
    """A movie found by a TMDB search (#46)."""

    tmdb_id: int
    title: str
    year: int | None = None
    poster_url: str | None = None
    overview: str | None = None


@dataclass(frozen=True)
class WikiFacts:
    types: tuple[str, ...] = ()  # Wikidata "instance of" and "genre", in English: "concert film"…
    extract: str | None = None  # the opening of the Wikipedia article
    url: str | None = None  # the article


@dataclass(frozen=True)
class AiVerdict:
    category: str  # a category key, or "unsure"
    confidence: float
    reasoning: str
    duration_ms: int = 0


@dataclass(frozen=True)
class SeerrRequest:
    id: int
    tmdb_id: int
    status: str
    requested_by: str | None = None
    requested_at: datetime | None = None
    radarr_id: int | None = None  # the Radarr movie the portal sent it to (``media.externalServiceId``)


@dataclass(frozen=True)
class SeerrMedia:
    """A title Seerr marks available (Radarr/Sonarr have it), and whether its Plex link exists: the
    link appears only when Plex holds an item with this very id (#40)."""

    kind: str  # movie | series
    tmdb_id: int | None
    tvdb_id: int | None
    status: str  # available | partially_available
    plex_linked: bool


@dataclass(frozen=True)
class EmailMessage:
    subject: str
    text: str
    html: str
    to: str
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ServiceCheck:
    ok: bool
    detail: str
    latency_ms: int = 0


class Radarr(Protocol):
    async def check(self) -> ServiceCheck: ...
    async def root_folders(self) -> list[RootFolder]: ...
    async def movies(self) -> list[RadarrMovie]: ...
    async def movie(self, movie_id: int) -> RadarrMovie | None: ...
    async def move(self, movie_id: int, root_folder_path: str) -> None: ...
    # the replacement of a wrong title (#49): the entry, its removal keeping every file, the
    # right title added on the same folder (no search), and the rescan that takes the file back
    async def entry(self, movie_id: int) -> dict[str, Any] | None: ...
    async def remove_keeping_files(self, movie_id: int) -> None: ...
    async def lookup(self, tmdb_id: int) -> dict[str, Any] | None: ...
    async def add_at(self, found: dict[str, Any], like: dict[str, Any]) -> RadarrMovie: ...
    async def rescan(self, movie_id: int) -> None: ...
    async def history_since(self, since: datetime) -> list[ImportEvent]: ...
    async def naming_config(self) -> NamingConfig: ...


class Sonarr(Protocol):
    """Read-only: Triage never writes to Sonarr."""

    async def check(self) -> ServiceCheck: ...
    async def root_folders(self) -> list[RootFolder]: ...
    async def series_list(self) -> list[SonarrSeries]: ...
    async def series(self, series_id: int) -> SonarrSeries | None: ...
    async def history_since(self, since: datetime) -> list[ImportEvent]: ...
    async def naming_config(self) -> NamingConfig: ...


class Plex(Protocol):
    """Only the calls of contracts/external-services.md. ``match`` and ``unmatch`` are the only
    writes; nothing calls them before the corrections (user story 2) exist."""

    async def check(self) -> ServiceCheck: ...
    async def server_id(self) -> str: ...
    async def libraries(self) -> list[PlexLibrary]: ...
    async def library_items(self, library_id: str) -> list[PlexItem]: ...
    async def item(self, rating_key: str) -> PlexItem | None: ...
    async def matches(self, rating_key: str, title: str, agent: str) -> list[PlexCandidate]: ...
    async def match(self, rating_key: str, guid: str, name: str, year: int | None) -> None: ...
    async def unmatch(self, rating_key: str) -> None: ...
    async def split(self, rating_key: str) -> None: ...
    async def merge(self, rating_key: str, others: list[str]) -> None: ...
    async def poster(self, rating_key: str) -> tuple[bytes, str] | None: ...
    async def part(self, rating_key: str, folder: str | None = None) -> PlexPart | None: ...
    async def frame(self, part: PlexPart, at_s: int, width: int) -> bytes | None: ...
    async def poster_choices(self, rating_key: str) -> list[PlexPoster]: ...
    async def select_poster(self, rating_key: str, poster: str) -> None: ...
    def web_url(self, rating_key: str, server_id: str) -> str: ...


class Tmdb(Protocol):
    async def check(self) -> ServiceCheck: ...
    async def details(self, tmdb_id: int) -> TmdbDetails: ...
    async def search(self, query: str, year: int | None = None) -> list[TmdbHit]: ...
    async def image(self, url: str) -> bytes | None: ...


class Wiki(Protocol):
    async def check(self) -> ServiceCheck: ...
    async def facts(self, wikidata_id: str) -> WikiFacts: ...


class Ollama(Protocol):
    async def check(self) -> ServiceCheck: ...
    async def models(self) -> list[str]: ...
    async def classify(self, system: str, user: str, category_keys: list[str]) -> AiVerdict: ...


class Seerr(Protocol):
    async def check(self) -> ServiceCheck: ...
    async def request_for(self, tmdb_id: int) -> SeerrRequest | None: ...
    async def movie_requests(self) -> dict[int, SeerrRequest]: ...
    async def plex_server(self) -> bool: ...
    async def available_media(self) -> list[SeerrMedia]: ...


class Mailer(Protocol):
    async def check(self) -> ServiceCheck: ...
    async def send(self, message: EmailMessage) -> None: ...


@dataclass
class Adapters:
    """The services available for one unit of work, built from the current settings.
    Optional services are ``None`` when not configured."""

    radarr: Radarr | None = None
    tmdb: Tmdb | None = None
    ollama: Ollama | None = None
    seerr: Seerr | None = None
    mailer: Mailer | None = None
    wiki: Wiki | None = None
    sonarr: Sonarr | None = None
    plex: Plex | None = None
