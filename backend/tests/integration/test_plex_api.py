"""The Plex tab's API (US1, FR-014, FR-015): current checks, problems first, paginated; a check's
whole chain; re-check and ignore; the dashboard summary. Nothing here writes to Plex."""

from datetime import timedelta
from typing import Any

from httpx import AsyncClient

from tests.conftest import Env
from tests.fakes.plex import MACHINE
from tests.helpers import work_items
from tests.plex_helpers import add_dune, add_office, connect, current, queue_check, run
from triage.core import clock
from triage.models import MatchCheck


async def seed(env: Env, outcome: str, manager_id: int, *, kind: str = "movie", **fields: Any) -> int:
    """A current check, written directly: the listing does not depend on how it was produced."""
    async with env.state.session_factory() as db:
        check = MatchCheck(
            kind=kind,
            manager_id=manager_id,
            manager_title=fields.pop("title", f"Movie {manager_id}"),
            manager_year=2000,
            manager_ids={"tmdb": manager_id, "imdb": None, "tvdb": None},
            manager_folder=f"/movies/Movie {manager_id}",
            request=None,
            plex_items=fields.pop("plex_items", []),
            outcome=outcome,
            request_mismatch=fields.pop("request_mismatch", False),
            facts={},
            trigger="import",
            state=fields.pop("state", "closed" if outcome == "correct" else "open"),
            auto_fix_blocked=False,
            checked_at=clock.now() - timedelta(minutes=manager_id),
            **fields,
        )
        db.add(check)
        await db.commit()
        return check.id


async def test_the_list_shows_problems_first_and_counts_the_rest(owner: AsyncClient, env: Env):
    await connect(env)
    for manager_id, outcome in enumerate(
        [
            "correct",
            "waiting",
            "cannot_verify",
            "wrong_match",
            "not_in_plex",
            "split",
            "unmatched",
            "correct",
        ],
        1,
    ):
        await seed(env, outcome, manager_id)
    await seed(env, "correct", 9, request_mismatch=True, state="open")
    await seed(env, "merged", 10, kind="series")
    page = (await owner.get("/api/v1/plex/checks")).json()
    assert [i["outcome"] for i in page["items"]] == [
        "wrong_match",
        "unmatched",
        "merged",
        "split",
        "correct",  # correct in Plex, but Radarr is not what was requested
        "cannot_verify",
    ]  # what Plex has not picked up yet is counted, never listed
    assert page["items"][4]["request_mismatch"] is True
    assert page["total"] == 6
    assert page["counts_by_outcome"]["not_in_plex"] == 1
    assert page["counts_by_outcome"]["correct"] == 3
    assert page["counts_by_outcome"]["wrong_match"] == 1
    assert page["counts_by_outcome"]["request_mismatch"] == 1


async def test_filters_by_outcome_and_kind(owner: AsyncClient, env: Env):
    await connect(env)
    await seed(env, "wrong_match", 1)
    await seed(env, "unmatched", 2)
    await seed(env, "wrong_match", 3, kind="series")
    await seed(env, "waiting", 4)
    only = (await owner.get("/api/v1/plex/checks", params={"outcome": ["wrong_match", "unmatched"]})).json()
    assert sorted(i["manager_id"] for i in only["items"]) == [1, 2, 3]
    series = (await owner.get("/api/v1/plex/checks", params={"kind": "series"})).json()
    assert [i["manager_id"] for i in series["items"]] == [3]
    assert series["counts_by_outcome"] == {"wrong_match": 1}
    bad = await owner.get("/api/v1/plex/checks", params={"outcome": "nonsense"})
    assert bad.status_code == 422


async def test_pagination_like_the_review_queue(owner: AsyncClient, env: Env):
    await connect(env)
    for manager_id in range(1, 31):
        await seed(env, "wrong_match", manager_id)
    first = (await owner.get("/api/v1/plex/checks", params={"size": 12})).json()
    assert (len(first["items"]), first["total"], first["page"], first["size"]) == (12, 30, 1, 12)
    last = (await owner.get("/api/v1/plex/checks", params={"size": 12, "page": 9})).json()
    assert (last["page"], len(last["items"])) == (3, 6)  # past the end: the last page
    seen = {
        i["id"]
        for p in (1, 2, 3)
        for i in (await owner.get(f"/api/v1/plex/checks?size=12&page={p}")).json()["items"]
    }
    assert len(seen) == 30
    for size in (11, 97):
        assert (await owner.get("/api/v1/plex/checks", params={"size": size})).status_code == 422


async def test_superseded_checks_are_not_listed(owner: AsyncClient, env: Env):
    await connect(env)
    newer = await seed(env, "correct", 1)
    await seed(env, "wrong_match", 1, superseded_by=newer, state="closed")
    page = (await owner.get("/api/v1/plex/checks")).json()
    assert page["items"] == [] and page["counts_by_outcome"] == {"correct": 1}
    closed = (await owner.get("/api/v1/plex/checks", params={"state": "closed"})).json()
    assert closed["items"] == []  # a correct check is counted, never listed


async def test_a_check_shows_its_whole_chain(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    add_dune(env, "wrong")
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None

    detail = (await owner.get(f"/api/v1/plex/checks/{check.id}")).json()
    assert detail["outcome"] == "wrong_match" and detail["state"] == "open"
    assert detail["expected"] == {
        "title": "Dune",
        "year": 2021,
        "ids": {"tmdb": 438631, "imdb": "tt1160419", "tvdb": None},
    }
    assert detail["plex"]["title"] == "Dune" and detail["plex"]["year"] == 1984
    assert detail["manager_folder"] == "/movies/Dune (2021)"
    assert detail["plex_folder"] == "/data/movies/Dune (2021)"
    assert detail["mapping"] == {"plex_prefix": "/data/movies", "manager_prefix": "/movies"}
    assert detail["plex_items"][0]["ids"]["tmdb"] == 841
    assert {c["kind"] for c in detail["facts"]["compared"]} == {"tmdb", "imdb"}
    assert detail["plex_web_url"] == (
        f"http://plex.test/web/index.html#!/server/{MACHINE}/details?key=%2Flibrary%2Fmetadata%2F101"
    )
    assert detail["corrections"] == []
    assert detail["actions"] == ["recheck", "ignore", "open_in_plex", "fix", "define", "replace"]
    listed = (await owner.get("/api/v1/plex/checks")).json()["items"][0]
    assert listed["plex_web_url"] == detail["plex_web_url"]
    assert plex.writes == []


async def test_allowed_actions_follow_the_correction_mode_and_the_outcome(owner: AsyncClient, env: Env):
    await connect(env, mode="report")
    one = [{"rating_key": "101", "title": "X", "year": 1, "guid": "plex://x"}]
    wrong = await seed(env, "wrong_match", 1, plex_items=one)
    merged = await seed(env, "merged", 2, plex_items=one)
    actions = (await owner.get(f"/api/v1/plex/checks/{wrong}")).json()["actions"]
    assert "fix" not in actions and "recheck" in actions
    await env.settings(match_check={"correction_mode": "fix_on_click"})
    assert "fix" in (await owner.get(f"/api/v1/plex/checks/{wrong}")).json()["actions"]
    assert "fix" not in (await owner.get(f"/api/v1/plex/checks/{merged}")).json()["actions"]
    assert (await owner.get("/api/v1/plex/checks/999")).status_code == 404


async def test_plex_down_the_list_still_shows_without_links(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    await seed(
        env, "wrong_match", 1, plex_items=[{"rating_key": "101", "title": "X", "year": 1, "guid": "plex://x"}]
    )
    plex.down = True
    item = (await owner.get("/api/v1/plex/checks")).json()["items"][0]
    assert item["plex_web_url"] is None and item["plex"]["rating_key"] == "101"


async def test_recheck_enqueues_a_check_now(owner: AsyncClient, env: Env):
    await connect(env)
    add_dune(env, "wrong")
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None
    response = await owner.post(f"/api/v1/plex/checks/{check.id}/recheck")
    assert response.status_code == 202 and response.json() == {"queued": True}
    pending = [i for i in await work_items(env, "match_check") if i.state == "pending"]
    assert [(i.ref["trigger"], i.next_attempt_at) for i in pending] == [("recheck", env.clock.current)]
    again = await owner.post(f"/api/v1/plex/checks/{check.id}/recheck")
    assert again.json() == {"queued": False}  # already queued: brought forward, not doubled
    assert len([i for i in await work_items(env, "match_check") if i.state == "pending"]) == 1
    await run(env)
    assert (await current(env)) is not None


async def test_ignore_takes_a_problem_off_the_list(owner: AsyncClient, env: Env):
    await connect(env)
    check_id = await seed(env, "wrong_match", 1)
    response = await owner.post(f"/api/v1/plex/checks/{check_id}/ignore")
    assert response.status_code == 200 and response.json()["state"] == "ignored"
    assert (await owner.get("/api/v1/plex/checks")).json()["items"] == []
    ignored = (await owner.get("/api/v1/plex/checks", params={"state": "ignored"})).json()
    assert [i["id"] for i in ignored["items"]] == [check_id]
    assert (await owner.post(f"/api/v1/plex/checks/{check_id}/ignore")).status_code == 409


async def test_the_dashboard_summary(owner: AsyncClient, env: Env):
    summary = (await owner.get("/api/v1/plex/summary")).json()
    assert summary == {
        "enabled": False,
        "plex_configured": False,
        "correction_mode": "fix_on_click",
        "open_problems": 0,
        "waiting": 0,
        "auto_fixed": 0,
        "last_check_at": None,
    }
    await connect(env)
    await seed(env, "wrong_match", 1)
    await seed(env, "unmatched", 2, kind="series")
    await seed(env, "correct", 3, request_mismatch=True, state="open")
    await seed(env, "waiting", 4)
    await seed(env, "not_in_plex", 5)
    await seed(env, "correct", 6)
    await seed(env, "wrong_match", 7, state="ignored")
    summary = (await owner.get("/api/v1/plex/summary")).json()
    assert (summary["enabled"], summary["plex_configured"]) == (True, True)
    assert (summary["open_problems"], summary["waiting"]) == (3, 2)
    assert summary["last_check_at"] is not None


async def test_a_series_line_per_series(owner: AsyncClient, env: Env):
    await connect(env)
    add_office(env, "wrong")
    for _ in range(3):
        await queue_check(env, "series", 1)
    await run(env, minutes=1)
    items = (await owner.get("/api/v1/plex/checks", params={"kind": "series"})).json()["items"]
    assert [(i["title"], i["outcome"]) for i in items] == [("The Office (US)", "wrong_match")]


async def test_the_plex_api_needs_the_owner_and_the_csrf_header(owner: AsyncClient, env: Env):
    await connect(env)
    check_id = await seed(env, "wrong_match", 1)
    for path in (f"/api/v1/plex/checks/{check_id}/recheck", f"/api/v1/plex/checks/{check_id}/ignore"):
        assert (await owner.post(path, headers={"X-Triage-CSRF": ""})).status_code == 403
    owner.cookies.clear()
    for method, path in (
        ("GET", "/api/v1/plex/checks"),
        ("GET", f"/api/v1/plex/checks/{check_id}"),
        ("GET", "/api/v1/plex/summary"),
        ("GET", "/api/v1/plex/stats"),
        ("POST", f"/api/v1/plex/checks/{check_id}/recheck"),
        ("POST", f"/api/v1/plex/checks/{check_id}/ignore"),
    ):
        assert (await owner.request(method, path)).status_code == 401, path
