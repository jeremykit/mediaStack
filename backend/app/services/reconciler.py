"""Startup reconciliation for recording tasks left behind by a crash, deploy or restart.

FFmpeg runs as a child of the API process, so it dies with the server. Any task still
marked pending/recording at startup therefore has no process behind it - and because
`start_recording` refuses a source that is already recording, such a task would block
that source forever. Those tasks are marked interrupted and their output file is checked.
"""
import logging
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RecordTask, TaskStatus, VideoFile, VideoStatus
from app.services import media_probe
from app.services.media_probe import resolve_storage_path

logger = logging.getLogger(__name__)

STALE_STATUSES = (TaskStatus.pending, TaskStatus.recording)


async def reconcile_recordings(db: AsyncSession) -> dict:
    """Fix tasks that a previous process left pending/recording. Returns a summary."""
    result = await db.execute(select(RecordTask).where(RecordTask.status.in_(STALE_STATUSES)))
    stale_tasks = result.scalars().all()
    if not stale_tasks:
        return {"stale": 0, "damaged": 0}

    note = "server stopped while this recording was running"
    damaged = 0

    for task in stale_tasks:
        path = resolve_storage_path(task.file_path)
        info = await media_probe.probe(path)

        if not info.ok:
            damaged += 1
            reason = info.error or "unknown error"
            task.error_message = f"{note}; output file is not playable ({reason}) - repair required"
        else:
            task.error_message = f"{note}; output file is playable"

        task.status = TaskStatus.interrupted
        task.ended_at = task.ended_at or datetime.now()
        if path and path.exists():
            task.file_size = path.stat().st_size
            task.duration = info.duration

        video_result = await db.execute(select(VideoFile).where(VideoFile.task_id == task.id))
        video = video_result.scalar_one_or_none()
        if video:
            if path and path.exists():
                video.file_size = path.stat().st_size
                video.duration = info.duration
            # Keep an unplayable recording out of the catalogue.
            if not info.ok:
                video.status = VideoStatus.offline

    await db.commit()
    logger.warning(
        "reconciled %d stale recording task(s), %d with an unplayable file", len(stale_tasks), damaged
    )
    return {"stale": len(stale_tasks), "damaged": damaged}