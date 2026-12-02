"""TMDB stills on the movie sheet, to check the TMDB match."""

from httpx import AsyncClient

from tests.conftest import Env
from tests.fakes.wiki import FakeWiki
from tests.helpers import add_toy_story, seed_categories
from tests.plex_helpers import connect
from triage.adapters.types import CastMember, PlexPart


async def test_media_shows_tmdb_stills_from_the_cache(owner: AsyncClient, env: Env):
    await seed_categories(env)
    await env.settings(tmdb={"api_key": "k"})
    add_toy_story(env)
    assert env.fakes.tmdb is not None
    env.fakes.tmdb.set(862, genres=["Animation"], images=["/a.jpg", "/b.jpg"])
    await owner.post("/api/v1/movies/1/simulate")
    media = (await owner.get("/api/v1/movies/1/media")).json()
    assert media["images"] == ["/a.jpg", "/b.jpg"]
    assert env.fakes.tmdb.calls == [862]  # read once, by the analysis


async def test_media_without_tmdb_or_unknown_movie_has_no_images(owner: AsyncClient, env: Env):
    await seed_categories(env)
    add_toy_story(env)
    await owner.post("/api/v1/movies/1/simulate")
    assert (await owner.get("/api/v1/movies/1/media")).json()["images"] == []  # TMDB not configured
    assert (await owner.get("/api/v1/movies/404/media")).json()["images"] == []


async def test_media_survives_a_tmdb_outage(owner: AsyncClient, env: Env):
    await seed_categories(env)
    add_toy_story(env)
    await owner.post("/api/v1/movies/1/simulate")
    await env.settings(tmdb={"api_key": "k"})
    assert env.fakes.tmdb is not None
    env.fakes.tmdb.down = True
    response = await owner.get("/api/v1/movies/1/media")
    assert response.status_code == 200 and response.json()["images"] == []


async def test_the_sheet_carries_the_cast_with_their_photos_from_the_cache(owner: AsyncClient, env: Env):
    """#45: the same sheet for a Radarr movie and for any TMDB id (the Plex check's titles)."""
    await seed_categories(env)
    await env.settings(tmdb={"api_key": "k"})
    add_toy_story(env)
    assert env.fakes.tmdb is not None
    env.fakes.tmdb.set(
        862,
        title="Toy Story",
        year=1995,
        overview="Woody and Buzz.",
        cast=[CastMember("Tom Hanks", "Woody (voice)", "/tom.jpg"), CastMember("Don Rickles")],
    )
    await owner.post("/api/v1/movies/1/simulate")
    sheet = (await owner.get("/api/v1/movies/1/media")).json()
    assert sheet["cast"] == [
        {
            "name": "Tom Hanks",
            "character": "Woody (voice)",
            "photo_url": "https://image.tmdb.org/t/p/w185/tom.jpg",
        },
        {"name": "Don Rickles", "character": None, "photo_url": None},
    ]
    again = (await owner.get("/api/v1/titles/movie/862")).json()
    assert again == sheet and (again["title"], again["year"]) == ("Toy Story", 1995)
    assert env.fakes.tmdb.calls == [862]  # read once by the analysis: both sheets from the cache


async def test_frames_of_a_radarr_movie_only_when_plex_has_its_file(owner: AsyncClient, env: Env):
    """#45: Triage's movie sheet shows the file's frames when the movie is in Plex, nothing else."""
    plex, _ = await connect(env)
    assert env.fakes.radarr is not None
    env.fakes.radarr.add(12, "Dune", folder="/movies", year=2021, tmdb_id=438631, has_file=True)
    env.fakes.radarr.add(13, "Arrival", folder="/movies", year=2016, tmdb_id=329865, has_file=False)
    plex.add_movie("101", "Dune", 2021, "/data/movies/Dune (2021)", tmdb=438631)
    plex.parts["101"] = PlexPart("2002", "/library/parts/2002/1/file.mkv", 110 * 60 * 1000)
    frames = (await owner.get("/api/v1/movies/12/frames")).json()["frames"]
    assert len(frames) == 10 and frames[0]["url"] == "/api/v1/plex/frames/2002/10/0"
    assert (await owner.get(frames[0]["url"])).status_code == 200
    assert (await owner.get("/api/v1/movies/13/frames")).json() == {"frames": []}  # not downloaded
    assert (await owner.get("/api/v1/movies/404/frames")).json() == {"frames": []}
    await env.settings(match_check={"frames": 0})
    assert (await owner.get("/api/v1/movies/12/frames")).json() == {"frames": []}


async def test_the_sheet_carries_wikipedia_read_once_and_cached(owner: AsyncClient, env: Env):
    """The media sheet shows Wikipedia even when the movie's analysis did not read it."""
    await env.settings(tmdb={"api_key": "k"})
    assert env.fakes.tmdb is not None
    env.fakes.wiki = FakeWiki()
    env.fakes.wiki.set("Q171048", "animated film", extract="Toy Story is a 1995 film.")
    env.fakes.tmdb.set(862, title="Toy Story", wikidata_id="Q171048")
    sheet = (await owner.get("/api/v1/titles/movie/862")).json()
    assert sheet["wiki"] == {
        "extract": "Toy Story is a 1995 film.",
        "url": "https://en.wikipedia.org/wiki/Q171048",
        "types": ["animated film"],
    }
    assert (await owner.get("/api/v1/titles/movie/862")).json() == sheet
    assert env.fakes.wiki.calls == ["Q171048"]  # the second sheet from the cache
