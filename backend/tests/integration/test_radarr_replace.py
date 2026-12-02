"""Replacing a wrong title in Radarr (#49): the entry removed without its files, the right title
added on the same folder and profile without a search, the file taken back; otherwise the previous
title put back. Undone by the reverse replacement."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from tests.conftest import Env
from tests.integration.test_match_fix import audit_actions
from tests.integration.test_plex_evidence import add_proposition
from tests.plex_helpers import connect, current, queue_check, run
from triage.models import RadarrReplacement
from triage.worker import match_replace

FOLDER = "/movies/La Proposition (2009)"


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(match_replace, "FILE_WAITS", ())


async def proposition(env: Env, mode: str = "fix_on_click") -> int:
    plex, _ = await connect(env, mode=mode)
    add_proposition(env, plex)  # Radarr: Une proposition (12 min short); Plex: La Proposition
    assert env.fakes.radarr is not None
    env.fakes.radarr.catalog = {18240: ("La Proposition", 2009), 693327: ("Une proposition", 2009)}
    env.fakes.radarr.files_on_disk = {FOLDER}
    env.fakes.radarr.profiles[12] = 6
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.facts["judge"]["verdict"] == "manager_wrong"
    return check.id


async def replacements(env: Env) -> list[RadarrReplacement]:
    async with env.state.session_factory() as db:
        return list(await db.scalars(select(RadarrReplacement).order_by(RadarrReplacement.id)))


async def test_radarr_takes_plex_s_title_on_the_same_folder_and_can_be_undone(owner: AsyncClient, env: Env):
    check_id = await proposition(env)
    radarr = env.fakes.radarr
    assert radarr is not None
    detail = (await owner.get(f"/api/v1/plex/checks/{check_id}")).json()
    assert "replace" in detail["actions"]
    response = await owner.post(f"/api/v1/plex/checks/{check_id}/replace-in-radarr", json={})
    assert response.status_code == 202 and response.json() == {"queued": True}
    await run(env)

    (movie,) = radarr.library.values()
    assert (movie.tmdb_id, movie.title, movie.path, movie.has_file) == (18240, "La Proposition", FOLDER, True)
    assert radarr.profiles[movie.id] == 6  # same quality profile
    calls = [c for c, _ in radarr.calls]
    assert calls.index("remove_keeping_files") < calls.index("add_at") < calls.index("rescan")
    (done,) = await replacements(env)
    assert (done.state, done.old_tmdb_id, done.new_movie_id, done.new_title) == (
        "applied",
        693327,
        movie.id,
        "La Proposition",
    )
    assert ("radarr_replace", "ok") in await audit_actions(env)
    # the next check of the new movie finds Plex and Radarr agreeing
    now = await current(env, manager_id=movie.id)
    assert now is not None and now.outcome == "correct"
    detail = (await owner.get(f"/api/v1/plex/checks/{check_id}")).json()
    assert detail["replacements"][0]["state"] == "applied"

    undo = await owner.post(f"/api/v1/radarr/replacements/{done.id}/undo")
    assert undo.status_code == 202
    await run(env)
    (back,) = radarr.library.values()
    assert (back.tmdb_id, back.path, back.has_file) == (693327, FOLDER, True)
    assert (await replacements(env))[0].state == "undone"


async def test_a_file_radarr_does_not_take_back_puts_the_previous_title_back(owner: AsyncClient, env: Env):
    check_id = await proposition(env)
    radarr = env.fakes.radarr
    assert radarr is not None
    radarr.files_on_disk = set()  # the rescan finds nothing under the new title
    await owner.post(f"/api/v1/plex/checks/{check_id}/replace-in-radarr", json={})
    await run(env)
    (movie,) = radarr.library.values()
    assert (movie.tmdb_id, movie.path) == (693327, FOLDER)
    (failed,) = await replacements(env)
    assert (failed.state, failed.error) == ("failed", "file_not_taken")


async def test_a_title_radarr_refuses_leaves_the_previous_one(owner: AsyncClient, env: Env):
    check_id = await proposition(env)
    radarr = env.fakes.radarr
    assert radarr is not None
    radarr.refuse_add = {18240}
    await owner.post(f"/api/v1/plex/checks/{check_id}/replace-in-radarr", json={})
    await run(env)
    (movie,) = radarr.library.values()
    assert movie.tmdb_id == 693327 and movie.path == FOLDER
    assert (await replacements(env))[0].error == "add_refused"


async def test_never_in_observation_mode_nor_for_radarr_s_own_title(owner: AsyncClient, env: Env):
    check_id = await proposition(env)
    same = await owner.post(f"/api/v1/plex/checks/{check_id}/replace-in-radarr", json={"tmdb_id": 693327})
    assert same.status_code == 409
    await env.settings(match_check={"correction_mode": "report"})
    observed = await owner.post(f"/api/v1/plex/checks/{check_id}/replace-in-radarr", json={})
    assert observed.status_code == 403
    assert all(c not in ("remove_keeping_files", "add_at") for c, _ in env.fakes.radarr.calls)  # type: ignore[union-attr]


async def test_nothing_is_removed_when_the_right_title_is_already_in_radarr(owner: AsyncClient, env: Env):
    check_id = await proposition(env)
    radarr = env.fakes.radarr
    assert radarr is not None
    radarr.add(30, "La Proposition", folder="/movies/elsewhere", year=2009, tmdb_id=18240)
    await owner.post(f"/api/v1/plex/checks/{check_id}/replace-in-radarr", json={})
    await run(env)
    assert all(c != "remove_keeping_files" for c, _ in radarr.calls)
    assert radarr.library[12].tmdb_id == 693327
    assert (await replacements(env))[0].error == "add_refused"


async def test_a_problem_put_aside_as_radarr_s_mistake_can_still_be_replaced(owner: AsyncClient, env: Env):
    check_id = await proposition(env)
    assert (await owner.post(f"/api/v1/plex/checks/{check_id}/manager-wrong")).status_code == 200
    detail = (await owner.get(f"/api/v1/plex/checks/{check_id}")).json()
    assert detail["state"] == "ignored" and "replace" in detail["actions"]
    await owner.post(f"/api/v1/plex/checks/{check_id}/replace-in-radarr", json={})
    await run(env)
    (movie,) = env.fakes.radarr.library.values()  # type: ignore[union-attr]
    assert movie.tmdb_id == 18240


async def test_nothing_is_removed_when_the_wrong_title_left_tmdb(owner: AsyncClient, env: Env):
    # it could not be put back if anything failed: the owner fixes it in Radarr
    check_id = await proposition(env)
    radarr = env.fakes.radarr
    assert radarr is not None
    del radarr.catalog[693327]
    await owner.post(f"/api/v1/plex/checks/{check_id}/replace-in-radarr", json={})
    await run(env)
    assert all(c not in ("remove_keeping_files", "add_at") for c, _ in radarr.calls)
    assert radarr.library[12].tmdb_id == 693327
    assert (await replacements(env))[0].error == "previous_gone"


async def test_the_dashboard_counts_the_matching_and_the_corrections(owner: AsyncClient, env: Env):
    check_id = await proposition(env)
    before = (await owner.get("/api/v1/plex/stats")).json()
    assert before["checked"] == 1 and before["correct"] == 0 and before["corrected"] == 0
    assert before["open_by_outcome"] == [{"outcome": "wrong_match", "count": 1}]
    assert len(before["days"]) == 30 and before["latest"] == []

    await owner.post(f"/api/v1/plex/checks/{check_id}/replace-in-radarr", json={})
    await run(env)
    after = (await owner.get("/api/v1/plex/stats")).json()
    # the new Radarr movie's check is correct; the old one's is superseded
    assert after["open_by_outcome"] == []
    assert (after["corrected"], after["corrected_by_triage"], after["corrected_last_30_days"]) == (1, 0, 1)
    assert after["days"][-1]["radarr"] == 1
    (latest,) = after["latest"]
    assert (latest["kind"], latest["action"], latest["before_title"], latest["after_title"]) == (
        "radarr",
        "replace",
        "Une proposition",
        "La Proposition",
    )
    assert latest["check_id"] == check_id
