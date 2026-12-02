"""A Plex item that merged two titles is split on the owner's action, checked, and undone by
merging the parts back (#43; Constitution 1.2.0 Principle I)."""

import pytest
from httpx import AsyncClient

from tests.conftest import Env
from tests.fakes.plex import FakePlex
from tests.plex_helpers import connect, current, queue_check, run
from triage.worker import match_fix


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(match_fix, "POST_CHECK_WAITS", ())


def two_dunes(env: Env, plex: FakePlex, *, stray: bool = False) -> None:
    """Radarr's Dune (2021) and Dune (1984); Plex merged both folders into its 1984 item. ``stray``:
    the 1984 folder is no Radarr movie's (a leftover copy)."""
    assert env.fakes.radarr is not None
    env.fakes.radarr.add(12, "Dune", folder="/movies", year=2021, tmdb_id=438631, path="/movies/Dune (2021)")
    if not stray:
        env.fakes.radarr.add(13, "Dune", folder="/movies", year=1984, tmdb_id=841, path="/movies/Dune (1984)")
    plex.add_movie("101", "Dune", 1984, "/data/movies/Dune (1984)", "/data/movies/Dune (2021)", tmdb=841)


async def test_two_titles_plex_merged_are_split_and_merged_back(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    two_dunes(env, plex)
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.outcome == "merged"
    assert check.facts["merge"]["cause"] == "plex_merged"
    detail = (await owner.get(f"/api/v1/plex/checks/{check.id}")).json()
    assert "split" in detail["actions"] and detail["can_split"] is True
    assert detail["merged_with"][0]["title"] == "Dune" and detail["merged_with"][0]["year"] == 1984
    assert plex.writes == []  # nothing changes before the owner's action

    response = await owner.post(f"/api/v1/plex/checks/{check.id}/split")
    assert response.status_code == 202 and response.json() == {"queued": True}
    await run(env)
    assert [c for c, _ in plex.writes] == ["split"]
    assert plex.items["101"].folders == ("/data/movies/Dune (1984)",)
    assert plex.items["10101"].folders == ("/data/movies/Dune (2021)",)
    corrections = (await owner.get(f"/api/v1/plex/checks/{check.id}")).json()["corrections"]
    assert [(c["action"], c["state"]) for c in corrections] == [("split", "applied")]
    after = await current(env)
    assert after is not None and after.outcome == "unmatched"  # the part waits for Plex's agent

    undo = await owner.post(f"/api/v1/plex/corrections/{corrections[0]['id']}/undo")
    assert undo.status_code == 202
    await run(env)
    assert set(plex.items["101"].folders) == {"/data/movies/Dune (1984)", "/data/movies/Dune (2021)"}
    assert "10101" not in plex.items
    history = (await owner.get("/api/v1/plex/corrections")).json()["items"]
    assert [(c["action"], c["state"]) for c in history] == [("split", "undone")]


async def test_a_leftover_copy_is_not_split_nor_listed(owner: AsyncClient, env: Env):
    """Nothing in Triage acts on a copy outside Radarr: the check is closed, out of the list."""
    plex, _ = await connect(env)
    two_dunes(env, plex, stray=True)
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.facts["merge"]["cause"] == "stray"
    assert check.state == "closed"
    listed = (await owner.get("/api/v1/plex/checks")).json()["items"]
    assert check.id not in [c["id"] for c in listed]
    detail = (await owner.get(f"/api/v1/plex/checks/{check.id}")).json()
    assert detail["merge_cause"] == "stray" and "split" not in detail["actions"]
    assert detail["merged_with"] == [
        {"folder": "/data/movies/Dune (1984)", "title": None, "year": None, "check_id": None}
    ]
    response = await owner.post(f"/api/v1/plex/checks/{check.id}/split")
    assert response.status_code == 409
    assert plex.writes == []


async def test_no_split_in_observation_mode(owner: AsyncClient, env: Env):
    plex, _ = await connect(env, mode="report")
    two_dunes(env, plex)
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.facts["merge"]["cause"] == "plex_merged"
    assert (await owner.post(f"/api/v1/plex/checks/{check.id}/split")).status_code == 403
    assert plex.writes == []


async def test_a_split_plex_ignores_is_reported_failed(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    two_dunes(env, plex)
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None
    plex.ignore_matches = True  # Plex answers, but the item stays merged
    await owner.post(f"/api/v1/plex/checks/{check.id}/split")
    await run(env)
    corrections = (await owner.get(f"/api/v1/plex/checks/{check.id}")).json()["corrections"]
    assert [(c["action"], c["state"], c["error"]) for c in corrections] == [
        ("split", "failed", "not_applied")
    ]
