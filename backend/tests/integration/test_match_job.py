"""The ``match_check`` job (US1, FR-006 to FR-013): waits for Plex, compares, records one current
check per movie or series. Never writes anything to Plex."""

from datetime import timedelta

from tests.conftest import Env
from tests.fakes.seerr import FakeSeerr
from tests.helpers import work_items
from tests.plex_helpers import (
    add_dune,
    add_office,
    all_checks,
    connect,
    current,
    pending_checks,
    queue_check,
    run,
)
from triage.models import MatchCheck


async def test_plex_has_the_item_the_outcome_is_recorded(env: Env):
    plex, _ = await connect(env)
    add_dune(env, "right")
    await queue_check(env)
    assert await run(env) == 0  # the first look waits a minute: Plex's watcher picks the file up
    await run(env, minutes=1)

    check = await current(env)
    assert check is not None
    assert (check.outcome, check.state, check.trigger, check.request_mismatch) == (
        "correct",
        "closed",
        "import",
        False,
    )
    assert (check.manager_title, check.manager_year, check.manager_folder) == (
        "Dune",
        2021,
        "/movies/Dune (2021)",
    )
    assert check.manager_ids == {"tmdb": 438631, "imdb": "tt1160419", "tvdb": None}
    assert [i["rating_key"] for i in check.plex_items] == ["101"]
    assert check.facts["plex_folder"] == "/data/movies/Dune (2021)"
    assert await pending_checks(env) == []
    assert plex.writes == []


async def test_a_wrong_match_stays_open(env: Env):
    plex, _ = await connect(env)
    add_dune(env, "wrong")
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and (check.outcome, check.state) == ("wrong_match", "open")
    assert check.plex_items[0]["year"] == 1984
    assert plex.writes == []


async def test_a_series_is_checked_once_from_its_folder(env: Env):
    plex, _ = await connect(env)
    add_office(env, "wrong")
    await queue_check(env, "series", 1)
    await run(env, minutes=1)
    (check,) = await all_checks(env)
    assert (check.kind, check.manager_id, check.outcome) == ("series", 1, "wrong_match")
    assert check.manager_ids == {"tmdb": 2316, "imdb": "tt0386676", "tvdb": 73244}
    assert plex.writes == []


async def test_waiting_for_plex_at_increasing_delays_until_it_has_the_item(env: Env):
    plex, _ = await connect(env)
    add_dune(env, plex=None)
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and (check.outcome, check.state) == ("waiting", "open")
    (next_try,) = await pending_checks(env)
    assert next_try.next_attempt_at == env.clock.current + timedelta(minutes=2)

    await run(env, minutes=2)
    (next_try,) = await pending_checks(env)
    assert next_try.next_attempt_at == env.clock.current + timedelta(minutes=5)

    plex.add_movie("101", "Dune", 2021, "/data/movies/Dune (2021)", tmdb=438631)
    await run(env, minutes=5)
    (check,) = await all_checks(env)  # the waiting check became the outcome: one check, not three
    assert check.outcome == "correct"
    assert await pending_checks(env) == []


async def test_not_in_plex_at_the_end_of_the_window_then_checked_daily(env: Env):
    plex, _ = await connect(env, window=10)
    add_dune(env, plex=None)
    await queue_check(env)
    for minutes in (1, 2, 5):  # t = 1, 3, 8: still within the 10 minutes
        await run(env, minutes=minutes)
        check = await current(env)
        assert check is not None and check.outcome == "waiting"
    (last_try,) = await pending_checks(env)
    assert last_try.next_attempt_at == env.clock.current + timedelta(minutes=2)  # capped at the window's end
    await run(env, minutes=2)

    check = await current(env)
    # not a problem to settle: closed, out of the list, still looked at daily
    assert check is not None and (check.outcome, check.state) == ("not_in_plex", "closed")
    (daily,) = await pending_checks(env)
    assert daily.next_attempt_at == env.clock.current + timedelta(days=1)

    plex.add_movie("101", "Dune", 2021, "/data/movies/Dune (2021)", tmdb=438631)
    await run(env, days=1)
    check = await current(env)
    assert check is not None and (check.outcome, check.state) == ("correct", "closed")
    assert await pending_checks(env) == []


async def test_plex_unreachable_the_check_waits_without_an_outcome(env: Env):
    plex, _ = await connect(env)
    add_dune(env, "wrong")
    plex.down = True
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and (check.outcome, check.state) == ("waiting", "open")
    assert check.facts["outage"]["service"] == "Plex"
    (retry,) = await pending_checks(env)
    assert retry.next_attempt_at > env.clock.current
    assert [i for i in await work_items(env, "match_check") if i.state == "failed"] == []

    plex.down = False
    await run(env, minutes=5)
    (check,) = await all_checks(env)
    assert check.outcome == "wrong_match"


async def test_radarr_unreachable_the_check_waits_too(env: Env):
    await connect(env)
    add_dune(env, "wrong")
    assert env.fakes.radarr is not None
    env.fakes.radarr.down = True
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.outcome == "waiting"
    assert check.facts["outage"]["service"] == "Radarr"


async def test_a_new_check_supersedes_the_previous_and_closes_it_when_correct(env: Env):
    plex, _ = await connect(env)
    add_dune(env, "wrong")
    await queue_check(env)
    await run(env, minutes=1)
    first = await current(env)
    assert first is not None and first.outcome == "wrong_match"
    async with env.state.session_factory() as db:
        row = await db.get(MatchCheck, first.id)
        assert row is not None
        row.auto_fix_blocked = True  # the owner undid an automatic correction (US4)
        await db.commit()

    plex.add_movie("101", "Dune", 2021, "/data/movies/Dune (2021)", tmdb=438631)  # fixed by hand in Plex
    await queue_check(env, trigger="recheck")
    await run(env)
    old, new = await all_checks(env)
    assert (new.outcome, new.state, new.trigger) == ("correct", "closed", "recheck")
    assert (old.superseded_by, old.state) == (new.id, "closed")
    assert new.auto_fix_blocked is True


async def test_an_ignored_problem_stays_ignored_while_nothing_changes(env: Env):
    await connect(env)
    add_dune(env, "wrong")
    await queue_check(env)
    await run(env, minutes=1)
    first = await current(env)
    assert first is not None
    async with env.state.session_factory() as db:
        row = await db.get(MatchCheck, first.id)
        assert row is not None
        row.state = "ignored"
        await db.commit()
    await queue_check(env, trigger="recheck")
    await run(env)
    check = await current(env)
    assert check is not None and check.id != first.id
    assert (check.outcome, check.state) == ("wrong_match", "ignored")


async def test_a_request_mismatch_is_recorded_apart_from_the_outcome(env: Env):
    await connect(env)
    add_dune(env, "right")
    env.fakes.seerr = FakeSeerr()
    env.fakes.seerr.add(7, tmdb_id=841, requested_by="Alice", radarr_id=12)  # the request was for Dune (1984)
    assert env.fakes.tmdb is not None
    env.fakes.tmdb.set(841, title="Dune (1984)")
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None
    assert (check.outcome, check.request_mismatch, check.state) == ("correct", True, "open")
    assert check.request == {"tmdb_id": 841, "title": "Dune (1984)", "requested_by": "Alice"}


async def test_a_matching_request_is_no_mismatch(env: Env):
    await connect(env)
    add_dune(env, "right")
    env.fakes.seerr = FakeSeerr()
    env.fakes.seerr.add(7, tmdb_id=438631, requested_by="Léo")
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.request_mismatch is False
    assert check.request is not None and check.request["requested_by"] == "Léo"


async def test_a_movie_removed_from_radarr_closes_its_check(env: Env):
    await connect(env)
    add_dune(env, "wrong")
    await queue_check(env)
    await run(env, minutes=1)
    assert env.fakes.radarr is not None
    del env.fakes.radarr.library[12]
    await queue_check(env, trigger="recheck")
    await run(env)
    (check,) = await all_checks(env)
    assert check.state == "closed" and check.facts["closed_reason"] == "gone"


async def test_imports_are_not_checked_while_the_match_check_is_off(env: Env):
    await connect(env)
    add_dune(env, "wrong")
    await queue_check(env)
    await env.settings(match_check={"enabled": False})
    await run(env, minutes=1)
    assert await all_checks(env) == []


async def test_the_folder_outside_every_watched_library(env: Env):
    await connect(env)
    await env.settings(path_mappings=[])  # Radarr's /movies is not where Plex looks
    add_dune(env, "right")
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and (check.outcome, check.state) == ("folder_not_found", "open")


async def test_an_unmatched_new_arrival_is_looked_at_again_before_it_is_reported(env: Env):
    """Plex adds an item, then matches it: unmatched on the first looks is not reported yet."""
    plex, _ = await connect(env)
    add_dune(env, "unmatched")
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.outcome == "waiting"
    await run(env, minutes=2)
    check = await current(env)
    assert check is not None and check.outcome == "waiting"
    await run(env, minutes=5)  # third look, still unmatched: reported
    (check,) = await all_checks(env)
    assert (check.outcome, check.state) == ("unmatched", "open")
    assert plex.writes == []
