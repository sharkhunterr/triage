"""Define (#46): Plex and Radarr both hold a wrong title. The owner finds the right one on TMDB,
Plex takes it (checked, undoable), Radarr is left to fix there and the problem leaves the list."""

import pytest
from httpx import AsyncClient

from tests.conftest import Env
from tests.integration.test_match_fix import audit_actions, corrections, wrong_dune
from tests.plex_helpers import current, queue_check, run
from triage.adapters.types import ExternalIds, PlexCandidate, TmdbHit
from triage.worker import match_fix, match_replace

DUNE_PART_TWO = "plex://movie/dune-part-two"


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(match_fix, "POST_CHECK_WAITS", ())
    monkeypatch.setattr(match_replace, "FILE_WAITS", ())


async def test_a_defined_title_goes_to_plex_and_to_radarr(owner: AsyncClient, env: Env):
    plex, check_id = await wrong_dune(env)  # Radarr: Dune (2021); Plex: Dune (1984)
    await env.settings(tmdb={"api_key": "k"})
    assert env.fakes.tmdb is not None and env.fakes.radarr is not None
    radarr = env.fakes.radarr
    radarr.catalog = {693134: ("Dune: Part Two", 2024), 438631: ("Dune", 2021)}
    radarr.files_on_disk = {radarr.library[12].path or ""}
    env.fakes.tmdb.hits["dune part two"] = [TmdbHit(693134, "Dune: Part Two", 2024, None, "Paul joins.")]
    env.fakes.tmdb.set(693134, title="Dune : Deuxième partie", year=2024, imdb_id="tt15239678")
    plex.candidates["imdb-tt15239678"] = [PlexCandidate(DUNE_PART_TWO, "Dune: Part Two", 2024, 100)]
    plex.titles[DUNE_PART_TWO] = ("Dune: Part Two", 2024, ExternalIds(tmdb=693134, imdb="tt15239678"))

    found = (await owner.get("/api/v1/titles/search", params={"q": "Dune Part Two"})).json()
    assert found == [
        {
            "tmdb_id": 693134,
            "title": "Dune: Part Two",
            "year": 2024,
            "poster_url": None,
            "overview": "Paul joins.",
        }
    ]
    detail = (await owner.get(f"/api/v1/plex/checks/{check_id}")).json()
    assert "define" in detail["actions"]
    response = await owner.post(f"/api/v1/plex/checks/{check_id}/define", json={"tmdb_id": 693134})
    assert response.status_code == 202 and response.json() == {"queued": True}
    await run(env)

    assert plex.items["101"].guid == DUNE_PART_TWO
    (correction,) = await corrections(env)
    assert correction.state == "applied" and correction.target_ids["tmdb"] == 693134
    actions = await audit_actions(env)
    assert ("plex_define", "ok") in actions and ("radarr_replace", "ok") in actions
    # Radarr took the defined title on the same folder: Plex and Radarr agree
    (movie,) = radarr.library.values()
    assert movie.tmdb_id == 693134 and movie.has_file
    now = await current(env, manager_id=movie.id)
    assert now is not None and now.outcome == "correct"
    assert (await owner.get("/api/v1/plex/checks")).json()["items"] == []
    await queue_check(env, trigger="recheck")  # the old Radarr id is gone: nothing comes back
    await run(env)
    assert (await owner.get("/api/v1/plex/checks")).json()["items"] == []


async def test_define_is_refused_for_radarr_s_own_title_and_in_observation(owner: AsyncClient, env: Env):
    _, check_id = await wrong_dune(env)
    same = await owner.post(f"/api/v1/plex/checks/{check_id}/define", json={"tmdb_id": 438631})
    assert same.status_code == 409
    await env.settings(match_check={"correction_mode": "report"})
    observed = await owner.post(f"/api/v1/plex/checks/{check_id}/define", json={"tmdb_id": 693134})
    assert observed.status_code == 403


async def test_search_needs_tmdb(owner: AsyncClient, env: Env):
    env.fakes.tmdb = None
    response = await owner.get("/api/v1/titles/search", params={"q": "Dune"})
    assert response.status_code == 503
