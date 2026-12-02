"""Still images of a disputed file on the check's page (#44): taken once, kept, served by Triage."""

import os
import time
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from tests.conftest import Env
from tests.plex_helpers import add_dune, connect, current, queue_check, run
from triage.adapters.types import PlexPart
from triage.worker import match_frames

PART = PlexPart("2002", "/library/parts/2002/1732000000/file.mkv", 110 * 60 * 1000)


async def wrong_dune(env: Env, frames: int | None = None) -> int:
    plex, _ = await connect(env)
    if frames is not None:
        await env.settings(match_check={"frames": frames})
    add_dune(env, "wrong")
    plex.parts["101"] = PART
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None and check.outcome == "wrong_match"
    return check.id


async def test_frames_are_taken_once_spread_over_the_file_and_served(owner: AsyncClient, env: Env):
    check_id = await wrong_dune(env)
    plex = env.fakes.plex
    assert plex is not None
    body = (await owner.get(f"/api/v1/plex/checks/{check_id}/frames")).json()
    frames = body["frames"]
    assert len(frames) == 10  # the default
    assert [f["at_s"] for f in frames] == [600 * (i + 1) for i in range(10)]  # 110 min over 11 steps
    assert frames[0]["url"] == "/api/v1/plex/frames/2002/10/0"
    assert plex.calls[-1][0] == "frame"
    image = await owner.get(frames[3]["url"])
    assert image.status_code == 200 and image.headers["content-type"] == "image/jpeg"
    assert image.content == b"\xff\xd82002@2400"
    # the next visit reads the disk: one metadata read, no new frame
    taken = sum(1 for call, _ in plex.calls if call == "frame")
    again = (await owner.get(f"/api/v1/plex/checks/{check_id}/frames")).json()
    assert again == body
    assert sum(1 for call, _ in plex.calls if call == "frame") == taken == 10


async def test_the_number_of_frames_is_a_setting_and_zero_turns_them_off(owner: AsyncClient, env: Env):
    check_id = await wrong_dune(env, frames=4)
    frames = (await owner.get(f"/api/v1/plex/checks/{check_id}/frames")).json()["frames"]
    assert [f["at_s"] for f in frames] == [1320, 2640, 3960, 5280]
    await env.settings(match_check={"frames": 0})
    assert (await owner.get(f"/api/v1/plex/checks/{check_id}/frames")).json() == {"frames": []}
    assert (await owner.patch("/api/v1/settings", json={"match_check": {"frames": 31}})).status_code == 422


async def test_without_ffmpeg_the_page_says_so(owner: AsyncClient, env: Env):
    check_id = await wrong_dune(env)
    assert env.fakes.plex is not None
    env.fakes.plex.no_ffmpeg = True
    response = await owner.get(f"/api/v1/plex/checks/{check_id}/frames")
    assert response.status_code == 503 and "ffmpeg" in response.text


async def test_frames_need_a_session_and_only_name_frames_on_disk(owner: AsyncClient, env: Env):
    check_id = await wrong_dune(env)
    await owner.get(f"/api/v1/plex/checks/{check_id}/frames")
    async with AsyncClient(transport=ASGITransport(app=env.app), base_url="http://triage.test") as anonymous:
        assert (await anonymous.get(f"/api/v1/plex/checks/{check_id}/frames")).status_code == 401
        assert (await anonymous.get("/api/v1/plex/frames/2002/10/0")).status_code == 401
    assert (await owner.get("/api/v1/plex/frames/2002/10/12")).status_code == 404
    assert (await owner.get("/api/v1/plex/frames/2002/10/..%2F..%2Ftriage.db")).status_code in (404, 422)
    assert (await owner.get("/api/v1/plex/frames/2002/99/0")).status_code == 422


async def test_a_correct_match_has_no_frames(owner: AsyncClient, env: Env):
    plex, _ = await connect(env)
    add_dune(env, "right")
    plex.parts["101"] = PART
    await queue_check(env)
    await run(env, minutes=1)
    check = await current(env)
    assert check is not None
    assert (await owner.get(f"/api/v1/plex/checks/{check.id}/frames")).json() == {"frames": []}
    assert all(call != "frame" for call, _ in plex.calls)


def test_frames_nobody_looked_at_for_a_week_are_removed(tmp_path: Path):
    old = match_frames.folder_of(tmp_path, "1", 10)
    fresh = match_frames.folder_of(tmp_path, "2", 10)
    for folder in (old, fresh):
        folder.mkdir(parents=True)
        (folder / "0.jpg").write_bytes(b"x")
    week = time.time() - 8 * 24 * 3600
    os.utime(old, (week, week))
    assert match_frames.purge(tmp_path) == 1
    assert not old.exists() and fresh.exists()


def test_frame_positions_avoid_the_very_start_and_end():
    assert match_frames.positions(100_000, 4) == [20, 40, 60, 80]
    assert match_frames.positions(None, 10) == [] and match_frames.positions(100_000, 0) == []
