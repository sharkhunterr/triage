"""A wrong match tells which side is wrong, both sides are shown, Plex posters go through Triage (#38)."""

from dataclasses import replace
from datetime import UTC, datetime

from httpx import AsyncClient

from tests.conftest import Env
from tests.fakes.ollama import FakeOllama
from tests.fakes.plex import FakePlex
from tests.fakes.seerr import FakeSeerr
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


async def test_same_names_and_no_runtimes_point_at_plex(owner: AsyncClient, env: Env):
    await connect(env)
    add_dune(env, "wrong")  # folder "Dune (2021)", both titles "Dune": no evidence either way
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.facts["judge"]["verdict"] == "plex_wrong"
    sides = (await owner.get(f"/api/v1/plex/checks/{check.id}/sides")).json()
    assert sides["verdict"] == "plex_wrong" and sides["reasons"] == []
    assert sides["plex"]["poster_url"] is None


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


async def test_a_file_of_another_title_merged_by_plex_points_at_radarr(owner: AsyncClient, env: Env):
    """Chocolat's folder holds a Rogue One file: Plex filed it with its Rogue One (#38)."""
    plex, _ = await connect(env)
    assert env.fakes.radarr is not None
    env.fakes.radarr.add(
        30, "Chocolat", folder="/movies", year=2016, tmdb_id=360814, imdb_id="tt4192812",
        runtime=119, file_name="Rogue One - A Star Wars Story (2016).mkv",
    )  # fmt: skip
    env.fakes.radarr.add(31, "Rogue One", folder="/movies", year=2016, tmdb_id=330459, imdb_id="tt3748528")
    item = plex.add_movie(
        "301", "Rogue One : A Star Wars Story", 2016, "/data/movies/Rogue One (2016)",
        "/data/movies/Chocolat (2016)", tmdb=330459, imdb="tt3748528",
    )  # fmt: skip
    plex.items["301"] = replace(item, files=("Rogue One (2016) Bluray-2160p.mkv",))
    await queue_check(env, manager_id=30)
    await run(env, minutes=1)
    check = await current(env, manager_id=30)
    assert check is not None and check.outcome == "merged"
    assert check.facts["judge"]["verdict"] == "manager_wrong"
    assert "file_names_plex" in check.facts["judge"]["reasons"]
    listed = (await owner.get("/api/v1/plex/checks")).json()["items"]
    assert [(i["outcome"], i["verdict"]) for i in listed] == [("merged", "manager_wrong")]
    sides = (await owner.get(f"/api/v1/plex/checks/{check.id}/sides")).json()
    assert sides["verdict"] == "manager_wrong" and sides["file_s"] is None  # Plex's length is not this file's


async def test_the_chain_starts_with_the_request_as_tmdb_describes_it(owner: AsyncClient, env: Env):
    """Seerr asked for one title, Radarr holds another: the request comes first, read from TMDB."""
    plex, _ = await connect(env)
    add_proposition(env, plex)
    env.fakes.seerr = FakeSeerr()
    asked = datetime(2026, 11, 2, 18, 30, tzinfo=UTC)
    env.fakes.seerr.add(7, tmdb_id=18240, requested_by="Léo", requested_at=asked, radarr_id=12)
    assert env.fakes.tmdb is not None
    env.fakes.tmdb.set(
        18240,
        title="La Proposition",
        year=2009,
        runtime=108,
        overview="Margaret, an editor, forces her assistant to marry her.",
        poster_url="https://image.tmdb.org/t/p/w342/proposal.jpg",
    )
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.request_mismatch is True
    assert check.request is not None and check.request["requested_at"] == asked.isoformat()

    request = (await owner.get(f"/api/v1/plex/checks/{check.id}/sides")).json()["request"]
    assert (request["title"], request["year"], request["runtime"]) == ("La Proposition", 2009, 108)
    assert request["ids"]["tmdb"] == 18240 and request["requested_by"] == "Léo"
    assert request["poster_url"] == "https://image.tmdb.org/t/p/w342/proposal.jpg"
    assert request["requested_at"].startswith("2026-11-02T18:30")


async def test_no_request_no_first_link(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    add_proposition(env, plex)
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None
    assert (await owner.get(f"/api/v1/plex/checks/{check.id}/sides")).json()["request"] is None


def add_hellboy(env: Env, plex: FakePlex) -> None:
    """Radarr holds Hellboy (2004, 122 min); the file is the 2019 film (121 min), as Plex says."""
    assert env.fakes.radarr is not None
    env.fakes.radarr.add(
        12, "Hellboy", folder="/movies", year=2004, tmdb_id=1487, path="/movies/Hellboy (2004)",
        runtime=122, file_name="Hellboy (2019).mkv", file_runtime_s=121 * 60,
    )  # fmt: skip
    plex.add_movie("101", "Hellboy", 2019, "/data/movies/Hellboy (2004)", tmdb=456740)
    env.fakes.tmdb.set(456740, title="Hellboy", runtime=121)


async def test_the_list_and_the_page_weigh_the_runtime_of_plex_s_title_alike(owner: AsyncClient, env: Env):
    plex, _ = await connect(env, mode="fix_auto")
    add_hellboy(env, plex)
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.facts["judge"]["plex_runtime"] == 121
    assert check.facts["judge"]["reasons"] == ["file_year_plex"]
    listed = (await owner.get("/api/v1/plex/checks")).json()["items"][0]
    sides = (await owner.get(f"/api/v1/plex/checks/{check.id}/sides")).json()
    assert listed["verdict"] == sides["verdict"] == "manager_wrong"
    assert await work_items(env, "match_fix") == []  # Radarr is wrong: never fixed in Plex


async def test_a_radarr_tmdb_id_gone_from_tmdb_is_radarr_s_to_fix(owner: AsyncClient, env: Env):
    plex, _ = await connect(env, mode="fix_auto")
    add_hellboy(env, plex)
    env.fakes.tmdb.set(456740, title="Hellboy")  # no runtime: only the vanished id tells
    env.fakes.tmdb.gone.add(1487)
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and "tmdb_gone_manager" in check.facts["judge"]["reasons"]
    sides = (await owner.get(f"/api/v1/plex/checks/{check.id}/sides")).json()
    assert sides["verdict"] == "manager_wrong" and "tmdb_gone_manager" in sides["reasons"]
    assert sides["unavailable"] == []  # an unknown id is TMDB's answer, not an outage
    assert await work_items(env, "match_fix") == []


async def test_tmdb_down_leaves_the_judgement_as_it_was(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    add_hellboy(env, plex)
    env.fakes.tmdb.down = True
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.outcome == "wrong_match"
    assert check.facts["judge"]["plex_runtime"] is None


async def test_the_same_title_and_year_without_a_shared_id_is_closed(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    assert env.fakes.radarr is not None
    env.fakes.radarr.add(
        12, "Origines", folder="/movies", year=2022, tmdb_id=1018494, path="/movies/Origines (2022)"
    )
    plex.add_movie("101", "Origines", 2022, "/data/movies/Origines (2022)", tvdb=165558)
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.outcome == "cannot_verify"
    assert (check.facts["reason"], check.state) == ("titles_agree", "closed")
    assert (await owner.get("/api/v1/plex/checks")).json()["items"] == []


async def test_the_owner_puts_a_wrong_match_on_radarr(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    add_hellboy(env, plex)
    await env.settings(radarr={"url": "http://radarr.lan:7878/", "api_key": "k"})
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None
    listed = (await owner.get("/api/v1/plex/checks")).json()["items"][0]
    assert listed["confidence"] == 0.75 and listed["verdict"] == "manager_wrong"
    assert listed["manager_web_url"] == "http://radarr.lan:7878/movie/1487"
    sides = (await owner.get(f"/api/v1/plex/checks/{check.id}/sides")).json()
    assert sides["confidence"] == 0.75

    response = await owner.post(f"/api/v1/plex/checks/{check.id}/manager-wrong")
    assert response.status_code == 200, response.text
    assert response.json()["owner_verdict"] == "manager_wrong" and response.json()["state"] == "ignored"
    assert (await owner.get("/api/v1/plex/checks")).json()["items"] == []
    assert plex.writes == []  # never a write: neither to Plex nor to Radarr
    again = await owner.post(f"/api/v1/plex/checks/{check.id}/manager-wrong")
    assert again.status_code == 409

    # checked again with nothing changed: it stays put on Radarr
    await queue_check(env, trigger="recheck")
    await run(env)
    later = await current(env)
    assert later is not None and later.id != check.id
    assert later.state == "ignored" and later.facts["owner_verdict"] == "manager_wrong"


async def test_only_a_judged_problem_goes_on_radarr(owner: AsyncClient, env: Env):
    await connect(env)
    add_dune(env, "unmatched")
    await queue_check(env)
    await run(env, minutes=200)
    check = await current(env)
    assert check is not None and check.outcome == "unmatched"
    response = await owner.post(f"/api/v1/plex/checks/{check.id}/manager-wrong")
    assert response.status_code == 409


async def test_the_ai_says_which_title_the_file_is_once(owner: AsyncClient, env: Env):
    from triage.adapters.types import AiVerdict

    plex, _ = await connect(env)
    add_hellboy(env, plex)
    env.fakes.tmdb.set(456740, title="Hellboy", runtime=121, overview="Hellboy fights the Blood Queen.")
    env.fakes.ollama = FakeOllama()
    env.fakes.ollama.answer = AiVerdict(
        category="plex", confidence=0.9, reasoning="The file is the 2019 film."
    )
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None
    ai = check.facts["ai"]
    assert (ai["pick"], ai["confidence"], ai["model"]) == ("plex", 0.9, "qwen3:8b")
    assert "ai_names_plex" in check.facts["judge"]["reasons"]
    assert check.facts["judge"]["verdict"] == "manager_wrong"
    (_system, user, choices) = env.fakes.ollama.prompts[0]
    assert choices == ["manager", "plex"] and "Hellboy (2019).mkv" in user and "Blood Queen" in user
    listed = (await owner.get("/api/v1/plex/checks")).json()["items"][0]
    assert listed["ai_pick"] == "plex"
    sides = (await owner.get(f"/api/v1/plex/checks/{check.id}/sides")).json()
    assert "ai_names_plex" in sides["reasons"]

    # checked again, nothing changed: the AI is not asked again
    await queue_check(env, trigger="recheck")
    await run(env)
    again = await current(env)
    assert again is not None and again.id != check.id and again.facts["ai"]["pick"] == "plex"
    assert len(env.fakes.ollama.prompts) == 1


async def test_the_ai_down_never_holds_the_check_back(owner: AsyncClient, env: Env):
    from triage.adapters.types import ServiceError

    plex, _ = await connect(env)
    add_hellboy(env, plex)
    env.fakes.ollama = FakeOllama()
    env.fakes.ollama.error = ServiceError("Ollama", "timed out")
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.outcome == "wrong_match"
    assert check.facts["ai"]["error"] == "timed out"
    assert not any(r.startswith("ai_") for r in check.facts["judge"]["reasons"])


async def test_no_ai_when_the_owner_never_asks_it(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    add_hellboy(env, plex)
    env.fakes.ollama = FakeOllama()
    await env.settings(ollama={"ask": "never"})
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and "ai" not in check.facts
    assert env.fakes.ollama.prompts == []
