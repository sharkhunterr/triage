"""Still images from the file of a disputed Plex match (#44): what the file really shows.

Taken on demand when the check's page opens, evenly spread over the file (never its very start or
end: logos and credits), and kept on disk by Plex part, so the next visit costs one metadata read.
Frames untouched for a week are removed. Only reads: Plex serves the file, ffmpeg decodes a frame.
"""

import asyncio
import json
import logging
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from triage.adapters.types import Plex, PlexPart

log = logging.getLogger(__name__)

FRAMES_DIR = "frames"
WIDTH = 480
PARALLEL = 3  # frames read at once from Plex
KEEP_S = 7 * 24 * 3600
INDEX = "index.json"

_locks: dict[str, asyncio.Lock] = {}


@dataclass(frozen=True)
class Frame:
    index: int
    at_s: int


def positions(duration_ms: int | None, count: int) -> list[int]:
    """Where to take ``count`` frames: evenly spread, the first and last a step away from the ends."""
    if not duration_ms or count <= 0:
        return []
    seconds = duration_ms // 1000
    return [seconds * (i + 1) // (count + 1) for i in range(count)]


def folder_of(data_dir: Path, part_id: str, count: int) -> Path:
    return data_dir / FRAMES_DIR / f"{int(part_id)}-{int(count)}"


def frame_path(data_dir: Path, part_id: int, count: int, index: int) -> Path | None:
    path = folder_of(data_dir, str(part_id), count) / f"{int(index)}.jpg"
    return path if path.is_file() else None


def _cached(folder: Path) -> list[Frame] | None:
    try:
        stored = json.loads((folder / INDEX).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(stored, list):
        return None
    folder.touch()  # still in use: kept another week
    return [Frame(int(f["index"]), int(f["at_s"])) for f in stored if isinstance(f, dict)]


def purge(data_dir: Path, now: float | None = None) -> int:
    """Remove the frames nobody looked at for a week."""
    root = data_dir / FRAMES_DIR
    if not root.is_dir():
        return 0
    limit = (now or time.time()) - KEEP_S
    removed = 0
    for folder in root.iterdir():
        try:
            if folder.is_dir() and folder.stat().st_mtime < limit:
                shutil.rmtree(folder, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed


async def frames_for(plex: Plex, data_dir: Path, part: PlexPart, count: int) -> list[Frame]:
    """The frames of ``part``, taken now if not on disk yet. Frames Plex could not give are left out."""
    folder = folder_of(data_dir, part.id, count)
    cached = _cached(folder)
    if cached is not None:
        return cached
    lock = _locks.setdefault(folder.name, asyncio.Lock())
    async with lock:
        cached = _cached(folder)  # taken meanwhile by another visit
        if cached is not None:
            return cached
        purge(data_dir)
        gate = asyncio.Semaphore(PARALLEL)

        async def take(index: int, at_s: int) -> tuple[int, int, bytes | None]:
            async with gate:
                return index, at_s, await plex.frame(part, at_s, WIDTH)

        taken = await asyncio.gather(
            *(take(i, at) for i, at in enumerate(positions(part.duration_ms, count)))
        )
        frames: list[Frame] = []
        if not any(image for _, _, image in taken):
            return frames  # nothing this time (Plex busy?): tried again on the next visit
        folder.mkdir(parents=True, exist_ok=True)
        for index, at_s, image in taken:
            if image:
                (folder / f"{index}.jpg").write_bytes(image)
                frames.append(Frame(index, at_s))
        (folder / INDEX).write_text(json.dumps([{"index": f.index, "at_s": f.at_s} for f in frames]))
        log.info("plex frames taken", extra={"part_id": part.id, "count": len(frames)})
        _locks.pop(folder.name, None)
        return frames
