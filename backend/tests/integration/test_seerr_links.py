"""Seerr's missing Plex links as a detection source and a fact; the request as evidence (#40)."""

from tests.conftest import Env
from tests.fakes.seerr import FakeSeerr
from tests.plex_helpers import add_dune, all_checks, connect, current, queue_check, run
from triage.adapters.types import SeerrMedia


def seerr(env: Env, *media: SeerrMedia) -> FakeSeerr:
    env.fakes.seerr = FakeSeerr()
    env.fakes.seerr.media = list(media)
    return env.fakes.seerr


DUNE_UNLINKED = SeerrMedia("movie", 438631, None, "available", plex_linked=False)


async def test_a_title_available_in_seerr_without_its_plex_link_gets_a_check(env: Env):
    await connect(env)
    add_dune(env, "wrong")
    seerr(env, DUNE_UNLINKED, SeerrMedia("movie", 999, None, "available", plex_linked=False))
    await env.state.worker.tick(poll=True)
    check = await current(env)
    assert check is not None and check.trigger == "seerr"
    assert check.outcome == "wrong_match"
    assert check.facts["seerr"] == {"status": "available", "plex_linked": False}
    # TMDB 999 is in no Radarr movie: nothing to check
    assert [c.manager_id for c in await all_checks(env)] == [12]


async def test_linked_titles_open_problems_and_recent_checks_are_not_queued_again(env: Env):
    await connect(env)
    add_dune(env, "wrong")
    fake = seerr(env, DUNE_UNLINKED)
    await env.state.worker.tick(poll=True)
    assert len(await all_checks(env)) == 1
    # an hour later: Dune is an open problem already, it is not checked again
    env.clock.advance(hours=1, minutes=1)
    await env.state.worker.tick(poll=True)
    assert len(await all_checks(env)) == 1
    assert fake.media_reads == 2
    # within the hour, Seerr is not read again
    await env.state.worker.tick(poll=True)
    assert fake.media_reads == 2


async def test_a_correct_check_is_looked_at_again_at_most_daily(env: Env):
    await connect(env)
    add_dune(env, "right")
    seerr(env, DUNE_UNLINKED)  # Seerr has not caught up yet: Plex is right
    await env.state.worker.tick(poll=True)
    first = await current(env)
    assert first is not None and first.outcome == "correct"
    env.clock.advance(hours=2)
    await env.state.worker.tick(poll=True)
    assert len(await all_checks(env)) == 1
    env.clock.advance(days=1)
    await env.state.worker.tick(poll=True)
    assert len(await all_checks(env)) == 2


async def test_nothing_when_seerr_s_media_server_is_not_plex(env: Env):
    await connect(env)
    add_dune(env, "wrong")
    fake = seerr(env, DUNE_UNLINKED)
    fake.media_server_plex = False
    await env.state.worker.tick(poll=True)
    assert await all_checks(env) == [] and fake.media_reads == 0


async def test_seerr_down_never_holds_a_check_back(env: Env):
    await connect(env)
    add_dune(env, "wrong")
    seerr(env, DUNE_UNLINKED).down = True
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.outcome == "wrong_match" and check.facts["seerr"] is None


async def test_the_requested_title_counts_against_plex(env: Env):
    await connect(env)
    add_dune(env, "wrong")
    fake = seerr(env, DUNE_UNLINKED)
    fake.add(7, tmdb_id=438631, requested_by="Léo")  # the household asked for Radarr's Dune
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None
    assert check.facts["judge"]["verdict"] == "plex_wrong"
    assert "request_names_manager" in check.facts["judge"]["reasons"]
