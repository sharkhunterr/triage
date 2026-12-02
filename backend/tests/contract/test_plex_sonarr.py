"""The Plex and Sonarr adapters and the Radarr additions against the payloads of feature 002
(contracts/external-services.md). The payloads are synthetic until replaced by recordings."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from tests.contract.test_adapters import Recorder
from triage.adapters import plex as plex_module
from triage.adapters.plex import PlexClient, parse_ids
from triage.adapters.radarr import RadarrClient
from triage.adapters.sonarr import SonarrClient
from triage.adapters.types import ExternalIds, ImportEvent, PlexPart, ServiceError

PAYLOADS = Path(__file__).parent / "payloads"
MACHINE = "4f1d2c3b5a69788796a5b4c3d2e1f0a9b8c7d6e5"

# Every path the Plex adapter may call (writes: match and unmatch only).
PLEX_ALLOWED = (
    "/identity",
    "/library/sections",
    "/library/sections/{id}/all",
    "/library/metadata/{key}",
    "/library/metadata/{key}/matches",
    "/library/metadata/{key}/match",
    "/library/metadata/{key}/unmatch",
    "/library/metadata/{key}/allLeaves",  # a show's first episode, for its frames (#44)
    "/library/metadata/{key}/posters",  # the posters Plex offers (#48)
    "/library/metadata/{key}/poster",  # write: the one to show (#48)
)


def load(name: str) -> Any:
    return json.loads((PAYLOADS / name).read_text())


def query(request: httpx.Request) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(request.url.query.decode()).items()}


def shape(path: str) -> str:
    parts = path.split("/")
    if path.startswith("/library/sections/") and len(parts) > 3:
        parts[3] = "{id}"
    if path.startswith("/library/metadata/") and len(parts) > 3:
        parts[3] = "{key}"
    return "/".join(parts)


def plex(rec: Recorder) -> PlexClient:
    return PlexClient("http://plex:32400/", "plex-token", rec.client())


def plex_routes() -> dict[tuple[str, str], Any]:
    return {
        ("GET", "/identity"): load("plex/identity.json"),
        ("GET", "/library/sections"): load("plex/sections.json"),
        ("GET", "/library/sections/1/all"): load("plex/section_movies.json"),
        ("GET", "/library/sections/2/all"): load("plex/section_shows.json"),
        ("GET", "/library/metadata/102"): load("plex/metadata_102.json"),
    }


# ---------------------------------------------------------------------------------------- Plex
async def test_plex_identity_and_headers():
    rec = Recorder(plex_routes())
    client = plex(rec)
    check = await client.check()
    assert check.ok and check.detail == "Plex 1.41.3.9314-a0bfb8370"
    assert await client.server_id() == MACHINE
    for request in rec.requests:
        assert request.headers["X-Plex-Token"] == "plex-token"
        assert request.headers["Accept"] == "application/json"
        assert "plex-token" not in str(request.url)  # the token never travels in the URL


async def test_plex_lists_only_movie_and_show_libraries():
    libraries = await plex(Recorder(plex_routes())).libraries()
    assert [(lib.id, lib.title, lib.type, lib.agent, lib.locations) for lib in libraries] == [
        ("1", "Films", "movie", "tv.plex.agents.movie", ("/data/movies",)),
        ("2", "Séries", "show", "tv.plex.agents.series", ("/data/tv",)),
    ]


async def test_plex_movie_section_ids_and_folders():
    rec = Recorder(plex_routes())
    items = {i.rating_key: i for i in await plex(rec).library_items("1")}
    (request,) = rec.requests
    params = query(request)
    assert params["includeGuids"] == "1"
    assert params["X-Plex-Container-Start"] == "0" and int(params["X-Plex-Container-Size"]) > 0

    dune = items["101"]
    assert (dune.type, dune.title, dune.year, dune.library_id) == ("movie", "Dune", 2021, "1")
    assert dune.guid == "plex://movie/5d776b59ad5437001f79c6f8" and not dune.unmatched
    assert dune.ids == ExternalIds(tmdb=438631, imdb="tt1160419", tvdb=13383)
    assert dune.folders == ("/data/movies/Dune (2021)",)
    # what the check sheet shows and the judgement weighs (#38)
    assert dune.duration_ms == 9000000 and dune.files == ("Dune (2021) - 2160p.mkv",)
    assert dune.thumb == "/library/metadata/101/thumb/1732000000" and dune.summary

    assert items["103"].unmatched and items["103"].ids == ExternalIds()
    assert items["104"].folders == ("/data/movies/Halloween (2018)", "/data/movies/Halloween (2007)")
    assert items["105"].folders == items["106"].folders == ("/data/movies/Kill Bill (2003)",)
    shawshank = items["107"]  # legacy agent: the id is read from the guid
    assert shawshank.ids == ExternalIds(imdb="tt0111161") and not shawshank.unmatched


async def test_plex_show_section_uses_the_series_folder():
    items = {i.rating_key: i for i in await plex(Recorder(plex_routes())).library_items("2")}
    office = items["201"]
    assert office.type == "show" and office.folders == ("/data/tv/The Office (US)",)
    assert office.ids == ExternalIds(tmdb=2316, imdb="tt0386676", tvdb=73244)
    assert items["203"].ids == ExternalIds(tvdb=81189)  # com.plexapp.agents.thetvdb
    assert items["204"].unmatched


async def test_plex_section_is_read_page_by_page(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(plex_module, "PAGE", 3)
    every = load("plex/section_movies.json")["MediaContainer"]["Metadata"]
    seen: list[tuple[int, int]] = []

    def page(request: httpx.Request) -> httpx.Response:
        params = query(request)
        start, size = int(params["X-Plex-Container-Start"]), int(params["X-Plex-Container-Size"])
        seen.append((start, size))
        chunk = every[start : start + size]
        return httpx.Response(
            200, json={"MediaContainer": {"size": len(chunk), "totalSize": len(every), "Metadata": chunk}}
        )

    client = PlexClient("http://plex:32400", "t", httpx.AsyncClient(transport=httpx.MockTransport(page)))
    items = await client.library_items("1")
    assert len(items) == len(every) == 7
    assert seen == [(0, 3), (3, 3), (6, 3)]


async def test_plex_item_by_rating_key():
    rec = Recorder(plex_routes())
    item = await plex(rec).item("102")
    assert item is not None and (item.title, item.year, item.library_id) == ("The Thing", 1982, "1")
    assert item.ids == ExternalIds(tmdb=1091, imdb="tt0084787")
    assert item.folders == ("/data/movies/The Thing (2011)",)
    assert query(rec.requests[0])["includeGuids"] == "1"
    assert await plex(rec).item("999") is None  # 404: gone


async def test_plex_match_candidates():
    rec = Recorder({("GET", "/library/metadata/102/matches"): load("plex/matches_one.json")})
    (one,) = await plex(rec).matches("102", "imdb-tt0905372", "tv.plex.agents.movie")
    assert (one.guid, one.title, one.year, one.score) == (
        "plex://movie/5d776c24eb5d26001f1df40e",
        "The Thing",
        2011,
        100,
    )
    assert query(rec.requests[0]) == {
        "manual": "1",
        "title": "imdb-tt0905372",
        "agent": "tv.plex.agents.movie",
    }

    many = Recorder({("GET", "/library/metadata/102/matches"): load("plex/matches_many.json")})
    candidates = await plex(many).matches("102", "tmdb-60935", "tv.plex.agents.movie")
    assert [c.year for c in candidates] == [2011, 1982, 1951]


async def test_plex_match_and_unmatch_are_the_only_writes():
    rec = Recorder(
        {
            ("PUT", "/library/metadata/102/match"): httpx.Response(200),
            ("PUT", "/library/metadata/102/unmatch"): httpx.Response(200),
        }
    )
    client = plex(rec)
    await client.match("102", "plex://movie/5d776c24eb5d26001f1df40e", "The Thing", 2011)
    await client.unmatch("102")
    match, unmatch = rec.requests
    assert query(match) == {
        "guid": "plex://movie/5d776c24eb5d26001f1df40e",
        "name": "The Thing",
        "year": "2011",
    }
    assert (unmatch.method, unmatch.url.path) == ("PUT", "/library/metadata/102/unmatch")


async def test_plex_calls_stay_within_the_contract():
    rec = Recorder({**plex_routes(), ("GET", "/library/metadata/102/matches"): load("plex/matches_one.json")})
    client = plex(rec)
    await client.check()
    await client.libraries()
    for library in ("1", "2"):
        await client.library_items(library)
    await client.item("102")
    await client.matches("102", "imdb-tt0905372", "tv.plex.agents.movie")
    assert {shape(r.url.path) for r in rec.requests} <= set(PLEX_ALLOWED)
    assert {r.method for r in rec.requests} == {"GET"}


def test_plex_web_link():
    url = PlexClient("http://plex:32400/", "t").web_url("102", MACHINE)
    assert (
        url == f"http://plex:32400/web/index.html#!/server/{MACHINE}/details?key=%2Flibrary%2Fmetadata%2F102"
    )


@pytest.mark.parametrize(
    ("guid", "tags", "ids"),
    [
        (
            "plex://movie/5d77",
            ["imdb://tt1160419", "tmdb://438631", "tvdb://13383"],
            ExternalIds(438631, "tt1160419", 13383),
        ),
        ("local://103", [], ExternalIds()),
        ("com.plexapp.agents.imdb://tt0111161?lang=en", [], ExternalIds(imdb="tt0111161")),
        ("com.plexapp.agents.themoviedb://1091?lang=fr", [], ExternalIds(tmdb=1091)),
        ("com.plexapp.agents.thetvdb://81189/1/2?lang=en", [], ExternalIds(tvdb=81189)),
        ("com.plexapp.agents.hama://anidb-123?lang=en", [], ExternalIds()),
        # Guid tags win over the legacy guid when both are there
        ("com.plexapp.agents.imdb://tt0000001?lang=en", ["imdb://tt0111161"], ExternalIds(imdb="tt0111161")),
        ("plex://movie/x", ["tmdb://not-a-number", "other://1"], ExternalIds()),
    ],
)
def test_plex_guid_parsing(guid: str, tags: list[str], ids: ExternalIds):
    assert parse_ids(guid, tags) == ids


# ---------------------------------------------------------------------------------------- Sonarr
def sonarr_routes() -> dict[tuple[str, str], Any]:
    return {
        ("GET", "/api/v3/system/status"): load("sonarr/system_status.json"),
        ("GET", "/api/v3/rootfolder"): load("sonarr/rootfolder.json"),
        ("GET", "/api/v3/series"): load("sonarr/series.json"),
        ("GET", "/api/v3/series/2"): load("sonarr/series.json")[1],
        ("GET", "/api/v3/history/since"): load("sonarr/history_since.json"),
        ("GET", "/api/v3/config/naming"): load("sonarr/config_naming.json"),
    }


async def test_sonarr_reads_series_folders_and_ids():
    rec = Recorder(sonarr_routes())
    sonarr = SonarrClient("http://sonarr:8989/", "sonarr-key", rec.client())
    check = await sonarr.check()
    assert check.ok and check.detail == "Sonarr 4.0.11.2680"
    folders = await sonarr.root_folders()
    assert [(f.path, f.accessible) for f in folders] == [("/tv", True), ("/anime/", False)]
    office, shameless, breaking = await sonarr.series_list()
    assert (office.id, office.title, office.year, office.path) == (
        1,
        "The Office (US)",
        2005,
        "/tv/The Office (US)",
    )
    assert (office.tvdb_id, office.tmdb_id, office.imdb_id) == (73244, 2316, "tt0386676")
    assert office.root_folder_path == "/tv/"
    assert (breaking.tmdb_id, breaking.imdb_id) == (None, None)  # Sonarr's 0 and absent mean "unknown"
    assert (await sonarr.series(2)) == shameless
    assert await sonarr.series(99) is None
    assert all(r.headers["X-Api-Key"] == "sonarr-key" for r in rec.requests)
    assert {r.method for r in rec.requests} == {"GET"}  # read-only


async def test_sonarr_imports_since_and_naming():
    rec = Recorder(sonarr_routes())
    sonarr = SonarrClient("http://sonarr:8989", "k", rec.client())
    since = datetime(2026, 11, 8, 11, 0, tzinfo=UTC)
    events = await sonarr.history_since(since)
    assert events[:2] == [
        ImportEvent(1, datetime(2026, 11, 8, 11, 50, tzinfo=UTC)),
        ImportEvent(1, datetime(2026, 11, 8, 11, 50, 30, tzinfo=UTC)),
    ]
    assert events[2].item_id == 2
    params = query(rec.requests[0])
    assert params["eventType"] == "downloadFolderImported"
    assert datetime.fromisoformat(params["date"].replace("Z", "+00:00")) == since
    assert (await sonarr.naming_config()).folder_format == "{Series TitleYear}"


# ---------------------------------------------------------------------------------------- Radarr
async def test_radarr_movie_folder_and_imdb_id():
    rec = Recorder({("GET", "/api/v3/movie"): [load("radarr_movie.json")]})
    (movie,) = await RadarrClient("http://radarr:7878", "k", rec.client()).movies()
    assert movie.path == "/data/media/nouveaux/Toy Story (1995)" and movie.imdb_id == "tt0114709"


async def test_radarr_imports_since_and_naming():
    rec = Recorder(
        {
            ("GET", "/api/v3/history/since"): load("radarr/history_since.json"),
            ("GET", "/api/v3/config/naming"): load("radarr/config_naming.json"),
        }
    )
    radarr = RadarrClient("http://radarr:7878", "k", rec.client())
    events = await radarr.history_since(datetime(2026, 11, 8, 11, 0, tzinfo=UTC))
    assert [e.item_id for e in events] == [12, 14]
    assert events[0].date == datetime(2026, 11, 8, 11, 40, tzinfo=UTC)
    assert query(rec.requests[0])["eventType"] == "downloadFolderImported"
    assert (await radarr.naming_config()).folder_format == "{Movie Title} ({Release Year})"


def test_radarr_runtime_and_file_length_are_read():
    """Radarr's MovieResource: ``runtime`` (minutes) and ``movieFile.mediaInfo.runTime``."""
    from triage.adapters.radarr import parse_movie, parse_run_time

    movie = parse_movie(
        {
            "id": 1,
            "title": "Une proposition",
            "runtime": 12,
            "originalTitle": "Une proposition",
            "alternateTitles": [{"title": "A Proposal", "sourceType": "tmdb"}, {"title": "A Proposal"}],
            "movieFile": {"relativePath": "La Proposition (2009).mkv", "mediaInfo": {"runTime": "1:48:12"}},
        }
    )
    assert movie.runtime == 12 and movie.file_name == "La Proposition (2009).mkv"
    assert movie.other_titles == ("A Proposal",)  # the original title is the title itself
    assert movie.file_runtime_s == 6492
    assert parse_run_time("01:48:12.345") == 6492 and parse_run_time("") is None
    assert parse_run_time("n/a") is None
    bare = parse_movie({"id": 2, "title": "No file", "runtime": 0})
    assert bare.runtime is None and bare.file_name is None and bare.file_runtime_s is None
    assert bare.other_titles == ()


async def test_plex_posters_are_resized_by_plex_with_the_token_in_a_header():
    rec = Recorder(
        {
            ("GET", "/library/metadata/101"): {
                "MediaContainer": {
                    "Metadata": [{"ratingKey": "101", "thumb": "/library/metadata/101/thumb/1"}]
                }
            },
            ("GET", "/photo/:/transcode"): httpx.Response(
                200, content=b"jpeg", headers={"content-type": "image/jpeg"}
            ),
        }
    )
    found = await plex(rec).poster("101")
    assert found == (b"jpeg", "image/jpeg")
    request = rec.requests[-1]
    assert query(request)["url"] == "/library/metadata/101/thumb/1"
    assert "X-Plex-Token" not in str(request.url) and request.headers["X-Plex-Token"]


def test_seerr_available_media_and_their_plex_link():
    """``/api/v1/media`` (MediaInfo): status 5 available, 4 partly; ``ratingKey`` only when Plex holds it."""
    from triage.adapters.seerr import parse_media

    linked = parse_media({"mediaType": "movie", "tmdbId": 438631, "status": 5, "ratingKey": "101"})
    assert linked is not None and linked.kind == "movie" and linked.plex_linked
    partly = parse_media({"mediaType": "tv", "tmdbId": 2316, "tvdbId": 73244, "status": 4, "ratingKey": None})
    assert partly is not None and (partly.kind, partly.tvdb_id, partly.status) == (
        "series",
        73244,
        "partially_available",
    )
    assert not partly.plex_linked
    assert parse_media({"mediaType": "movie", "tmdbId": 1, "status": 3}) is None  # processing
    assert parse_media({"mediaType": "music", "tmdbId": 1, "status": 5}) is None


async def test_seerr_media_are_read_page_by_page_and_only_for_plex():
    from triage.adapters import seerr as seerr_module
    from triage.adapters.seerr import SeerrClient

    page = [{"mediaType": "movie", "tmdbId": i + 1, "status": 5} for i in range(seerr_module.PAGE)]
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/api/v1/settings/public":
            return httpx.Response(200, json={"mediaServerType": 1})
        first = query(request)["skip"] == "0"
        return httpx.Response(200, json={"results": page if first else page[:3]})

    client = SeerrClient(
        "http://seerr:5055", "seerr-key", httpx.AsyncClient(transport=httpx.MockTransport(answer))
    )
    assert await client.plex_server() is True
    media = await client.available_media()
    assert len(media) == seerr_module.PAGE + 3
    assert all(r.headers["X-Api-Key"] == "seerr-key" for r in seen)
    params = [query(r) for r in seen if r.url.path == "/api/v1/media"]
    assert params[0]["filter"] == "allavailable" and params[1]["skip"] == str(seerr_module.PAGE)
    jellyfin = Recorder({("GET", "/api/v1/settings/public"): {"mediaServerType": 2}})
    assert await SeerrClient("http://seerr:5055", "k", jellyfin.client()).plex_server() is False


# ------------------------------------------------------------------------------ frames (#44)
async def test_plex_part_of_a_movie_and_of_a_show():
    episode = {
        "MediaContainer": {
            "Metadata": [
                {
                    "type": "episode",
                    "duration": 2700000,
                    "Media": [{"Part": [{"id": 77, "key": "/library/parts/77/1700000000/file.mp4"}]}],
                }
            ]
        }
    }
    show = {"MediaContainer": {"Metadata": [{"type": "show", "ratingKey": "300"}]}}
    rec = Recorder(
        {
            **plex_routes(),
            ("GET", "/library/metadata/300"): show,
            ("GET", "/library/metadata/300/allLeaves"): episode,
        }
    )
    movie = await plex(rec).part("102")
    assert movie == PlexPart(id="2002", key="/library/parts/2002/1732000000/file.mkv", duration_ms=9000000)
    first = await plex(rec).part("300")
    assert first == PlexPart(id="77", key="/library/parts/77/1700000000/file.mp4", duration_ms=2700000)
    assert query(rec.requests[-1])["X-Plex-Container-Size"] == "1"
    assert {shape(r.url.path) for r in rec.requests} <= set(PLEX_ALLOWED)


def test_plex_part_in_the_check_s_folder_and_only_a_well_formed_path():
    data = {
        "duration": 6000000,
        "Media": [
            {"Part": [{"id": 1, "key": "/library/parts/1/9/file.mkv", "file": "/m/Dune (1984)/a.mkv"}]},
            {"Part": [{"id": 2, "key": "/library/parts/2/9/file.mkv", "file": "/m/Dune (2021)/b.mkv"}]},
        ],
    }
    assert plex_module.parse_part(data, "/m/Dune (2021)") == PlexPart(
        "2", "/library/parts/2/9/file.mkv", 6000000
    )
    assert plex_module.parse_part(data) == PlexPart("1", "/library/parts/1/9/file.mkv", 6000000)
    odd = {"Media": [{"Part": [{"id": 3, "key": "http://elsewhere/x.mkv?a=1"}]}]}
    assert plex_module.parse_part(odd) is None


async def test_plex_frames_are_read_by_ffmpeg_with_the_token_in_a_header(monkeypatch: pytest.MonkeyPatch):
    seen: list[tuple[str, ...]] = []

    class Process:
        returncode = 0

        async def communicate(self) -> tuple[bytes, bytes]:
            return b"\xff\xd8jpeg", b""

    async def spawn(*args: str, **_: Any) -> Process:
        seen.append(args)
        return Process()

    monkeypatch.setattr(plex_module.shutil, "which", lambda _: "/usr/bin/ffmpeg")
    monkeypatch.setattr(plex_module.asyncio, "create_subprocess_exec", spawn)
    part = PlexPart("2002", "/library/parts/2002/1732000000/file.mkv", 9000000)
    image = await PlexClient("http://plex:32400/", "plex-token", httpx.AsyncClient()).frame(part, 1200, 480)
    assert image == b"\xff\xd8jpeg"
    args = seen[0]
    url = args[args.index("-i") + 1]
    assert url == "http://plex:32400/library/parts/2002/1732000000/file.mkv"
    assert "plex-token" not in url and args[args.index("-headers") + 1] == "X-Plex-Token: plex-token\r\n"
    assert args[args.index("-protocol_whitelist") + 1] == "http,https,tcp,tls,crypto"
    assert args[args.index("-ss") + 1] == "1200"
    # a path that is not Plex's own is never handed to ffmpeg
    assert (
        await PlexClient("http://plex:32400", "t", httpx.AsyncClient()).frame(
            PlexPart("1", "file:///etc/passwd", None), 10, 480
        )
        is None
    )
    assert len(seen) == 1


async def test_without_ffmpeg_frames_are_reported_unavailable(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(plex_module.shutil, "which", lambda _: None)
    with pytest.raises(ServiceError, match="not installed"):
        await PlexClient("http://plex:32400", "t", httpx.AsyncClient()).frame(
            PlexPart("1", "/library/parts/1/9/file.mkv", None), 10, 480
        )


# ------------------------------------------------------------------------------ posters (#48)
async def test_plex_posters_offered_and_the_choice_sent_back():
    offered = {
        "MediaContainer": {
            "Metadata": [
                {"ratingKey": "file:///movies/X/poster.jpg", "provider": "local", "selected": True},
                {
                    "ratingKey": "metadata://posters/tv.plex.agents.movie_abc",
                    "provider": "tv.plex.agents.movie",
                },
            ]
        }
    }
    rec = Recorder(
        {
            ("GET", "/library/metadata/102/posters"): offered,
            ("PUT", "/library/metadata/102/poster"): {},
        }
    )
    posters = await plex(rec).poster_choices("102")
    assert [(p.local, p.selected) for p in posters] == [(True, True), (False, False)]
    await plex(rec).select_poster("102", posters[1].rating_key)
    put = rec.requests[-1]
    assert (put.method, put.url.path) == ("PUT", "/library/metadata/102/poster")
    assert query(put)["url"] == "metadata://posters/tv.plex.agents.movie_abc"
    assert put.headers["X-Plex-Token"] == "plex-token"


async def test_tmdb_images_only_from_tmdb_s_image_host():
    from triage.adapters.tmdb import TmdbClient

    client = TmdbClient("k", httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    assert await client.image("http://evil.example/x.jpg") is None
    assert await client.image("https://image.tmdb.org.evil.example/t/p/x.jpg") is None


@pytest.mark.skipif(plex_module.shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
async def test_the_same_picture_resized_has_nearly_the_same_fingerprint():
    import asyncio

    from triage.core import imagehash

    async def picture(source: str, size: str) -> bytes:
        process = await asyncio.create_subprocess_exec(
            "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"{source}=size={size}", "-frames:v", "1",
            "-f", "image2", "-c:v", "mjpeg", "pipe:1", stdout=asyncio.subprocess.PIPE,
        )  # fmt: skip
        out, _ = await process.communicate()
        return out

    big = await imagehash.dhash(await picture("testsrc", "342x513"))
    small = await imagehash.dhash(await picture("testsrc", "171x256"))
    other = await imagehash.dhash(await picture("mandelbrot", "342x513"))
    assert big is not None and small is not None and other is not None
    assert imagehash.distance(big, small) <= imagehash.SAME < imagehash.distance(big, other)
