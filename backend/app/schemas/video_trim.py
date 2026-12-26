"""Schemas for video trimming API."""
from pydantic import BaseModel, Field
from datetime import datetime
from typing import List, Literal, Optional


class TrimSegment(BaseModel):
    """Kept segment of the trimmed output, in seconds."""
    start: int = Field(..., ge=0, description="Segment start in seconds")
    end: int = Field(..., gt=0, description="Segment end in seconds")


class TrimVideoRequest(BaseModel):
    """Request schema for trimming a video.

    - mode='keep' (default, backward compatible): keep [start_time, end_time].
    - mode='remove': remove the intervals in `remove_segments`; the remaining
      content is concatenated in order into the final video.
    """
    mode: Literal["keep", "remove"] = Field(
        default="keep",
        description="keep = keep [start_time, end_time]; remove = cut out remove_segments and join the rest",
    )
    start_time: int = Field(default=0, ge=0, description="Start time in seconds (keep mode)")
    end_time: int = Field(default=0, ge=0, description="End time in seconds (keep mode)")
    remove_segments: List[TrimSegment] = Field(
        default_factory=list,
        description="Intervals to remove and discard (remove mode)",
    )
    extract_audio: bool = Field(default=False, description="Extract audio from trimmed video")
    keep_original: bool = Field(default=False, description="Keep original video file")


class TrimTaskResponse(BaseModel):
    """Response schema for a trim task."""
    id: int
    video_id: int
    status: str
    mode: str = "keep"
    start_time: int
    end_time: int
    segments: List[TrimSegment] = Field(default_factory=list)
    extract_audio: bool
    keep_original: bool
    audio_bitrate: str
    trimmed_video_path: Optional[str]
    extracted_audio_path: Optional[str]
    created_at: datetime
    completed_at: Optional[datetime]
    error_message: Optional[str]

    class Config:
        from_attributes = True
