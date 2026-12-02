"""Plex showing another title's poster (#48): detected by image fingerprint, reported, or (in the
"fix" poster mode) the right poster selected among Plex's own, kept for the undo, never twice."""

from dataclasses import replace

import pytest
from httpx import AsyncClient

from tests.conftest import Env
from tests.fakes.plex import FakePlex
from tests.integration.test_match_fix import audit_actions, corrections
from tests.integration.test_plex_evidence import add_proposition
from tests.plex_helpers import connect, current, queue_check, run
from triage.adapters.types import PlexPoster
from triage.core import imagehash
from triage.worker import match, match_fix

SHORT = "https://image.tmdb.org/t/p/w342/short.jpg"  # Une proposition, Radarr's title
PROPOSAL = "https://image.tmdb.org/t/p/w342/proposal.jpg"  # La Proposition, Plex's (right) title
HASHES = {b"short": 0, b"short-local": 0b11, b"proposal": (1 << 64) - 1, b"agent-proposal": (1 << 64) - 1}


@pytest.fixture(autouse=True)
def _fingerprints(monkeypatch: pytest.MonkeyPatch) -> None:
    async def dhash(data: bytes) -> int | None:
        return HASHES.get(data)

    monkeypatch.setattr(imagehash, "dhash", dhash)
    monkeypatch.setattr(match_fix, "POST_CHECK_WAITS", ())


async def proposition(env: Env, mode: str = "report") -> FakePlex:
    plex, _ = await connect(env)
    await env.settings(tmdb={"api_key": "k"}, match_check={"poster_mode": mode})
    assert env.fakes.tmdb is not None
    add_proposition(env, plex)
    env.fakes.tmdb.set(693327, poster_url=SHORT, runtime=12)
    env.fakes.tmdb.set(18240, poster_url=PROPOSAL, runtime=108)
    env.fakes.tmdb.images = {SHORT: b"short", PROPOSAL: b"proposal"}
    plex.posters["101"] = (b"short-local", "image/jpeg")  # Radarr's poster.jpg, shown by Plex
    plex.poster_lists["101"] = [
        PlexPoster("file:///movies/La Proposition (2009)/poster.jpg", "local", True),
        PlexPoster("agent-proposal", "tv.plex.agents.movie", False),
    ]
    return plex


async def test_another_title_s_poster_is_reported(owner: AsyncClient, env: Env):
    plex = await proposition(env)
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.facts["judge"]["verdict"] == "manager_wrong"
    art = check.facts["artwork"]
    assert (art["shows"], art["manager"], art["plex"]) == ("manager", 2, 62)
    assert plex.writes == []  # report mode: nothing selected
    detail = (await owner.get(f"/api/v1/plex/checks/{check.id}")).json()
    assert detail["facts"]["artwork"]["shows"] == "manager"


async def test_in_fix_mode_plex_s_own_poster_is_selected_undoable_and_never_twice(
    owner: AsyncClient, env: Env
):
    plex = await proposition(env, mode="fix")
    await queue_check(env)
    await run(env, minutes=1)
    assert ("select_poster", {"rating_key": "101", "poster": "agent-proposal"}) in plex.writes
    (correction,) = await corrections(env)
    assert (correction.action, correction.state, correction.actor) == ("poster", "applied", "triage")
    assert correction.poster_keys == {
        "previous": "file:///movies/La Proposition (2009)/poster.jpg",
        "new": "agent-proposal",
    }
    assert ("plex_poster", "ok") in await audit_actions(env)
    # undone by the owner: the local poster again, and Triage never changes it on its own again
    response = await owner.post(f"/api/v1/plex/corrections/{correction.id}/undo")
    assert response.status_code == 202
    await run(env)
    (undone,) = await corrections(env)
    assert undone.state == "undone"
    assert next(p for p in plex.poster_lists["101"] if p.selected).local
    plex.posters["101"] = (b"short-local", "image/jpeg")
    await queue_check(env, trigger="recheck")
    await run(env)
    assert len(await corrections(env)) == 1


async def test_no_fix_while_plex_s_match_may_be_the_wrong_one(owner: AsyncClient, env: Env):
    """Plex wrong (its title is not the file): the local poster is the right title's, left alone."""
    plex = await proposition(env, mode="fix")
    assert env.fakes.radarr is not None
    movie = env.fakes.radarr.library[12]
    env.fakes.radarr.library[12] = replace(movie, runtime=108)  # nothing speaks against Radarr
    env.fakes.tmdb.set(693327, poster_url=SHORT, runtime=108)  # type: ignore[union-attr]
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.facts["judge"]["verdict"] == "plex_wrong"
    assert all(call != "select_poster" for call, _ in plex.writes)


def test_closer_needs_a_clear_match():
    assert imagehash.closer(4, 30) == "a" and imagehash.closer(30, 3) == "b"
    assert imagehash.closer(12, 30) is None  # not the same picture
    assert imagehash.closer(6, 12) is None  # too close to both
    assert match.imagehash is imagehash
