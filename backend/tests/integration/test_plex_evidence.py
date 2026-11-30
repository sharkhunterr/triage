"""A wrong match tells which side is wrong, both sides are shown, Plex posters go through Triage (#38)."""

from dataclasses import replace

from httpx import AsyncClient

from tests.conftest import Env
from tests.fakes.plex import FakePlex
from tests.helpers import work_items
from tests.plex_helpers import add_dune, connect, current, queue_check, run


def add_proposition(env: Env, plex: FakePlex) -> None:
    """Radarr holds a 12 min short of the same name; the folder and Plex say La Proposition."""
    assert env.fakes.radarr is not None
    env.fakes.radarr.add(
        12,
        "Une proposition",
        folder="/movies",
        year=2009,
        tmdb_id=693327,
        imdb_id="tt3862062",
        path="/movies/La Proposition (2009)",
        runtime=12,
        overview="A woman agrees to pose nude for a painter.",
        poster_url="https://image.tmdb.org/t/p/w342/short.jpg",
        file_name="La Proposition (2009).mkv",
        file_runtime_s=108 * 60,
    )
    item = plex.add_movie(
        "101", "La Proposition", 2009, "/data/movies/La Proposition (2009)", tmdb=18240, imdb="tt1041829"
    )
    plex.items["101"] = replace(
        item,
        duration_ms=108 * 60 * 1000,
        files=("La Proposition (2009).mkv",),
        thumb="/library/metadata/101/thumb/1",
        summary="Margaret, an editor, forces her assistant to marry her.",
    )


async def test_radarr_holding_the_wrong_title_is_said_and_never_fixed_in_plex(owner: AsyncClient, env: Env):
    plex, _ = await connect(env, mode="fix_auto")
    add_proposition(env, plex)
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.outcome == "wrong_match"
    assert check.facts["judge"]["verdict"] == "manager_wrong"
    assert set(check.facts["judge"]["reasons"]) == {"runtime_far_manager", "folder_names_plex"}
    # automatic mode: Plex is right, nothing is corrected
    assert await work_items(env, "match_fix") == [] and plex.writes == []

    listed = (await owner.get("/api/v1/plex/checks")).json()["items"][0]
    assert listed["verdict"] == "manager_wrong"
    assert listed["poster_url"] == "https://image.tmdb.org/t/p/w342/short.jpg"

    sides = (await owner.get(f"/api/v1/plex/checks/{check.id}/sides")).json()
    assert sides["verdict"] == "manager_wrong" and sides["unavailable"] == []
    assert sides["file_s"] == 108 * 60
    assert sides["manager"]["runtime"] == 12
    assert sides["manager"]["poster_url"] == "https://image.tmdb.org/t/p/w342/short.jpg"
    assert sides["manager"]["files"] == ["La Proposition (2009).mkv"]
    assert sides["plex"]["title"] == "La Proposition"
    assert sides["plex"]["poster_url"] == "/api/v1/plex/items/101/poster"
    assert sides["plex"]["overview"].startswith("Margaret")


async def test_same_names_and_no_runtimes_leave_it_unsure(owner: AsyncClient, env: Env):
    await connect(env)
    add_dune(env, "wrong")  # folder "Dune (2021)", both titles "Dune": no evidence either way
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.facts["judge"]["verdict"] == "unsure"
    sides = (await owner.get(f"/api/v1/plex/checks/{check.id}/sides")).json()
    assert sides["verdict"] == "unsure" and sides["plex"]["poster_url"] is None


async def test_plex_down_the_sides_fall_back_to_what_was_stored(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    add_proposition(env, plex)
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None
    plex.down = True
    sides = (await owner.get(f"/api/v1/plex/checks/{check.id}/sides")).json()
    assert sides["unavailable"] == ["Plex"]
    assert sides["plex"]["title"] == "La Proposition" and sides["plex"]["poster_url"] is None
    assert sides["verdict"] == "manager_wrong"  # the verdict of the check


async def test_plex_posters_go_through_triage(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    plex.posters["101"] = (b"\x89PNG fake", "image/png")
    response = await owner.get("/api/v1/plex/items/101/poster")
    assert response.status_code == 200 and response.content == b"\x89PNG fake"
    assert response.headers["content-type"] == "image/png"
    assert "private" in response.headers["cache-control"]
    assert (await owner.get("/api/v1/plex/items/202/poster")).status_code == 404
    assert (await owner.get("/api/v1/plex/items/1a/poster")).status_code == 422


async def test_posters_need_a_signed_in_owner(client: AsyncClient, env: Env):
    plex, _ = await connect(env)
    plex.posters["101"] = (b"img", "image/jpeg")
    assert (await client.get("/api/v1/plex/items/101/poster")).status_code == 401
