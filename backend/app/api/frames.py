"""Trim preview endpoints: one frame at a timestamp and a storyboard sprite.

All endpoints require admin auth. The frontend fetches images as blobs via axios
(so the JWT header is present) instead of using plain <img src>.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.models import Admin, VideoFile
from app.services import frame_extractor
from app.services.media_probe import resolve_storage_path

router = APIRouter(prefix="/api/videos", tags=["frames"])


async def _video_or_404(video_id: int, db: AsyncSession) -> VideoFile:
    result = await db.execute(select(VideoFile).where(VideoFile.id == video_id))
    video = result.scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")
    return video


def _file_path(video: VideoFile):
    path = resolve_storage_path(video.file_path)
    if not path or not path.is_file():
        raise HTTPException(status_code=404, detail="Video file not found")
    return path


async def _duration(video: VideoFile, path) -> float:
    duration = float(video.duration or 0)
    if duration > 0:
        return duration
    from app.services import media_probe

    info = await media_probe.probe(path)
    return float(info.duration or 0)


@router.get("/{video_id}/frame")
async def get_frame(
    video_id: int,
    t: float = Query(..., ge=0, description="Timestamp in seconds"),
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_user),
):
    """One JPEG at `t`. Uses input-side seeking; the full video is never read."""
    video = await _video_or_404(video_id, db)
    path = _file_path(video)
    duration = await _duration(video, path)
    if duration > 0 and t > duration + 0.5:
        raise HTTPException(status_code=400, detail="Timestamp exceeds video duration")

    data = await frame_extractor.extract_frame(path, t)
    if not data:
        raise HTTPException(status_code=422, detail="Failed to extract frame at this timestamp")
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.get("/{video_id}/storyboard")
async def get_storyboard(
    video_id: int,
    count: int = Query(frame_extractor.STORYBOARD_COUNT, ge=4, le=30),
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_user),
):
    """Metadata + sample timestamps; builds the sprite once and caches it."""
    video = await _video_or_404(video_id, db)
    path = _file_path(video)
    duration = await _duration(video, path)
    sprite = await frame_extractor.build_storyboard(path, duration, count)
    if not sprite:
        raise HTTPException(status_code=500, detail="Failed to build storyboard")

    return {
        "sprite_url": f"/api/videos/{video_id}/storyboard/sprite",
        "duration": duration,
        "count": count,
        "times": frame_extractor.storyboard_times(duration, count),
        "width": frame_extractor.THUMB_WIDTH,
        "height": frame_extractor.THUMB_HEIGHT,
    }


@router.get("/{video_id}/storyboard/sprite")
async def get_storyboard_sprite(
    video_id: int,
    db: AsyncSession = Depends(get_db),
    _: Admin = Depends(get_current_user),
):
    """Cached horizontal sprite built from evenly spaced keyframe seeks."""
    video = await _video_or_404(video_id, db)
    path = _file_path(video)
    sprite = frame_extractor.storyboard_dir_for(path) / "sprite.jpg"
    if not sprite.is_file():
        raise HTTPException(status_code=404, detail="Storyboard not built yet")
    return FileResponse(
        sprite,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )
