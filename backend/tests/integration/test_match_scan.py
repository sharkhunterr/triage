"""Checks of a whole library against Plex (US3, FR-023 to FR-025): one read of Plex per scan, one
check per item, progress and cancel, counts per outcome, and never a Plex write by themselves."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from tests.conftest import Env
from tests.fakes.seerr import FakeSeerr
from tests.integration.test_match_fix import DUNE_2021, offer_dune
from tests.plex_helpers import add_dune, add_office, connect, run
from triage.adapters.types import NamingConfig, RootFolder
from triage.models import MatchCheck, PlexCorrection
from triage.worker import match_fix


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(match_fix, "POST_CHECK_WAITS", ())


async def library(env: Env, mode: str = "fix_on_click") -> None:
    """/movies holds Dune (wrong in Plex), Heat (right) and Amélie (not in Plex)."""
    plex, _ = await connect(env, mode=mode)
    assert env.fakes.radarr is not None
    env.fakes.radarr.folders.append(RootFolder("/movies"))
    add_dune(env, "wrong")
    offer_dune(plex)
    env.fakes.radarr.add(20, "Heat", folder="/movies", year=1995, tmdb_id=949)
    plex.add_movie("120", "Heat", 1995, "/data/movies/Heat (1995)", tmdb=949)
    env.fakes.radarr.add(21, "Amélie", folder="/movies", year=2001, tmdb_id=194)
    env.fakes.radarr.add(22, "Elsewhere", folder="/media/films", year=2001, tmdb_id=5)


async def scan_movies(owner: AsyncClient) -> dict:
    response = await owner.post(
        "/api/v1/plex/scans", json={"manager": "radarr", "root_folder_path": "/movies/"}
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize("mode", ["report", "fix_on_click", "fix_auto"])
async def test_a_scan_lists_every_gap_and_changes_nothing(owner: AsyncClient, env: Env, mode: str):
    await library(env, mode)
    scan = await scan_movies(owner)
    assert scan["state"] == "running"
    await run(env)

    done = (await owner.get(f"/api/v1/plex/scans/{scan['id']}")).json()
    assert (done["state"], done["total"], done["done"]) == ("done", 3, 3)
    assert done["counts"] == {"wrong_match": 1, "correct": 1, "not_in_plex": 1}
    assert done["fixable"] == 1
    assert env.fakes.plex is not None and env.fakes.plex.writes == []
    reads = [c for c in env.fakes.plex.calls if c[0] == "library_items"]
    assert reads == [("library_items", "1")]  # one read of the movie library for the whole scan
    listed = (await owner.get(f"/api/v1/plex/checks?scan={scan['id']}")).json()
    assert [i["title"] for i in listed["items"]] == ["Dune"]  # Amélie, not in Plex yet: counted only


async def test_fix_all_certain_corrects_only_what_plex_finds_alone(owner: AsyncClient, env: Env):
    await library(env)
    plex = env.fakes.plex
    assert plex is not None and env.fakes.sonarr is not None
    scan = await scan_movies(owner)
    await run(env)
    response = await owner.post(f"/api/v1/plex/scans/{scan['id']}/fix-certain")
    assert response.status_code == 202 and response.json() == {"queued": 1}
    await run(env)
    assert plex.items["101"].guid == DUNE_2021


async def test_fix_all_certain_leaves_uncertain_items_without_a_trace(owner: AsyncClient, env: Env):
    await library(env)
    plex = env.fakes.plex
    assert plex is not None
    plex.candidates["imdb-tt1160419"] = []  # Plex finds nothing: not certain
    scan = await scan_movies(owner)
    await run(env)
    await owner.post(f"/api/v1/plex/scans/{scan['id']}/fix-certain")
    await run(env)
    assert plex.writes == []
    async with env.state.session_factory() as db:
        assert list(await db.scalars(select(PlexCorrection))) == []


async def test_observation_mode_refuses_fix_all_certain(owner: AsyncClient, env: Env):
    await library(env, "report")
    scan = await scan_movies(owner)
    await run(env)
    response = await owner.post(f"/api/v1/plex/scans/{scan['id']}/fix-certain")
    assert response.status_code == 403


async def test_a_scan_can_be_cancelled_and_deleted(owner: AsyncClient, env: Env):
    await library(env)
    scan = await scan_movies(owner)
    assert (
        await owner.post("/api/v1/plex/scans", json={"manager": "radarr", "root_folder_path": "/movies"})
    ).status_code == 409
    cancelled = (await owner.post(f"/api/v1/plex/scans/{scan['id']}/cancel")).json()
    assert cancelled["state"] == "cancelled"
    await run(env)
    assert env.fakes.plex is not None and env.fakes.plex.writes == []
    assert (await owner.delete(f"/api/v1/plex/scans/{scan['id']}")).status_code == 204
    assert (await owner.get(f"/api/v1/plex/scans/{scan['id']}")).status_code == 404


async def test_deleting_a_scan_closes_its_open_problems_and_keeps_corrections(owner: AsyncClient, env: Env):
    await library(env)
    scan = await scan_movies(owner)
    await run(env)
    await owner.post(f"/api/v1/plex/scans/{scan['id']}/fix-certain")
    await run(env)
    assert (await owner.delete(f"/api/v1/plex/scans/{scan['id']}")).status_code == 204
    async with env.state.session_factory() as db:
        assert len(list(await db.scalars(select(PlexCorrection)))) == 1
        checks = list(await db.scalars(select(MatchCheck)))
        assert all(c.scan_id is None for c in checks)
        assert not [c for c in checks if c.state == "open" and c.superseded_by is None]


async def test_series_are_scanned_from_a_sonarr_root_folder(owner: AsyncClient, env: Env):
    await connect(env)
    add_office(env, "wrong")
    response = await owner.post("/api/v1/plex/scans", json={"manager": "sonarr", "root_folder_path": "/tv"})
    assert response.status_code == 201
    await run(env)
    done = (await owner.get(f"/api/v1/plex/scans/{response.json()['id']}")).json()
    assert done["counts"] == {"wrong_match": 1}


async def test_only_a_root_folder_of_the_app_can_be_scanned(owner: AsyncClient, env: Env):
    await library(env)
    response = await owner.post("/api/v1/plex/scans", json={"manager": "radarr", "root_folder_path": "/etc"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "unknown_root_folder"


async def test_the_naming_tip_shows_until_the_folder_format_carries_the_id(owner: AsyncClient, env: Env):
    await connect(env)
    assert env.fakes.radarr is not None and env.fakes.sonarr is not None
    tips = (await owner.get("/api/v1/plex/tips")).json()
    assert {(t["service"], t["hint"]) for t in tips} == {
        ("radarr", "{tmdb-{TmdbId}}"),
        ("sonarr", "{tvdb-{TvdbId}}"),
    }
    env.fakes.radarr.naming = NamingConfig("{Movie Title} ({Release Year}) {tmdb-{TmdbId}}")
    env.fakes.sonarr.naming = NamingConfig("{Series TitleYear} {tvdb-{TvdbId}}")
    assert (await owner.get("/api/v1/plex/tips")).json() == []
    status = (await owner.get("/api/v1/status")).json()
    assert status["tips"] == []


async def test_no_naming_tip_without_plex(owner: AsyncClient, env: Env):
    status = (await owner.get("/api/v1/status")).json()
    assert status["tips"] == []


async def test_a_scan_reads_the_requests_once_and_keeps_each_one(owner: AsyncClient, env: Env):
    await library(env)
    env.fakes.seerr = FakeSeerr()
    env.fakes.seerr.add(3, tmdb_id=949, requested_by="Léo", radarr_id=20)
    env.fakes.seerr.add(4, tmdb_id=438631, requested_by="Alice")
    scan = await scan_movies(owner)
    await run(env)
    assert env.fakes.seerr.sweeps == 1  # one read of the requests for the whole scan
    async with env.state.session_factory() as db:
        checks = {
            c.manager_id: c
            for c in await db.scalars(select(MatchCheck).where(MatchCheck.scan_id == scan["id"]))
        }
    assert checks[20].request is not None and checks[20].request["requested_by"] == "Léo"
    assert checks[12].request is not None and checks[12].request["requested_by"] == "Alice"
    assert checks[21].request is None
    assert not any(c.request_mismatch for c in checks.values())
