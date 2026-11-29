"""Automatic corrections (US4, FR-019, FR-022): in "fix automatically" mode a new arrival's certain
wrong match is corrected alone; anything uncertain waits for the owner; an undone automatic
correction is never redone."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from tests.conftest import Env
from tests.integration.test_match_fix import DUNE_1984, DUNE_2021, corrections, offer_dune
from tests.plex_helpers import add_dune, connect, current, queue_check, run
from triage.adapters.types import ExternalIds, PlexCandidate
from triage.core.settings import AppSettings
from triage.models import AuditEvent, MatchCheck
from triage.worker import match_fix


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(match_fix, "POST_CHECK_WAITS", ())


async def arrival(env: Env, plex_state: str = "wrong") -> None:
    add_dune(env, plex_state)
    await queue_check(env)
    await run(env, seconds=61)
    await run(env)


async def test_a_certain_wrong_match_is_corrected_without_the_owner(env: Env):
    plex, _ = await connect(env, mode="fix_auto")
    offer_dune(plex)
    await arrival(env)
    assert plex.items["101"].guid == DUNE_2021
    (correction,) = await corrections(env)
    assert correction.actor == "triage" and correction.state == "applied"
    async with env.state.session_factory() as db:
        events = list(await db.scalars(select(AuditEvent).where(AuditEvent.action == "plex_auto_fix")))
    assert len(events) == 1 and events[0].actor == "triage"
    check = await current(env)
    assert check is not None and check.outcome == "correct"


async def test_the_dashboard_counts_the_automatic_corrections(owner: AsyncClient, env: Env):
    plex, _ = await connect(env, mode="fix_auto")
    offer_dune(plex)
    await arrival(env)
    assert (await owner.get("/api/v1/plex/summary")).json()["auto_fixed"] == 1


async def test_several_candidates_is_not_certain_and_waits_for_the_owner(env: Env):
    plex, _ = await connect(env, mode="fix_auto")
    offer_dune(plex, PlexCandidate("plex://movie/dune-2000", "Dune", 2000, 80))
    await arrival(env)
    assert plex.writes == [] and await corrections(env) == []
    check = await current(env)
    assert check is not None and check.state == "open" and check.facts["auto_fix"] == "several_candidates"


@pytest.mark.parametrize("mode", ["fix_on_click", "report"])
async def test_other_modes_never_correct_alone(env: Env, mode: str):
    plex, _ = await connect(env, mode=mode)
    offer_dune(plex)
    await arrival(env)
    assert plex.writes == []


async def test_what_does_not_match_the_request_is_never_corrected_alone(env: Env):
    await connect(env, mode="fix_auto")
    add_dune(env, "wrong")
    await queue_check(env, trigger="recheck")
    await run(env)
    check = await current(env)
    assert check is not None
    settings = AppSettings.model_validate({"match_check": {"enabled": True, "correction_mode": "fix_auto"}})
    assert match_fix.auto_fix_allowed(check, settings)
    check.request_mismatch = True
    assert not match_fix.auto_fix_allowed(check, settings)
    check.request_mismatch, check.scan_id = False, 1
    assert not match_fix.auto_fix_allowed(check, settings)


async def test_an_undone_automatic_correction_is_never_redone(owner: AsyncClient, env: Env):
    plex, _ = await connect(env, mode="fix_auto")
    offer_dune(plex)
    plex.titles[DUNE_1984] = ("Dune", 1984, ExternalIds(tmdb=841, imdb="tt0087182"))
    await arrival(env)
    (correction,) = await corrections(env)
    await owner.post(f"/api/v1/plex/corrections/{correction.id}/undo")
    await run(env)
    assert plex.items["101"].guid == DUNE_1984
    check = await current(env)
    assert check is not None and check.auto_fix_blocked and check.outcome == "wrong_match"

    # a new import of the same movie: listed again, still not corrected alone
    env.clock.advance(minutes=30)
    await queue_check(env)
    await run(env, seconds=61)
    await run(env)
    assert plex.items["101"].guid == DUNE_1984
    assert len(await corrections(env)) == 1
    check = await current(env)
    assert check is not None and check.state == "open" and check.auto_fix_blocked
    # the owner may still correct it by hand
    await env.settings(match_check={"enabled": True, "correction_mode": "fix_auto"})
    response = await owner.post(f"/api/v1/plex/checks/{check.id}/fix", json={})
    assert response.status_code == 202


async def test_the_owner_settling_it_first_wins(env: Env):
    plex, _ = await connect(env)
    offer_dune(plex)
    add_dune(env, "wrong")
    await queue_check(env, trigger="recheck")
    await run(env)
    await env.settings(match_check={"enabled": True, "correction_mode": "fix_auto"})
    async with env.state.session_factory() as db:
        check = await db.scalar(select(MatchCheck).order_by(MatchCheck.id.desc()))
        assert check is not None
        await match_fix.enqueue_fix(db, check, match_fix.TRIAGE)
        check.state = "ignored"  # the owner dismissed it before the correction ran
        await db.commit()
    await run(env)
    assert plex.writes == [] and await corrections(env) == []
