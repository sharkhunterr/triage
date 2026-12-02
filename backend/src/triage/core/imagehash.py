"""A perceptual fingerprint of an image (#48): the same poster, resized or recompressed, gives
nearly the same 64 bits; another poster gives about half of them different. ffmpeg (already in the
image for the frames) decodes and shrinks the image: no imaging library needed."""

import asyncio
import shutil

TIMEOUT_S = 15
SAME = 10  # at most this many bits apart: the same picture
APART = 8  # and at least this much closer to one title's poster than to the other's


async def dhash(data: bytes) -> int | None:
    """The difference hash of an image: 9 by 8 grey pixels, one bit per neighbour pair. None when
    ffmpeg is missing or cannot read the image."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None or not data:
        return None
    process = await asyncio.create_subprocess_exec(
        ffmpeg,
        "-nostdin",
        "-loglevel",
        "error",
        "-i",
        "pipe:0",
        "-vf",
        "scale=9:8:flags=area,format=gray",
        "-f",
        "rawvideo",
        "pipe:1",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        out, _ = await asyncio.wait_for(process.communicate(data), TIMEOUT_S)
    except TimeoutError:
        process.kill()
        await process.wait()
        return None
    if process.returncode != 0 or len(out) < 72:
        return None
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = bits << 1 | (out[y * 9 + x] > out[y * 9 + x + 1])
    return bits


def distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def closer(to_a: int | None, to_b: int | None) -> str | None:
    """ "a" or "b" when the picture is clearly the same as one and not the other, else None."""
    if to_a is not None and to_a <= SAME and (to_b is None or to_b - to_a >= APART):
        return "a"
    if to_b is not None and to_b <= SAME and (to_a is None or to_a - to_b >= APART):
        return "b"
    return None
