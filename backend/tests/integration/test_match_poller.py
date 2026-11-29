"""The import fallback (FR-010, research R7): without webhooks, each poll reads the imports Radarr
and Sonarr made since the previous one and enqueues their checks — once."""

from datetime import timedelta

from tests.conftest import Env
from tests.helpers import work_items
from tests.plex_helpers import add_dune, add_office, connect


async def refs(env: Env) -> list[tuple[str, int, str]]:
    return sorted(
        (i.ref["kind"], i.ref["manager_id"], i.ref["trigger"]) for i in await work_items(env, "match_check")
    )


async def test_radarr_and_sonarr_imports_are_checked_once(env: Env):
    await connect(env)
    add_dune(env, "right")
    add_office(env, "wrong")
    assert env.fakes.radarr is not None and env.fakes.sonarr is not None
    now = env.clock.current
    env.fakes.radarr.history = [(12, now - timedelta(minutes=3))]
    env.fakes.sonarr.history = [
        (1, now - timedelta(minutes=2)),
        (1, now - timedelta(minutes=1)),
    ]  # two episodes

    await env.state.worker.poll(await _settings(env))
    assert await refs(env) == [("movie", 12, "import"), ("series", 1, "import")]

    env.clock.advance(minutes=5)
    await env.state.worker.poll(await _settings(env))  # the same imports, read again: nothing new
    assert len(await refs(env)) == 2

    env.clock.advance(minutes=5)
    env.fakes.sonarr.history.append((2, env.clock.current - timedelta(seconds=30)))  # since the last poll
    env.fakes.sonarr.add(2, "Shameless (US)", 2011, "/tv", tvdb=161511)
    await env.state.worker.poll(await _settings(env))
    assert ("series", 2, "import") in await refs(env)


async def test_only_imports_since_the_last_poll_are_read(env: Env):
    await connect(env)
    assert env.fakes.radarr is not None
    await env.state.worker.poll(await _settings(env))
    first = [arg for call, arg in env.fakes.radarr.calls if call == "history_since"]
    assert first == [env.clock.current - timedelta(minutes=120)]  # the first time: back to the window's start
    env.clock.advance(minutes=5)
    polled_at = env.clock.current - timedelta(minutes=5)
    await env.state.worker.poll(await _settings(env))
    second = [arg for call, arg in env.fakes.radarr.calls if call == "history_since"][-1]
    assert second == polled_at


async def test_nothing_while_the_match_check_is_off(env: Env):
    await connect(env)
    await env.settings(match_check={"enabled": False})
    add_dune(env, "wrong")
    assert env.fakes.radarr is not None
    env.fakes.radarr.history = [(12, env.clock.current - timedelta(minutes=1))]
    await env.state.worker.poll(await _settings(env))
    assert await refs(env) == []
    assert not [call for call, _ in env.fakes.radarr.calls if call == "history_since"]


async def test_one_manager_down_does_not_stop_the_other(env: Env):
    await connect(env)
    add_office(env, "wrong")
    assert env.fakes.sonarr is not None and env.fakes.radarr is not None
    env.fakes.sonarr.history = [(1, env.clock.current - timedelta(minutes=1))]
    env.fakes.radarr.calls.clear()

    async def down(_since: object) -> list[object]:
        raise __import__("triage.adapters.types", fromlist=["ServiceError"]).ServiceError(
            "Radarr", "timed out"
        )

    env.fakes.radarr.history_since = down  # type: ignore[method-assign,assignment]
    await env.state.worker.poll(await _settings(env))
    assert await refs(env) == [("series", 1, "import")]


async def _settings(env: Env):
    from triage.core.settings import load_settings

    async with env.state.session_factory() as db:
        return await load_settings(db)
