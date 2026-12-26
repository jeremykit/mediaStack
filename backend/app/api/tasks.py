from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, func
from sqlalchemy.orm import selectinload
from pathlib import Path
from typing import List
import asyncio
import os

from app.database import get_db
from app.models import Admin, RecordTask, LiveSource, TaskStatus, VideoFile
from app.schemas.task import TaskResponse, TaskWithSourceResponse
from app.api.deps import get_current_user
from app.schemas.page import PageResponse
from app.services.recorder import RecorderService
from app.services import media_probe, repair_service
from app.services.media_probe import resolve_storage_path
from app.config import settings

router = APIRouter(prefix="/api", tags=["tasks"])


@router.post("/sources/{source_id}/record/start", response_model=TaskResponse)
async def start_recording(
    source_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Admin = Depends(get_current_user)
):
    try:
        task = await RecorderService.start_recording(source_id, db)
        return task
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/sources/{source_id}/record/stop", response_model=TaskResponse)
async def stop_recording(
    source_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Admin = Depends(get_current_user)
):
    result = await db.execute(
        select(RecordTask).where(
            RecordTask.source_id == source_id,
            RecordTask.status == TaskStatus.recording
        )
    )
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=400, detail="No active recording for this source")

    try:
        task = await RecorderService.stop_recording(task.id, db)
        await db.refresh(task)
        return task
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


async def _repair_available(task: RecordTask) -> bool:
    """Whether to offer the 修复 button for this task in the recording list."""
    if task.status in (TaskStatus.failed, TaskStatus.interrupted):
        return True
    if task.status != TaskStatus.completed or not task.file_path:
        return False
    try:
        path = resolve_storage_path(task.file_path)
        if not path or not path.exists():
            return False
        return await media_probe.audio_asc_missing(path)
    except OSError:
        return False


@router.get("/tasks", response_model=PageResponse[TaskWithSourceResponse])
async def list_tasks(
    page: int = Query(1, ge=1),
    page_size: int = Query(15, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: Admin = Depends(get_current_user)
):
    # Total count
    total_result = await db.execute(select(func.count(RecordTask.id)))
    total = total_result.scalar() or 0

    result = await db.execute(
        select(RecordTask)
        .options(selectinload(RecordTask.source).selectinload(LiveSource.category))
        .join(LiveSource)
        .order_by(RecordTask.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    tasks = result.scalars().all()
    repair_flags = await asyncio.gather(*(_repair_available(task) for task in tasks))
    items = [
        TaskWithSourceResponse(
            id=task.id, source_id=task.source_id, status=task.status,
            started_at=task.started_at, ended_at=task.ended_at,
            file_path=task.file_path, file_size=task.file_size,
            duration=task.duration, error_message=task.error_message,
            created_at=task.created_at,
            source_name=task.source.name,
            category_id=task.source.category_id,
            category_name=task.source.category.name if task.source.category else None,
            repair_available=flag,
        )
        for task, flag in zip(tasks, repair_flags)
    ]

    from math import ceil
    return PageResponse[TaskWithSourceResponse](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=ceil(total / page_size) if page_size else 0,
    )


@router.get("/tasks/{task_id}", response_model=TaskResponse)
async def get_task(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Admin = Depends(get_current_user)
):
    result = await db.execute(select(RecordTask).where(RecordTask.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.post("/tasks/{task_id}/repair", response_model=TaskResponse)
async def repair_recording(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Admin = Depends(get_current_user)
):
    """Repair an interrupted/failed recording or a web-incompatible one.

    Fragmented MP4 files are remuxed with ffmpeg (fast, no reference needed); a complete
    MP4 whose AAC track lacks the AudioSpecificConfig is repaired by re-encoding the
    audio only (nginx-vod-module would otherwise 404 every `/vod/` URL); files without
    an index fall back to untrunc with a reference recording. All run in the background
    and the task row is updated with the outcome (see repair_service.py).
    """
    result = await db.execute(select(RecordTask).where(RecordTask.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status == TaskStatus.recording:
        raise HTTPException(status_code=400, detail="任务正在录制中，无法修复")
    full_path = resolve_storage_path(task.file_path)
    if not full_path or not full_path.exists():
        raise HTTPException(status_code=400, detail="录制文件不存在")
    method = await repair_service.detect_method(full_path)
    if method == "untrunc" and not repair_service.find_untrunc():
        raise HTTPException(
            status_code=400,
            detail="未配置 untrunc：设置 UNTRUNC_BIN 或将 untrunc 放入容器 PATH"
        )
    if method == "none":
        raise HTTPException(
            status_code=400,
            detail="文件索引与音频配置均完整，无需修复",
        )
    if repair_service.is_repairing(task_id):
        raise HTTPException(status_code=400, detail="修复已在进行中")

    if method == "remux":
        running_msg = "repair running: remuxing fragmented MP4 (fast, no reference needed)"
    elif method == "audio":
        running_msg = "repair running: re-encoding AAC audio to restore AudioSpecificConfig"
    else:
        running_msg = "repair running: untrunc is rebuilding the index (this can take a while)"
    task.error_message = running_msg
    await db.commit()
    await db.refresh(task)

    asyncio.create_task(repair_service.repair_task(task_id))
    return task


async def _videos_for_task(db: AsyncSession, task: RecordTask) -> list[VideoFile]:
    """Videos that originate from this recording task (same task_id or recording file).

    Recording tasks and 录制管理 are independent domains. A task can have a linked
    VideoFile row (created by `RecorderService._register_video`); after the video was
    trimmed, `VideoFile.file_path` may already point at a different trimmed file, so
    the `task_id` link is the primary relation. The filename fallback covers rows whose
    `task_id` was already nulled by an earlier task deletion.
    """
    result = await db.execute(select(VideoFile).where(VideoFile.task_id == task.id))
    videos = list(result.scalars().all())
    if not task.file_path:
        return videos

    target = os.path.basename(str(task.file_path).replace("\\", "/"))
    if not target:
        return videos
    candidates = await db.execute(
        select(VideoFile).where(VideoFile.task_id.is_(None), VideoFile.file_path.endswith(target))
    )
    for video in candidates.scalars().all():
        name = os.path.basename(str(video.file_path).replace("\\", "/"))
        if name == target:
            videos.append(video)
    return videos


@router.delete("/tasks/{task_id}", status_code=204)
async def delete_task(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Admin = Depends(get_current_user)
):
    """Delete a recording task record only (admin only).

    Tasks and the 录制管理 video library are separate domains. If a VideoFile was
    generated from this task, deleting the task keeps both the video row and its mp4
    (and only unlinks `task_id`), so the video stays playable/trimmable in 录制管理.
    Only a leftover recording file that no VideoFile references (e.g. an unplayable
    failed recording) is removed from disk.
    """
    result = await db.execute(
        select(RecordTask).where(RecordTask.id == task_id)
    )
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    # Cannot delete a task that is currently recording
    if task.status == TaskStatus.recording:
        raise HTTPException(status_code=400, detail="Cannot delete a task that is currently recording")

    related_videos = await _videos_for_task(db, task)
    keep_file = bool(related_videos)
    if keep_file:
        for video in related_videos:
            if video.task_id == task.id:
                video.task_id = None

    file_path = resolve_storage_path(task.file_path)

    await db.delete(task)
    await db.commit()

    # Only remove an orphan recording artifact; never touch files owned by a video row
    if not keep_file and file_path and os.path.exists(file_path):
        try:
            os.remove(file_path)
        except OSError:
            pass
