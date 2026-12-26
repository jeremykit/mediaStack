"""Shared ffprobe helpers for recording, reconciliation and repair flows.

`has_index()` is the cheap check (a few KB read from head/tail) used to spot files that
were interrupted before FFmpeg wrote its index; `probe()` is the accurate ffprobe based
check used when a task or a publish action is about to trust a file.
"""
import asyncio
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

PROBE_TIMEOUT = 20.0

# Progressive MP4 keeps its index in `moov`, fragmented MP4 in `moov` + one `moof` per fragment.
INDEX_BOXES = (b"moov", b"moof")
HEAD_BYTES = 1 << 20  # 1 MB - covers ftyp/moov/moof of a faststart or fragmented file
TAIL_BYTES = 8 << 20  # 8 MB - covers a moov written at the end of a progressive file


@dataclass
class MediaInfo:
    ok: bool
    duration: Optional[int] = None
    has_video: bool = False
    has_audio: bool = False
    error: Optional[str] = None


def resolve_storage_path(file_path: Optional[str | Path]) -> Optional[Path]:
    """Resolve a DB file path (absolute or relative to storage_path) to a usable Path.

    Recordings store absolute paths while uploads and trimmed videos store paths relative
    to `settings.storage_path`. Callers must resolve before probing or opening the file.
    """
    if file_path is None or file_path == "":
        return None
    from app.config import settings

    path = Path(file_path)
    return path if path.is_absolute() else settings.storage_path / path


def is_fragmented(path: Path) -> bool:
    """Check whether an MP4 carries moof fragments (can be remuxed without untrunc)."""
    try:
        size = path.stat().st_size
        if size == 0:
            return False
        with open(path, "rb") as handle:
            return b"moof" in handle.read(min(HEAD_BYTES, size))
    except OSError as exc:
        logger.warning("cannot inspect %s: %s", path, exc)
        return False


def has_index(path: Optional[Path]) -> bool:
    """Cheap guess whether the file carries an index (moov at head/tail, or moof fragments)."""
    if path is None:
        return False
    try:
        size = path.stat().st_size
        if size == 0:
            return False
        with open(path, "rb") as handle:
            head = handle.read(min(HEAD_BYTES, size))
            if any(box in head for box in INDEX_BOXES):
                return True
            if size > HEAD_BYTES:
                handle.seek(max(size - TAIL_BYTES, 0))
                return b"moov" in handle.read()
        return False
    except OSError as exc:
        logger.warning("cannot inspect %s: %s", path, exc)
        return False


async def probe(path: Optional[Path], timeout: float = PROBE_TIMEOUT) -> MediaInfo:
    """Run ffprobe and report whether the file is playable media."""
    if path is None:
        return MediaInfo(ok=False, error="no file path recorded")
    if not path.exists():
        return MediaInfo(ok=False, error="file not found")

    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-show_entries", "stream=codec_type",
        "-of", "json",
        str(path),
    ]

    try:
        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
    except OSError as exc:
        return MediaInfo(ok=False, error=f"cannot run ffprobe: {exc}")

    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return MediaInfo(ok=False, error=f"ffprobe timed out after {timeout:.0f}s")

    if process.returncode != 0:
        lines = [line for line in stderr.decode(errors="replace").splitlines() if line.strip()]
        detail = lines[-1].strip() if lines else f"ffprobe exit code {process.returncode}"
        return MediaInfo(ok=False, error=detail)

    try:
        payload = json.loads(stdout.decode(errors="replace") or "{}")
    except json.JSONDecodeError:
        return MediaInfo(ok=False, error="ffprobe returned invalid JSON")

    streams = payload.get("streams") or []
    has_video = any(stream.get("codec_type") == "video" for stream in streams)
    has_audio = any(stream.get("codec_type") == "audio" for stream in streams)

    duration = None
    raw_duration = (payload.get("format") or {}).get("duration")
    if raw_duration not in (None, "N/A"):
        try:
            duration = int(float(raw_duration))
        except (TypeError, ValueError):
            duration = None

    if not streams:
        return MediaInfo(ok=False, duration=duration, error="no stream found (index missing?)")
    if not (has_video or has_audio):
        return MediaInfo(ok=False, duration=duration, has_video=has_video, has_audio=has_audio,
                         error="no audio or video stream found")

    return MediaInfo(ok=True, duration=duration, has_video=has_video, has_audio=has_audio)


async def decode_verified(path: Path, timeout: float = 600.0) -> tuple[Optional[bool], Optional[str]]:
    """Full-decode a file with ffmpeg, returning (error_free, error_detail).

    `None` means the check could not finish (timeout / ffmpeg missing) - it is not treated
    as a hard failure so long recordings are not discarded because of a slow verification.
    """
    cmd = ["ffmpeg", "-hide_banner", "-v", "error", "-nostdin", "-i", str(path), "-f", "null", "-"]
    try:
        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
        )
    except OSError as exc:
        return None, f"cannot run ffmpeg: {exc}"

    try:
        _, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return None, f"decode check timed out after {timeout:.0f}s"

    errors = [line.strip() for line in stderr.decode(errors="replace").splitlines() if line.strip()]
    if process.returncode != 0 or errors:
        return False, errors[-1] if errors else f"ffmpeg decode exit code {process.returncode}"
    return True, None

async def audio_asc_missing(path: Optional[Path], timeout: float = PROBE_TIMEOUT) -> bool:
    """True when the file has an AAC track whose `esds` lacks the AudioSpecificConfig.

    Recordings made with `+empty_moov` but without `+delay_moov` write moov before
    `aac_adtstoasc` produces the AAC AudioSpecificConfig, so the mp4a/esds box has no
    tag 0x05. FFmpeg/ffprobe still play such files (profile reported as -1), but
    nginx-vod-module rejects them with VOD_BAD_DATA (404 on every `/vod/` URL).
    """
    if path is None or not path.exists():
        return False
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "a",
        "-show_entries", "stream=codec_name,profile", "-of", "json", str(path),
    ]
    try:
        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
    except OSError as exc:
        logger.warning("cannot run ffprobe for AAC check: %s", exc)
        return False
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return False
    if process.returncode != 0:
        return False
    try:
        streams = json.loads(stdout.decode(errors="replace") or "{}").get("streams", [])
    except (ValueError, AttributeError):
        return False
    for stream in streams:
        if str(stream.get("codec_name", "")).lower() != "aac":
            continue
        profile = str(stream.get("profile", "")).strip().lower()
        if profile in ("", "-1", "unknown", "none"):
            return True
    return False
