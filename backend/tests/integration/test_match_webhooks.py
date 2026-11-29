"""Radarr and Sonarr webhooks of the Plex match check (US1, research R7): secret-protected, they
only enqueue one check per movie or series and import burst."""

import json
from pathlib import Path
from typing import Any

from httpx import AsyncClient

from tests.conftest import Env
from tests.helpers import work_items

PAYLOADS = Path(__file__).parents[1] / "contract" / "payloads" / "webhooks"


def body(name: str) -> dict[str, Any]:
    return json.loads((PAYLOADS / f"{name}.json").read_text())


async def enable(owner: AsyncClient, env: Env) -> str:
    await env.settings(match_check={"enabled": True})
    secret = (await owner.post("/api/v1/settings/match-webhook-secret")).json()["secret"]
    owner.cookies.clear()  # the webhooks are called by Radarr and Sonarr, not by the owner
    return secret


async def checks(env: Env) -> list[dict[str, Any]]:
    return [i.ref for i in await work_items(env, "match_check")]


async def test_the_secret_is_required(owner: AsyncClient, env: Env):
    secret = await enable(owner, env)
    for app in ("radarr", "sonarr"):
        url = f"/api/v1/webhooks/{app}"
        assert (await owner.post(url, json=body(f"{app}_download"))).status_code == 401
        wrong = await owner.post(url, params={"secret": secret + "x"}, json=body(f"{app}_download"))
        assert wrong.status_code == 401
        assert wrong.json()["error"]["code"] == "bad_webhook_secret"
    assert await checks(env) == []


async def test_without_a_configured_secret_nothing_is_accepted(client: AsyncClient, env: Env):
    await env.settings(match_check={"enabled": True})
    for secret in ("", "anything"):
        response = await client.post(
            "/api/v1/webhooks/radarr", params={"secret": secret}, json=body("radarr_download")
        )
        assert response.status_code == 401
    assert await checks(env) == []


async def test_a_radarr_import_enqueues_one_check(owner: AsyncClient, env: Env):
    secret = await enable(owner, env)
    response = await owner.post(
        "/api/v1/webhooks/radarr", params={"secret": secret}, json=body("radarr_download")
    )
    assert response.status_code == 202 and response.json() == {"result": "queued"}
    (ref,) = await checks(env)
    assert (ref["kind"], ref["manager_id"], ref["trigger"]) == ("movie", 14, "import")
    assert ref["attempt_until"]  # the waiting window starts at the import
    # the upgrade a moment later is the same burst: no second check
    upgrade = await owner.post(
        "/api/v1/webhooks/radarr", params={"secret": secret}, json=body("radarr_upgrade")
    )
    assert upgrade.json() == {"result": "duplicate"}
    assert len(await checks(env)) == 1


async def test_a_sonarr_burst_is_one_check_per_series(owner: AsyncClient, env: Env):
    secret = await enable(owner, env)
    for _ in range(3):  # a season pack: one Download per file
        response = await owner.post(
            "/api/v1/webhooks/sonarr", params={"secret": secret}, json=body("sonarr_download")
        )
        assert response.status_code == 202
    other = body("sonarr_download")
    other["series"] = {**other["series"], "id": 2, "title": "Shameless (US)"}
    await owner.post("/api/v1/webhooks/sonarr", params={"secret": secret}, json=other)
    refs = await checks(env)
    assert sorted((r["kind"], r["manager_id"]) for r in refs) == [("series", 1), ("series", 2)]


async def test_a_new_import_after_the_burst_is_checked_again(owner: AsyncClient, env: Env):
    secret = await enable(owner, env)
    await owner.post("/api/v1/webhooks/radarr", params={"secret": secret}, json=body("radarr_download"))
    async with env.state.session_factory() as db:
        for item in await work_items(env, "match_check"):
            row = await db.get(type(item), item.id)
            assert row is not None
            row.state = "done"  # the first check ran
        await db.commit()
    env.clock.advance(minutes=11)
    again = await owner.post(
        "/api/v1/webhooks/radarr", params={"secret": secret}, json=body("radarr_upgrade")
    )
    assert again.json() == {"result": "queued"}
    assert len(await checks(env)) == 2


async def test_test_and_unknown_events_are_ignored(owner: AsyncClient, env: Env):
    secret = await enable(owner, env)
    for app in ("radarr", "sonarr"):
        url = f"/api/v1/webhooks/{app}"
        test = await owner.post(url, params={"secret": secret}, json=body(f"{app}_test"))
        assert test.status_code == 202 and test.json() == {"result": "test"}
        grab = {**body(f"{app}_download"), "eventType": "Grab"}
        assert (await owner.post(url, params={"secret": secret}, json=grab)).json() == {"result": "ignored"}
        broken = await owner.post(url, params={"secret": secret}, json={"eventType": "Download"})
        assert broken.status_code == 202 and broken.json() == {"result": "ignored"}
    assert await checks(env) == []


async def test_nothing_is_enqueued_while_the_match_check_is_off(owner: AsyncClient, env: Env):
    secret = await enable(owner, env)
    await env.settings(match_check={"enabled": False})
    response = await owner.post(
        "/api/v1/webhooks/radarr", params={"secret": secret}, json=body("radarr_download")
    )
    assert response.status_code == 202 and response.json() == {"result": "disabled"}
    assert await checks(env) == []
