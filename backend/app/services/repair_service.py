"""Repair an interrupted or web-incompatible recording.

Fragmented MP4 (contains `moof`) is repaired by a lossless ffmpeg remux
(`-c copy -movflags +faststart`), which needs no reference file and no untrunc.
Progressive MP4 missing its `moov` falls back to untrunc
(https://github.com/anthwlock/untrunc) with a reference recording of the same source.
An otherwise valid MP4 whose AAC track lacks the AudioSpecificConfig (recorded without
`+delay_moov`) is repaired by re-encoding only the audio track — nginx-vod-module would
otherwise answer 404 for every `/vod/` URL of that file.

The damaged file is never modified: the repaired copy is written next to it with a
`_fixed` suffix, verified with ffprobe + full decode, and only then is the database updated.
"""
import asyncio
import logging
import os
import shlex
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import RecordTask, TaskStatus, VideoFile, VideoStatus
from app.services import media_probe
from app.services.media_probe import resolve_storage_path

logger = logging.getLogger(__name__)

# untrunc rescans the whole mdat and can take minutes on a long recording.
REPAIR_TIMEOUT = 3600.0

# Task ids with a repair currently running (in-process guard against double starts).
_repairing: set[int] = set()


def is_repairing(task_id: int) -> bool:
    return task_id in _repairing


@dataclass
class RepairResult:
    ok: bool
    message: str
    output: Optional[Path] = None
    duration: Optional[int] = None
    method: str = ""


def find_untrunc() -> Optional[str]:
    """Locate the untrunc executable (configured path first, then $PATH)."""
    if settings.untrunc_bin:
        candidate = Path(settings.untrunc_bin)
        if candidate.exists():
            return str(candidate)
        logger.warning("configured untrunc binary does not exist: %s", settings.untrunc_bin)
    return shutil.which("untrunc")


def choose_method(broken: Path) -> str:
    """Pick 'remux' for fragmented MP4 (fast, no reference), 'untrunc' otherwise."""
    return "remux" if media_probe.is_fragmented(broken) else "untrunc"


async def detect_method(broken: Path) -> str:
    """Pick the repair strategy for `broken`: remux / audio / untrunc / none."""
    if media_probe.is_fragmented(broken):
        return "remux"
    if not media_probe.has_index(broken):
        return "untrunc"
    if await media_probe.audio_asc_missing(broken):
        return "audio"
    return "none"


def fixed_path_for(broken: Path) -> Path:
    return broken.with_name(f"{broken.stem}_fixed{broken.suffix}")


def _same_directory(output: Path, broken: Path) -> bool:
    try:
        return output.resolve().parent == broken.resolve().parent
    except OSError:
        return False


async def choose_reference(
    db: AsyncSession, source_id: Optional[int], broken: Path, limit: int = 20
) -> Optional[Path]:
    """Pick another playable recording of the same source to use as untrunc reference."""
    query = select(RecordTask).where(RecordTask.file_path.is_not(None))
    if source_id is not None:
        query = query.where(RecordTask.source_id == source_id)
    query = query.order_by(RecordTask.id.desc()).limit(limit)

    result = await db.execute(query)
    for task in result.scalars().all():
        candidate = resolve_storage_path(task.file_path)
        if candidate is None or candidate == broken or not candidate.exists():
            continue
        if not media_probe.has_index(candidate):
            continue
        info = await media_probe.probe(candidate)
        if info.ok:
            return candidate
    return None


async def remux_file(
    broken: Path,
    output: Optional[Path] = None,
    allow_outside: bool = False,
) -> RepairResult:
    """Rebuild a standard moov-at-front MP4 from a fragmented recording with ffmpeg.

    Requires no reference file and no untrunc. `broken` is never modified; the repaired
    copy is verified with ffprobe and a full decode before anything is reported as fixed.
    """
    broken = broken.resolve()
    output = (output or fixed_path_for(broken)).resolve()
    if not broken.exists():
        return RepairResult(False, f"damaged file not found: {broken}")
    if output == broken:
        return RepairResult(False, "refusing to overwrite the damaged file")
    if not allow_outside and not _same_directory(output, broken):
        return RepairResult(False, f"output must be written next to the damaged file ({broken.parent})")

    cmd = [
        "ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
        "-i", str(broken), "-c", "copy", "-movflags", "+faststart", str(output),
    ]
    try:
        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
        )
    except OSError as exc:
        return RepairResult(False, f"cannot run ffmpeg: {exc}")

    try:
        _, stderr = await asyncio.wait_for(process.communicate(), timeout=settings.record_remux_timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        output.unlink(missing_ok=True)
        return RepairResult(False, f"remux timed out after {settings.record_remux_timeout}s")

    if process.returncode != 0:
        lines = [line.strip() for line in stderr.decode(errors="replace").splitlines() if line.strip()]
        output.unlink(missing_ok=True)
        return RepairResult(
            False, f"remux failed (exit code {process.returncode}): {lines[-1] if lines else 'unknown error'}"
        )
    if not output.exists() or output.stat().st_size == 0:
        return RepairResult(False, f"remux did not produce {output}")

    info = await media_probe.probe(output)
    if not info.ok:
        output.unlink(missing_ok=True)
        return RepairResult(False, f"remuxed file is still unplayable: {info.error}")
    decode_ok, detail = await media_probe.decode_verified(output)
    if decode_ok is False:
        output.unlink(missing_ok=True)
        return RepairResult(False, f"remuxed file failed decode check: {detail}")

    return RepairResult(
        True, f"repaired by ffmpeg remux ({info.duration or 0}s)",
        output=output, duration=info.duration, method="remux"
    )


async def repair_audio_file(
    broken: Path,
    output: Optional[Path] = None,
    allow_outside: bool = False,
    in_place: bool = False,
) -> RepairResult:
    """Re-encode only the audio track so the mp4a/esds box gets an AAC AudioSpecificConfig.

    Video is stream-copied. Used for recordings made without `+delay_moov`: the video and
    AAC samples are valid, only the descriptor (esds tag 0x05) is missing, which makes
    nginx-vod-module return 404 for `/vod/` even though ffprobe plays the file.
    `in_place` is for chaining after a remux (already a repaired copy, original untouched).
    """
    broken = broken.resolve()
    output = (output or fixed_path_for(broken)).resolve()
    if not broken.exists():
        return RepairResult(False, f"damaged file not found: {broken}")
    if output == broken and not in_place:
        return RepairResult(False, "refusing to overwrite the damaged file")
    if not allow_outside and not _same_directory(output, broken):
        return RepairResult(False, f"output must be written next to the damaged file ({broken.parent})")

    tmp = output.with_name(f"{output.stem}.tmp{output.suffix}")
    tmp.unlink(missing_ok=True)
    cmd = [
        "ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
        "-i", str(broken), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", str(tmp),
    ]
    try:
        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
        )
    except OSError as exc:
        return RepairResult(False, f"cannot run ffmpeg: {exc}")

    try:
        _, stderr = await asyncio.wait_for(process.communicate(), timeout=REPAIR_TIMEOUT)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        tmp.unlink(missing_ok=True)
        return RepairResult(False, f"audio repair timed out after {REPAIR_TIMEOUT:.0f}s")

    if process.returncode != 0:
        lines = [line.strip() for line in stderr.decode(errors="replace").splitlines() if line.strip()]
        tmp.unlink(missing_ok=True)
        return RepairResult(
            False, f"audio repair failed (exit code {process.returncode}): {lines[-1] if lines else 'unknown error'}"
        )
    if not tmp.exists() or tmp.stat().st_size == 0:
        return RepairResult(False, f"audio repair did not produce {output}")

    info = await media_probe.probe(tmp)
    if not info.ok:
        tmp.unlink(missing_ok=True)
        return RepairResult(False, f"repaired file is still unplayable: {info.error}")
    if await media_probe.audio_asc_missing(tmp):
        tmp.unlink(missing_ok=True)
        return RepairResult(False, "audio repair did not restore the AAC AudioSpecificConfig")
    decode_ok, detail = await media_probe.decode_verified(tmp)
    if decode_ok is False:
        tmp.unlink(missing_ok=True)
        return RepairResult(False, f"repaired file failed decode check: {detail}")

    try:
        os.replace(tmp, output)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        return RepairResult(False, f"cannot write repaired file: {exc}")

    return RepairResult(
        True, f"audio re-encoded to restore AAC AudioSpecificConfig ({info.duration or 0}s)",
        output=output, duration=info.duration, method="audio"
    )


async def repair_file(
    broken: Path,
    reference: Path,
    output: Optional[Path] = None,
    extra_args: Optional[list] = None,
    allow_outside: bool = False,
) -> RepairResult:
    """Run untrunc and verify the repaired file. Never touches `broken`."""
    binary = find_untrunc()
    if not binary:
        return RepairResult(False, "untrunc binary not found (set UNTRUNC_BIN or install untrunc)")

    broken = broken.resolve()
    reference = reference.resolve()
    output = (output or fixed_path_for(broken)).resolve()

    if not broken.exists():
        return RepairResult(False, f"damaged file not found: {broken}")
    if not reference.exists():
        return RepairResult(False, f"reference file not found: {reference}")
    if output == broken:
        return RepairResult(False, "refusing to overwrite the damaged file")
    if not allow_outside and not _same_directory(output, broken):
        return RepairResult(False, f"output must be written next to the damaged file ({broken.parent})")

    args = shlex.split(settings.untrunc_args or "") if extra_args is None else extra_args
    cmd = [binary, "-n", *args, "-dst", str(output), str(reference), str(broken)]
    logger.info("repairing %s with reference %s", broken, reference)

    try:
        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
    except OSError as exc:
        return RepairResult(False, f"cannot run untrunc: {exc}")

    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=REPAIR_TIMEOUT)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return RepairResult(False, f"untrunc timed out after {REPAIR_TIMEOUT:.0f}s")

    tail = "\n".join(stdout.decode(errors="replace").splitlines()[-5:])
    if process.returncode != 0:
        return RepairResult(False, f"untrunc failed (exit code {process.returncode}): {tail}")
    if not output.exists():
        return RepairResult(False, f"untrunc did not produce {output}: {tail}")

    info = await media_probe.probe(output)
    if not info.ok:
        return RepairResult(False, f"repaired file is still unplayable: {info.error}")

    return RepairResult(True, f"repaired ({info.duration or 0}s)", output=output, duration=info.duration)


async def repair_task(
    task_id: int, reference: Optional[Path] = None, method: str = "auto"
) -> RepairResult:
    """Repair the file of one recording task and persist the outcome."""
    if task_id in _repairing:
        return RepairResult(False, f"repair for task {task_id} is already running")
    _repairing.add(task_id)
    try:
        return await _repair_task(task_id, reference, method)
    finally:
        _repairing.discard(task_id)


async def _repair_task(
    task_id: int, reference: Optional[Path] = None, method: str = "auto"
) -> RepairResult:
    from app.database import async_session

    async with async_session() as db:
        result = await db.execute(select(RecordTask).where(RecordTask.id == task_id))
        task = result.scalar_one_or_none()
        if not task:
            return RepairResult(False, f"task {task_id} not found")
        if not task.file_path:
            return RepairResult(False, f"task {task_id} has no file path")

        broken = resolve_storage_path(task.file_path)
        chosen = await detect_method(broken) if method == "auto" else method
        if chosen == "none":
            return RepairResult(False, "file is complete (index and AAC config present); nothing to repair")

        if chosen == "remux":
            logger.info("repairing %s by remuxing fragmented MP4 (no reference needed)", broken)
            outcome = await remux_file(broken)
            detail = "index rebuilt by ffmpeg remux (fragmented MP4, no reference needed)"
            if outcome.ok and await media_probe.audio_asc_missing(outcome.output):
                # Fragmented files recorded before `+delay_moov` also miss the AAC
                # AudioSpecificConfig; remux alone keeps that defect, so re-encode only
                # the audio of the freshly written repaired copy in place.
                audio_outcome = await repair_audio_file(
                    outcome.output, output=outcome.output, in_place=True
                )
                if not audio_outcome.ok:
                    outcome.output.unlink(missing_ok=True)
                    outcome = RepairResult(False, f"remux ok but audio repair failed: {audio_outcome.message}")
                else:
                    outcome = audio_outcome
                    detail += "; AAC audio re-encoded (AudioSpecificConfig was missing)"
        elif chosen == "audio":
            logger.info("repairing %s by re-encoding AAC audio (AudioSpecificConfig missing)", broken)
            outcome = await repair_audio_file(broken)
            detail = "AAC audio re-encoded so mp4a/esds carries AudioSpecificConfig (nginx-vod compatible)"
        else:
            reference = reference or await choose_reference(db, task.source_id, broken)
            if not reference:
                return RepairResult(
                    False,
                    "no playable reference recording found for this source; pass one explicitly",
                )
            outcome = await repair_file(broken, reference)
            outcome.method = "untrunc"
            detail = f"index rebuilt with untrunc (reference: {Path(reference).name})"

        if not outcome.ok:
            task.error_message = f"repair failed: {outcome.message}"
            await db.commit()
            return outcome

        output = outcome.output
        task.status = TaskStatus.completed
        task.file_size = output.stat().st_size
        task.duration = outcome.duration
        task.ended_at = task.ended_at or datetime.now()
        task.error_message = (
            f"{detail}; repaired file: {output.name}; damaged original kept"
        )

        video_result = await db.execute(select(VideoFile).where(VideoFile.task_id == task.id))
        video = video_result.scalar_one_or_none()
        if video:
            video.file_path = str(output)
            video.file_size = task.file_size
            video.duration = task.duration
            if video.status == VideoStatus.offline:
                video.status = VideoStatus.pending

        await db.commit()
        return outcome