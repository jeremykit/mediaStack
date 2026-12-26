"""On-demand frame extraction for the online trim preview.

The trim dialog only needs the picture at a given timestamp, not the video stream.
`-ss` is placed *before* `-i` so FFmpeg seeks on the input side (reads the keyframe
neighbourhood only) instead of decoding the whole file. Nothing here re-encodes or
downloads the full video.
"""
import asyncio
import hashlib
import logging
from pathlib import Path
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)

FRAME_WIDTH = 640
THUMB_WIDTH = 160
THUMB_HEIGHT = 90
STORYBOARD_COUNT = 10
FRAME_TIMEOUT = 20
SPRITE_TIMEOUT = 60


async def _run_ffmpeg(cmd: list[str], timeout: int) -> Optional[bytes]:
    """Run FFmpeg and return stdout, or None on failure/timeout."""
    process = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.communicate()
        logger.warning("frame extraction timed out: %s", " ".join(cmd[:6]))
        return None
    if process.returncode != 0:
        logger.warning("ffmpeg failed (%s): %s", process.returncode, stderr.decode(errors="replace")[-300:])
        return None
    return stdout


async def extract_frame(
    file_path: Path, t: float, width: int = FRAME_WIDTH, timeout: int = FRAME_TIMEOUT
) -> Optional[bytes]:
    """Return one JPEG frame at timestamp `t` without decoding the whole file."""
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-ss", f"{max(t, 0):.3f}",
        "-i", str(file_path),
        "-frames:v", "1",
        "-vf", f"scale={width}:-2",
        "-q:v", "3",
        "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1",
    ]
    data = await _run_ffmpeg(cmd, timeout)
    # JPEG SOI marker — guards against an empty or non-image stdout.
    if not data or not data.startswith(b"\xff\xd8"):
        return None
    return data


def _cache_key(file_path: Path) -> str:
    stat = file_path.stat()
    raw = f"{file_path}|{stat.st_size}|{int(stat.st_mtime)}"
    return hashlib.md5(raw.encode()).hexdigest()[:16]


def storyboard_dir_for(file_path: Path) -> Path:
    """Per-file cache directory; the key is a hash, so it cannot be traversed."""
    return settings.storage_path / "frames" / _cache_key(file_path)


def storyboard_times(duration: float, count: int = STORYBOARD_COUNT) -> list[float]:
    """Evenly spaced sample timestamps (middle of each bucket)."""
    if duration <= 0:
        return [0.0] * count
    return [round(duration * (i + 0.5) / count, 3) for i in range(count)]


async def build_storyboard(
    file_path: Path, duration: float, count: int = STORYBOARD_COUNT
) -> Optional[Path]:
    """Build a single horizontal sprite of `count` thumbnails, cached on disk.

    Each frame uses input-side seeking, so the cost is O(count) keyframe reads rather
    than O(duration) decoding. Returns the sprite path, or None when FFmpeg fails.
    """
    cache = storyboard_dir_for(file_path)
    sprite = cache / "sprite.jpg"
    if sprite.is_file() and sprite.stat().st_size > 0:
        return sprite

    cache.mkdir(parents=True, exist_ok=True)
    times = storyboard_times(duration, count)
    for i, t in enumerate(times):
        data = await extract_frame(file_path, t, width=THUMB_WIDTH)
        if not data:
            logger.warning("storyboard frame %s at t=%s failed", i, t)
            return None
        (cache / f"frame_{i:02d}.jpg").write_bytes(data)

    tile_filter = (
        f"scale={THUMB_WIDTH}:{THUMB_HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={THUMB_WIDTH}:{THUMB_HEIGHT}:(ow-iw)/2:(oh-ih)/2,"
        f"tile={count}x1"
    )
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-framerate", "1", "-i", str(cache / "frame_%02d.jpg"),
        "-vf", tile_filter,
        "-frames:v", "1", str(sprite),
    ]
    out = await _run_ffmpeg(cmd, SPRITE_TIMEOUT)
    for frame_file in cache.glob("frame_*.jpg"):
        frame_file.unlink(missing_ok=True)
    if out is None or not sprite.is_file():
        return None
    return sprite
