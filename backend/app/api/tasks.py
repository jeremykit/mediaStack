from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, func
from sqlalchemy.orm import selectinload
from pathlib import Path
from typing import List
import asyncio
import os

from app.database import get_db
from app.models import Admin, RecordTask, LiveSource, TaskStatus
from app.schemas.task import TaskResponse, TaskWithSourceResponse
from app.api.deps import get_current_user
from app.schemas.page import PageResponse
from app.services.recorder import RecorderService
from app.services import repair_service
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
    items = [
        TaskWithSourceResponse(
            id=task.id, source_id=task.source_id, status=task.status,
            started_at=task.started_at, ended_at=task.ended_at,
            file_path=task.file_path, file_size=task.file_size,
            duration=task.duration, error_message=task.error_message,
            created_at=task.created_at,
            source_name=task.source.name,
            category_id=task.source.category_id,
            category_name=task.source.category.name if task.source.category else None
        )
        for task in tasks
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
    """Repair an interrupted/failed recording.

    Fragmented MP4 files are remuxed with ffmpeg (fast, no reference needed); files
    without moof fragments fall back to untrunc with a reference recording. Both run in
    the background and the task row is updated with the outcome (see repair_service.py).
    """
    result = await db.execute(select(RecordTask).where(RecordTask.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status == TaskStatus.recording:
        raise HTTPException(status_code=400, detail="任务正在录制中，无法修复")
    if not task.file_path or not Path(task.file_path).exists():
        raise HTTPException(status_code=400, detail="录制文件不存在")
    method = repair_service.choose_method(Path(task.file_path))
    if method == "untrunc" and not repair_service.find_untrunc():
        raise HTTPException(
            status_code=400,
            detail="未配置 untrunc：设置 UNTRUNC_BIN 或将 untrunc 放入容器 PATH"
        )
    if repair_service.is_repairing(task_id):
        raise HTTPException(status_code=400, detail="修复已在进行中")

    task.error_message = (
        "repair running: remuxing fragmented MP4 (fast, no reference needed)"
        if method == "remux"
        else "repair running: untrunc is rebuilding the index (this can take a while)"
    )
    await db.commit()
    await db.refresh(task)

    asyncio.create_task(repair_service.repair_task(task_id))
    return task


@router.delete("/tasks/{task_id}", status_code=204)
async def delete_task(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Admin = Depends(get_current_user)
):
    """Delete a recording task and its file (admin only)."""
    result = await db.execute(
        select(RecordTask).where(RecordTask.id == task_id)
    )
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    # Cannot delete a task that is currently recording
    if task.status == TaskStatus.recording:
        raise HTTPException(status_code=400, detail="Cannot delete a task that is currently recording")

    # Build full path from storage_path and relative file_path
    file_path = settings.storage_path / task.file_path if task.file_path else None

    await db.delete(task)
    await db.commit()

    # Delete the physical file if it exists
    if file_path and os.path.exists(file_path):
        try:
            os.remove(file_path)
        except OSError:
            pass
