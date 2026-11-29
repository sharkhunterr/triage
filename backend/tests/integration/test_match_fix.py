"""Corrections in Plex (US2, FR-017 to FR-021): one tap applies Plex's Fix Match to the expected title,
checked by reading the item again, put back when Plex does not show it, refused when it is not safe,
and always undoable."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from tests.conftest import Env
from tests.fakes.plex import FakePlex
from tests.plex_helpers import add_dune, add_office, connect, current, queue_check, run
from triage.adapters.types import ExternalIds, PlexCandidate
from triage.models import AuditEvent, PlexCorrection
from triage.worker import match_fix

DUNE_2021 = "plex://movie/dune-2021"
DUNE_1984 = "plex://movie/101"  # the wrong match the fake starts with


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(match_fix, "POST_CHECK_WAITS", ())


def offer_dune(plex: FakePlex, *more: PlexCandidate) -> None:
    """Plex's Fix Match finds Dune (2021) by its IMDb id (and others when given)."""
    plex.candidates["imdb-tt1160419"] = [PlexCandidate(DUNE_2021, "Dune", 2021, 100), *more]
    plex.titles[DUNE_2021] = ("Dune", 2021, ExternalIds(tmdb=438631, imdb="tt1160419"))


async def wrong_dune(env: Env, mode: str = "fix_on_click") -> tuple[FakePlex, int]:
    plex, _ = await connect(env, mode=mode)
    add_dune(env, "wrong")
    await queue_check(env, trigger="recheck")
    await run(env)
    check = await current(env)
    assert check is not None and check.outcome == "wrong_match"
    return plex, check.id


async def corrections(env: Env) -> list[PlexCorrection]:
    async with env.state.session_factory() as db:
        return list(await db.scalars(select(PlexCorrection).order_by(PlexCorrection.id)))


async def audit_actions(env: Env) -> list[tuple[str, str]]:
    async with env.state.session_factory() as db:
        events = await db.scalars(select(AuditEvent).where(AuditEvent.match_check_id.is_not(None)))
        return [(e.action, e.result) for e in events]


async def test_one_tap_corrects_the_match_and_a_fresh_check_closes_it(owner: AsyncClient, env: Env):
    plex, check_id = await wrong_dune(env)
    offer_dune(plex)
    response = await owner.post(f"/api/v1/plex/checks/{check_id}/fix", json={})
    assert response.status_code == 202 and response.json() == {"queued": True}
    await run(env)

    assert plex.items["101"].guid == DUNE_2021 and plex.items["101"].year == 2021
    assert plex.writes == [("match", {"rating_key": "101", "guid": DUNE_2021, "name": "Dune", "year": 2021})]
    (correction,) = await corrections(env)
    assert correction.state == "applied" and correction.actor == "owner"
    assert (correction.previous_guid, correction.previous_year) == (DUNE_1984, 1984)
    assert (correction.new_title, correction.new_year) == ("Dune", 2021)
    now = await current(env)
    assert (
        now is not None and now.outcome == "correct" and now.state == "closed" and now.trigger == "after_fix"
    )
    assert await audit_actions(env) == [("plex_fix", "ok")]
    detail = (await owner.get(f"/api/v1/plex/checks/{check_id}")).json()
    assert detail["state"] == "fixed" and detail["corrections"][0]["state"] == "applied"


async def test_plex_keeping_its_match_is_a_failed_correction_put_back(owner: AsyncClient, env: Env):
    plex, check_id = await wrong_dune(env)
    offer_dune(plex)
    plex.ignore_matches = True  # Plex answers, yet the item keeps its match
    await owner.post(f"/api/v1/plex/checks/{check_id}/fix", json={})
    await run(env)

    (correction,) = await corrections(env)
    assert correction.state == "failed" and correction.error == "not_applied"
    assert plex.items["101"].guid == DUNE_1984
    check = await current(env)
    assert check is not None and check.id == check_id and check.state == "open"
    assert check.facts["last_fix_error"] == "not_applied"
    assert await audit_actions(env) == [("plex_fix_failed", "failed")]


async def test_a_refused_change_is_recorded_and_nothing_else_is_written(owner: AsyncClient, env: Env):
    plex, check_id = await wrong_dune(env)
    offer_dune(plex)
    plex.fail_matches = True
    await owner.post(f"/api/v1/plex/checks/{check_id}/fix", json={})
    await run(env)
    (correction,) = await corrections(env)
    assert correction.state == "failed" and correction.error == "plex_error"
    assert len(plex.writes) == 1  # the refused match only: nothing changed, nothing to put back


async def test_a_change_that_goes_wrong_is_reverted(owner: AsyncClient, env: Env):
    plex, check_id = await wrong_dune(env)
    # Plex's search returns a title that does not carry the expected id once applied
    plex.candidates["imdb-tt1160419"] = [PlexCandidate("plex://movie/other", "Dune Part Two", 2024, 90)]
    plex.titles["plex://movie/other"] = ("Dune Part Two", 2024, ExternalIds(tmdb=693134))
    plex.titles[DUNE_1984] = ("Dune", 1984, ExternalIds(tmdb=841, imdb="tt0087182"))
    await owner.post(f"/api/v1/plex/checks/{check_id}/fix", json={})
    await run(env)
    assert [w[1]["guid"] for w in plex.writes] == ["plex://movie/other", DUNE_1984]
    assert plex.items["101"].guid == DUNE_1984
    (correction,) = await corrections(env)
    assert correction.state == "failed" and correction.error == "not_applied"


async def test_several_titles_found_the_owner_chooses(owner: AsyncClient, env: Env):
    plex, check_id = await wrong_dune(env)
    offer_dune(plex, PlexCandidate("plex://movie/dune-2000", "Dune", 2000, 80))
    found = (await owner.get(f"/api/v1/plex/checks/{check_id}/candidates")).json()
    assert [c["guid"] for c in found] == [DUNE_2021, "plex://movie/dune-2000"]

    await owner.post(f"/api/v1/plex/checks/{check_id}/fix", json={})  # no choice: nothing applied
    await run(env)
    assert plex.writes == [] and (await corrections(env))[0].error == "several_candidates"

    await owner.post(f"/api/v1/plex/checks/{check_id}/fix", json={"candidate_guid": DUNE_2021})
    await run(env)
    assert plex.items["101"].guid == DUNE_2021


async def test_a_guid_plex_did_not_offer_is_never_applied(owner: AsyncClient, env: Env):
    plex, check_id = await wrong_dune(env)
    offer_dune(plex)
    await owner.post(f"/api/v1/plex/checks/{check_id}/fix", json={"candidate_guid": "plex://movie/evil"})
    await run(env)
    assert plex.writes == [] and (await corrections(env))[0].error == "candidate_unknown"


async def test_observation_mode_offers_no_correction(owner: AsyncClient, env: Env):
    plex, check_id = await wrong_dune(env, mode="report")
    offer_dune(plex)
    detail = (await owner.get(f"/api/v1/plex/checks/{check_id}")).json()
    assert "fix" not in detail["actions"]
    response = await owner.post(f"/api/v1/plex/checks/{check_id}/fix", json={})
    assert response.status_code == 403 and response.json()["error"]["code"] == "report_mode"
    await run(env)
    assert plex.writes == []


@pytest.mark.parametrize("plex_state", ["right", None])
async def test_what_is_not_a_wrong_match_cannot_be_corrected(owner: AsyncClient, env: Env, plex_state):
    await connect(env)
    add_dune(env, plex_state)
    await queue_check(env, trigger="recheck")
    await run(env)
    check = await current(env)
    assert check is not None
    response = await owner.post(f"/api/v1/plex/checks/{check.id}/fix", json={})
    assert response.status_code == 409 and response.json()["error"]["code"] == "not_fixable"


async def test_a_series_is_searched_by_its_tvdb_id(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    add_office(env, "wrong")
    plex.candidates["tvdb-73244"] = [PlexCandidate("plex://show/office-us", "The Office (US)", 2005, 100)]
    plex.titles["plex://show/office-us"] = ("The Office (US)", 2005, ExternalIds(tvdb=73244))
    await queue_check(env, "series", 1, "recheck")
    await run(env)
    check = await current(env, "series", 1)
    assert check is not None and check.outcome == "wrong_match"
    await owner.post(f"/api/v1/plex/checks/{check.id}/fix", json={})
    await run(env)
    assert plex.items["201"].ids.tvdb == 73244
    searched = [c[1]["title"] for c in plex.calls if c[0] == "matches"]
    assert searched[0] == "tvdb-73244"


async def test_the_fix_needs_a_signed_in_owner_and_the_csrf_header(client: AsyncClient, env: Env):
    response = await client.post("/api/v1/plex/checks/1/fix", json={})
    assert response.status_code == 401


async def test_without_csrf_header_a_fix_is_refused(owner: AsyncClient, env: Env):
    _, check_id = await wrong_dune(env)
    response = await owner.post(f"/api/v1/plex/checks/{check_id}/fix", json={}, headers={"X-Triage-CSRF": ""})
    assert response.status_code == 403
