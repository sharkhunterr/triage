"""Undoing a correction (FR-021, FR-022): the previous match comes back, the problem is listed again,
and the history keeps both steps."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from tests.conftest import Env
from tests.integration.test_match_fix import DUNE_1984, DUNE_2021, corrections, offer_dune, wrong_dune
from tests.plex_helpers import add_dune, connect, current, queue_check, run
from triage.adapters.types import ExternalIds
from triage.models import AuditEvent
from triage.worker import match_fix


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(match_fix, "POST_CHECK_WAITS", ())


async def fixed_dune(owner: AsyncClient, env: Env) -> int:
    plex, check_id = await wrong_dune(env)
    offer_dune(plex)
    plex.titles[DUNE_1984] = ("Dune", 1984, ExternalIds(tmdb=841, imdb="tt0087182"))
    await owner.post(f"/api/v1/plex/checks/{check_id}/fix", json={})
    await run(env)
    (correction,) = await corrections(env)
    assert correction.state == "applied"
    return correction.id


async def test_undo_puts_the_previous_match_back_and_lists_the_problem_again(owner: AsyncClient, env: Env):
    correction_id = await fixed_dune(owner, env)
    plex = env.fakes.plex
    assert plex is not None
    response = await owner.post(f"/api/v1/plex/corrections/{correction_id}/undo")
    assert response.status_code == 202
    await run(env)

    assert plex.items["101"].guid == DUNE_1984
    (correction,) = await corrections(env)
    assert correction.state == "undone" and correction.undone_at is not None
    check = await current(env)
    assert check is not None and check.outcome == "wrong_match" and check.state == "open"
    async with env.state.session_factory() as db:
        actions = [e.action for e in await db.scalars(select(AuditEvent).order_by(AuditEvent.id))]
    assert actions[-2:] == ["plex_fix", "plex_undo"]
    again = await owner.post(f"/api/v1/plex/corrections/{correction_id}/undo")
    assert again.status_code == 409


async def test_undo_of_an_unmatched_item_unmatches_it(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    add_dune(env, "unmatched")
    offer_dune(plex)
    await queue_check(env, trigger="recheck")
    await run(env)
    check = await current(env)
    assert check is not None and check.outcome == "unmatched"
    await owner.post(f"/api/v1/plex/checks/{check.id}/fix", json={})
    await run(env)
    assert plex.items["101"].guid == DUNE_2021
    (correction,) = await corrections(env)
    await owner.post(f"/api/v1/plex/corrections/{correction.id}/undo")
    await run(env)
    assert plex.items["101"].guid == "local://101"
    assert plex.writes[-1] == ("unmatch", "101")


async def test_an_undo_plex_refuses_is_recorded(owner: AsyncClient, env: Env):
    correction_id = await fixed_dune(owner, env)
    assert env.fakes.plex is not None
    env.fakes.plex.fail_matches = True
    await owner.post(f"/api/v1/plex/corrections/{correction_id}/undo")
    await run(env)
    (correction,) = await corrections(env)
    assert correction.state == "undo_failed" and correction.error == "plex_error"


async def test_undo_works_in_observation_mode_too(owner: AsyncClient, env: Env):
    correction_id = await fixed_dune(owner, env)
    await env.settings(match_check={"enabled": True, "correction_mode": "report"})
    assert (await owner.post(f"/api/v1/plex/corrections/{correction_id}/undo")).status_code == 202


async def test_the_history_lists_the_corrections_newest_first(owner: AsyncClient, env: Env):
    correction_id = await fixed_dune(owner, env)
    page = (await owner.get("/api/v1/plex/corrections")).json()
    (row,) = page["items"]
    assert row["id"] == correction_id and row["title"] == "Dune" and row["kind"] == "movie"
    assert (row["previous_year"], row["new_year"], row["actor"]) == (1984, 2021, "owner")
    assert page["next_cursor"] is None
    assert (await owner.get("/api/v1/plex/corrections?q=nothing")).json()["items"] == []


async def test_unknown_correction(owner: AsyncClient, env: Env):
    await connect(env)
    assert (await owner.post("/api/v1/plex/corrections/99/undo")).status_code == 404


def test_search_order():
    ids = ExternalIds(tmdb=1, imdb="tt2", tvdb=3)
    assert match_fix.search_titles("movie", ids) == ["imdb-tt2", "tmdb-1"]
    assert match_fix.search_titles("series", ids) == ["tvdb-3", "tmdb-1"]
    assert match_fix.search_titles("movie", ExternalIds(tmdb=5)) == ["tmdb-5"]
