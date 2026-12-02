"""Demo mode (``TRIAGE_DEMO=1``): Triage runs against an in-memory Radarr/TMDB library, and a
Plex and a Sonarr for the Plex match check.

Used by the end-to-end tests and to try Triage without connecting anything. Nothing here
reaches the network.
"""

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from triage.adapters.types import (
    Adapters,
    EmailMessage,
    ExternalIds,
    ImportEvent,
    NamingConfig,
    PlexCandidate,
    PlexItem,
    PlexLibrary,
    PlexPart,
    PlexPoster,
    RadarrMovie,
    RootFolder,
    SeerrMedia,
    SeerrRequest,
    ServiceCheck,
    ServiceError,
    SonarrSeries,
    TmdbDetails,
    TmdbHit,
)
from triage.core.settings import (
    AppSettings,
    PathMapping,
    load_settings,
    save_settings,
)

INTAKE = "/movies/Nouveaux"
FILMS = "/movies/Films"
ANIMATION = "/movies/Dessins animés"
ADDED = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)  # the demo library's « now »


@dataclass(frozen=True)
class Sample:
    id: int
    title: str
    year: int
    folder: str
    genres: tuple[str, ...]
    companies: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    overview: str = ""


SAMPLES = (
    Sample(
        1,
        "Toy Story",
        1995,
        INTAKE,
        ("Animation", "Family", "Comedy"),
        ("Pixar",),
        ("toy", "computer animation"),
        "Woody, a cowboy doll, feels threatened when a new spaceman toy arrives.",
    ),
    Sample(
        2,
        "Heat",
        1995,
        INTAKE,
        ("Crime", "Drama", "Thriller"),
        ("Warner Bros. Pictures",),
        ("heist",),
        "A detective tracks a crew of professional thieves in Los Angeles.",
    ),
    Sample(
        3,
        "Perfect Blue",
        1997,
        INTAKE,
        ("Animation", "Thriller"),
        ("Madhouse",),
        ("psychological thriller",),
        "A pop singer turned actress starts losing her grip on reality.",
    ),
    Sample(
        4,
        "Who Framed Roger Rabbit",
        1988,
        INTAKE,
        ("Animation", "Comedy", "Crime"),
        ("Touchstone Pictures",),
        ("live action and animation",),
        "A detective investigates a murder in a world where cartoons are real.",
    ),
    Sample(
        5,
        "Coco",
        2017,
        INTAKE,
        ("Animation", "Family", "Fantasy"),
        ("Pixar",),
        ("day of the dead",),
        "A boy who dreams of music journeys into the Land of the Dead.",
    ),
    Sample(
        10,
        "Spirited Away",
        2001,
        FILMS,
        ("Animation", "Family", "Fantasy"),
        ("Studio Ghibli",),
        ("anime",),
        "A girl wanders into a world of spirits.",
    ),
    Sample(
        11,
        "Inception",
        2010,
        FILMS,
        ("Action", "Science Fiction"),
        ("Legendary Pictures",),
        ("dream",),
        "A thief enters people's dreams to steal their secrets.",
    ),
    Sample(
        12,
        "Up",
        2009,
        ANIMATION,
        ("Animation", "Adventure"),
        ("Pixar",),
        (),
        "An old man ties balloons to his house and flies away.",
    ),
)


class DemoRadarr:
    def __init__(self) -> None:
        self.folders = [RootFolder(INTAKE), RootFolder(FILMS), RootFolder(ANIMATION)]
        self.library = {
            s.id: RadarrMovie(
                id=s.id,
                tmdb_id=s.id * 100,
                title=s.title,
                year=s.year,
                root_folder_path=s.folder,
                genres=s.genres,
                keywords=s.keywords,
                studio=s.companies[0] if s.companies else None,
                overview=s.overview,
                added=ADDED - timedelta(days=s.id, hours=s.id * 3),
                path=f"{s.folder}/{s.title} ({s.year})",
                # Heat: its runtime and its file's length tell that Plex, not Radarr, is wrong
                runtime=170 if s.id == 2 else None,
                file_name=f"{s.title} ({s.year}).mkv" if s.id == 2 else None,
                file_runtime_s=170 * 60 if s.id == 2 else None,
            )
            for s in SAMPLES
        }

    async def check(self) -> ServiceCheck:
        return ServiceCheck(True, "Radarr (demo)")

    async def root_folders(self) -> list[RootFolder]:
        return list(self.folders)

    async def movies(self) -> list[RadarrMovie]:
        return list(self.library.values())

    async def movie(self, movie_id: int) -> RadarrMovie | None:
        return self.library.get(movie_id)

    async def entry(self, movie_id: int) -> dict[str, Any] | None:
        return None  # the demo never replaces a title

    async def remove_keeping_files(self, movie_id: int) -> None:
        raise ServiceError("Radarr", "not available in the demo", retryable=False)

    async def lookup(self, tmdb_id: int) -> dict[str, Any] | None:
        return None

    async def add_at(self, found: dict[str, Any], like: dict[str, Any]) -> RadarrMovie:
        raise ServiceError("Radarr", "not available in the demo", retryable=False)

    async def rescan(self, movie_id: int) -> None:
        return None

    async def move(self, movie_id: int, root_folder_path: str) -> None:
        if movie_id not in self.library:
            raise ServiceError("Radarr", "not found", retryable=False)
        self.library[movie_id] = replace(self.library[movie_id], root_folder_path=root_folder_path)

    async def history_since(self, since: datetime) -> list[ImportEvent]:
        return []

    async def naming_config(self) -> NamingConfig:
        return NamingConfig("{Movie Title} ({Release Year})")


class DemoSeerr:
    """The intake movies were asked for by the household — the library's older ones by no one."""

    REQUESTERS = ("Alice", "Léo", "Maman", "Hugo")

    def __init__(self, library: dict[int, RadarrMovie]) -> None:
        self.requests = {
            movie.tmdb_id: SeerrRequest(
                id=movie.id,
                tmdb_id=movie.tmdb_id,
                status="approved",
                requested_by=self.REQUESTERS[movie.id % len(self.REQUESTERS)],
                requested_at=(movie.added or ADDED) - timedelta(minutes=2),
            )
            for movie in library.values()
            if movie.tmdb_id and movie.root_folder_path == INTAKE
        }

    async def check(self) -> ServiceCheck:
        return ServiceCheck(True, "Seerr (demo)")

    async def request_for(self, tmdb_id: int) -> SeerrRequest | None:
        return self.requests.get(tmdb_id)

    async def movie_requests(self) -> dict[int, SeerrRequest]:
        return dict(self.requests)

    async def plex_server(self) -> bool:
        return True

    async def available_media(self) -> list[SeerrMedia]:
        # the requested movies are available; Plex holds Heat, Perfect Blue and Roger Rabbit under
        # no id of theirs (wrong match, unidentified, not picked up): Seerr has no Plex link for them
        return [
            SeerrMedia("movie", tmdb_id, None, "available", plex_linked=r.id not in (2, 3, 4))
            for tmdb_id, r in self.requests.items()
        ]


class DemoTmdb:
    async def check(self) -> ServiceCheck:
        return ServiceCheck(True, "TMDB (demo)")

    async def search(self, query: str, year: int | None = None) -> list[TmdbHit]:
        return []  # no search in the demo

    async def image(self, url: str) -> bytes | None:
        return None

    async def details(self, tmdb_id: int) -> TmdbDetails:
        sample = next((s for s in SAMPLES if s.id * 100 == tmdb_id), None)
        if sample is None:
            return TmdbDetails()
        return TmdbDetails(genres=sample.genres, keywords=sample.keywords, companies=sample.companies)


class DemoMailer:
    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    async def check(self) -> ServiceCheck:
        return ServiceCheck(True, "Email (demo — not sent)")

    async def send(self, message: EmailMessage) -> None:
        self.sent.append(message)


# The Plex match check in demo mode: Plex sees Radarr's /movies as /data/movies and Sonarr's /tv as
# /data/tv. Heat is matched to another film, Perfect Blue is unmatched, Roger Rabbit is not in Plex
# yet, The Office (US) is matched to the UK series; everything else is right.
PLEX_MOVIES = PlexLibrary("1", "Films", "movie", "tv.plex.agents.movie", ("/data/movies",))
PLEX_SHOWS = PlexLibrary("2", "Séries", "show", "tv.plex.agents.series", ("/data/tv",))
SERIES = (
    SonarrSeries(1, "The Office (US)", 2005, 73244, 2316, "tt0386676", "/tv/The Office (US)", "/tv"),
    SonarrSeries(2, "Breaking Bad", 2008, 81189, 1396, "tt0903747", "/tv/Breaking Bad", "/tv"),
)


class DemoSonarr:
    async def check(self) -> ServiceCheck:
        return ServiceCheck(True, "Sonarr (demo)")

    async def root_folders(self) -> list[RootFolder]:
        return [RootFolder("/tv")]

    async def series_list(self) -> list[SonarrSeries]:
        return list(SERIES)

    async def series(self, series_id: int) -> SonarrSeries | None:
        return next((s for s in SERIES if s.id == series_id), None)

    async def history_since(self, since: datetime) -> list[ImportEvent]:
        return []

    async def naming_config(self) -> NamingConfig:
        return NamingConfig("{Series TitleYear}")


class DemoPlex:
    """A Plex in memory: corrections and undos change its items, nothing leaves the process."""

    def __init__(self, library: dict[int, RadarrMovie]) -> None:
        self.items: dict[str, PlexItem] = {}
        # what Plex's Fix Match can find: every demo title, and the look-alikes the items start with
        self.catalog: dict[str, tuple[str, str, int | None, ExternalIds]] = {
            f"plex://movie/demo{m.id}": (
                "movie",
                m.title,
                m.year,
                ExternalIds(tmdb=m.tmdb_id, imdb=m.imdb_id),
            )
            for m in library.values()
        }
        self.catalog["plex://movie/demo-heat-1986"] = (
            "movie",
            "Heat",
            1986,
            ExternalIds(tmdb=42020, imdb="tt0093164"),
        )
        self.catalog["plex://show/demo-uk"] = (
            "show",
            "The Office",
            2001,
            ExternalIds(tmdb=2996, imdb="tt0290978", tvdb=78107),
        )
        self.catalog["plex://show/demo-us"] = (
            "show",
            "The Office (US)",
            2005,
            ExternalIds(tmdb=2316, imdb="tt0386676", tvdb=73244),
        )
        self.catalog["plex://show/demo-bb"] = (
            "show",
            "Breaking Bad",
            2008,
            ExternalIds(tmdb=1396, tvdb=81189),
        )
        for movie in library.values():
            if movie.id == 4 or not movie.path:
                continue  # Roger Rabbit: Plex has not picked it up yet
            folder = movie.path.replace("/movies", "/data/movies", 1)
            rating_key = str(100 + movie.id)
            if movie.id == 2:
                item = PlexItem(
                    rating_key, "1", "movie", "Heat", 1986, "plex://movie/demo-heat-1986",
                    ExternalIds(tmdb=42020, imdb="tt0093164"), (folder,),
                    duration_ms=170 * 60_000, files=("Heat (1995).mkv",),
                    summary="A Las Vegas bodyguard takes on the mob to avenge a friend.",
                )  # fmt: skip
            elif movie.id == 3:
                item = PlexItem(
                    rating_key,
                    "1",
                    "movie",
                    "Perfect.Blue.1997",
                    None,
                    f"local://{rating_key}",
                    ExternalIds(),
                    (folder,),
                )
            else:
                ids = ExternalIds(tmdb=movie.tmdb_id)
                item = PlexItem(
                    rating_key,
                    "1",
                    "movie",
                    movie.title,
                    movie.year,
                    f"plex://movie/demo{movie.id}",
                    ids,
                    (folder,),
                )
            self.items[rating_key] = item
        self.items["201"] = PlexItem(
            "201", "2", "show", "The Office", 2001, "plex://show/demo-uk",
            ExternalIds(tmdb=2996, imdb="tt0290978", tvdb=78107), ("/data/tv/The Office (US)",),
        )  # fmt: skip
        self.items["202"] = PlexItem(
            "202", "2", "show", "Breaking Bad", 2008, "plex://show/demo-bb",
            ExternalIds(tmdb=1396, tvdb=81189), ("/data/tv/Breaking Bad",),
        )  # fmt: skip

    async def check(self) -> ServiceCheck:
        return ServiceCheck(True, "Plex (demo)")

    async def server_id(self) -> str:
        return "demo"

    async def libraries(self) -> list[PlexLibrary]:
        return [PLEX_MOVIES, PLEX_SHOWS]

    async def library_items(self, library_id: str) -> list[PlexItem]:
        return [i for i in self.items.values() if i.library_id == library_id]

    async def item(self, rating_key: str) -> PlexItem | None:
        return self.items.get(rating_key)

    async def matches(self, rating_key: str, title: str, agent: str) -> list[PlexCandidate]:
        item = self.items.get(rating_key)
        kind, _, value = title.partition("-")
        if item is None or kind not in ("imdb", "tmdb", "tvdb"):
            return []
        return [
            PlexCandidate(guid, name, year, 100)
            for guid, (plex_type, name, year, ids) in self.catalog.items()
            if plex_type == item.type and str(getattr(ids, kind)) == value
        ]

    async def match(self, rating_key: str, guid: str, name: str, year: int | None) -> None:
        item, known = self.items.get(rating_key), self.catalog.get(guid)
        if item is None or known is None:
            raise ServiceError("Plex", "answered HTTP 400", retryable=False)
        _, title, known_year, ids = known
        self.items[rating_key] = replace(item, guid=guid, title=title, year=known_year, ids=ids)

    async def unmatch(self, rating_key: str) -> None:
        item = self.items.get(rating_key)
        if item is None:
            raise ServiceError("Plex", "not found", retryable=False)
        self.items[rating_key] = replace(item, guid=f"local://{rating_key}", ids=ExternalIds())

    async def split(self, rating_key: str) -> None:
        item = self.items.get(rating_key)
        if item is None:
            raise ServiceError("Plex", "not found", retryable=False)
        self.items[rating_key] = replace(item, folders=item.folders[:1])
        for n, folder in enumerate(item.folders[1:], start=1):
            key = f"{rating_key}{n:02d}"
            self.items[key] = replace(
                item, rating_key=key, guid=f"local://{key}", ids=ExternalIds(), folders=(folder,)
            )

    async def merge(self, rating_key: str, others: list[str]) -> None:
        item = self.items.get(rating_key)
        if item is None:
            raise ServiceError("Plex", "not found", retryable=False)
        folders = list(item.folders)
        for key in others:
            other = self.items.pop(key, None)
            folders += [f for f in (other.folders if other else ()) if f not in folders]
        self.items[rating_key] = replace(item, folders=tuple(folders))

    async def poster(self, rating_key: str) -> tuple[bytes, str] | None:
        return None  # no artwork here: the interface shows its placeholder

    async def poster_choices(self, rating_key: str) -> list[PlexPoster]:
        return []

    async def select_poster(self, rating_key: str, poster: str) -> None:
        return None

    async def part(self, rating_key: str, folder: str | None = None) -> PlexPart | None:
        return None  # no files here: no frames to show

    async def frame(self, part: PlexPart, at_s: int, width: int) -> bytes | None:
        return None

    def web_url(self, rating_key: str, server_id: str) -> str:
        return f"http://plex.demo/web/index.html#!/server/{server_id}/details?key=%2Flibrary%2Fmetadata%2F{rating_key}"


class Demo:
    def __init__(self) -> None:
        self.radarr = DemoRadarr()
        self.seerr = DemoSeerr(self.radarr.library)
        self.tmdb = DemoTmdb()
        self.mailer = DemoMailer()
        self.sonarr = DemoSonarr()
        self.plex = DemoPlex(self.radarr.library)

    def factory(self, settings: AppSettings) -> Adapters:
        return Adapters(
            radarr=self.radarr,
            tmdb=self.tmdb,
            seerr=self.seerr,
            mailer=self.mailer if settings.email_enabled else None,
            sonarr=self.sonarr if settings.sonarr_configured else None,
            plex=self.plex if settings.plex_configured else None,
        )


async def seed_settings(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as db:
        settings = await load_settings(db)
        if settings.radarr_configured:
            return
        settings.radarr.url = "http://radarr.demo"
        settings.radarr.api_key = "demo"
        settings.radarr.intake_root_folders = [INTAKE]
        settings.tmdb.api_key = "demo"
        settings.plex.url, settings.plex.token = "http://plex.demo", "demo"
        settings.sonarr.url, settings.sonarr.api_key = "http://sonarr.demo", "demo"
        settings.path_mappings = [
            PathMapping(plex_prefix="/data/movies", manager_prefix="/movies"),
            PathMapping(plex_prefix="/data/tv", manager_prefix="/tv"),
        ]
        settings.match_check.enabled = True
        await save_settings(db, settings)
        await db.commit()


async def seed_match_checks(session_factory: async_sessionmaker[AsyncSession]) -> None:
    """The demo's Plex tab is not empty: every demo movie and series is checked once at start."""
    from sqlalchemy import exists, select

    from triage.models import MatchCheck, WorkItem
    from triage.worker.match import KIND, enqueue_check

    async with session_factory() as db:
        if await db.scalar(select(exists().where(MatchCheck.id.is_not(None)))) or await db.scalar(
            select(exists().where(WorkItem.kind == KIND))
        ):
            return
        settings = await load_settings(db)
        for sample in SAMPLES:
            await enqueue_check(db, settings, "movie", sample.id, "recheck")
        for series in SERIES:
            await enqueue_check(db, settings, "series", series.id, "recheck")
        await db.commit()
