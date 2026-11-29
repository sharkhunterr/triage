"""Shared seeds for the Plex match check tests: Plex and Sonarr connected, paths mapped, a movie
and a series in each app."""

from sqlalchemy import select

from tests.conftest import Env
from tests.fakes.plex import FakePlex
from tests.fakes.sonarr import FakeSonarr
from triage.core.settings import load_settings
from triage.models import MatchCheck, WorkItem
from triage.worker.match import enqueue_check

MAPPINGS = [
    {"plex_prefix": "/data/movies", "manager_prefix": "/movies"},
    {"plex_prefix": "/data/tv", "manager_prefix": "/tv"},
]


async def connect(env: Env, *, mode: str = "fix_on_click", window: int = 120) -> tuple[FakePlex, FakeSonarr]:
    env.fakes.plex = FakePlex()
    env.fakes.sonarr = FakeSonarr()
    await env.settings(
        match_check={"enabled": True, "correction_mode": mode, "wait_window_min": window},
        path_mappings=MAPPINGS,
    )
    return env.fakes.plex, env.fakes.sonarr


def add_dune(env: Env, plex: str | None = "right", movie_id: int = 12) -> None:
    """Radarr's Dune (2021); in Plex matched right, to the 1984 film (``wrong``), or not yet."""
    assert env.fakes.radarr is not None and env.fakes.plex is not None
    env.fakes.radarr.add(movie_id, "Dune", folder="/movies", year=2021, tmdb_id=438631, imdb_id="tt1160419")
    if plex == "right":
        env.fakes.plex.add_movie(
            "101", "Dune", 2021, "/data/movies/Dune (2021)", tmdb=438631, imdb="tt1160419"
        )
    elif plex == "wrong":
        env.fakes.plex.add_movie("101", "Dune", 1984, "/data/movies/Dune (2021)", tmdb=841, imdb="tt0087182")
    elif plex == "unmatched":
        env.fakes.plex.add_movie("101", "Dune.2021", None, "/data/movies/Dune (2021)", guid="local://101")


def add_office(env: Env, plex: str | None = "wrong") -> None:
    """Sonarr's The Office (US); in Plex matched to the UK original (``wrong``) or right."""
    assert env.fakes.sonarr is not None and env.fakes.plex is not None
    env.fakes.sonarr.add(1, "The Office (US)", 2005, "/tv", tvdb=73244, tmdb=2316, imdb="tt0386676")
    if plex == "wrong":
        env.fakes.plex.add_show(
            "201", "The Office", 2001, "/data/tv/The Office (US)", tvdb=78107, imdb="tt0290978"
        )
    elif plex == "right":
        env.fakes.plex.add_show("201", "The Office (US)", 2005, "/data/tv/The Office (US)", tvdb=73244)


async def queue_check(env: Env, kind: str = "movie", manager_id: int = 12, trigger: str = "import") -> None:
    async with env.state.session_factory() as db:
        await enqueue_check(db, await load_settings(db), kind, manager_id, trigger)
        await db.commit()


async def run(env: Env, **delta: float) -> int:
    """Moves time forward, then works through what is due."""
    if delta:
        env.clock.advance(**delta)
    return await env.state.worker.drain()


async def all_checks(env: Env) -> list[MatchCheck]:
    async with env.state.session_factory() as db:
        return list(await db.scalars(select(MatchCheck).order_by(MatchCheck.id)))


async def current(env: Env, kind: str = "movie", manager_id: int = 12) -> MatchCheck | None:
    async with env.state.session_factory() as db:
        return await db.scalar(
            select(MatchCheck)
            .where(
                MatchCheck.kind == kind,
                MatchCheck.manager_id == manager_id,
                MatchCheck.superseded_by.is_(None),
            )
            .order_by(MatchCheck.id.desc())
        )


async def pending_checks(env: Env) -> list[WorkItem]:
    async with env.state.session_factory() as db:
        return list(
            await db.scalars(
                select(WorkItem)
                .where(WorkItem.kind == "match_check", WorkItem.state == "pending")
                .order_by(WorkItem.id)
            )
        )
