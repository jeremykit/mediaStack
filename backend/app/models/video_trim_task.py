"""VideoTrimTask model for video trimming operations."""
import json
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Enum, Boolean, Text, Index
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
import enum

from app.database import Base


class TrimStatus(str, enum.Enum):
    pending = "pending"
    processing = "processing"
    completed = "completed"
    failed = "failed"


class VideoTrimTask(Base):
    """Video trim task model for tracking video trimming jobs."""

    __tablename__ = "video_trim_tasks"

    id = Column(Integer, primary_key=True, index=True)
    video_id = Column(Integer, ForeignKey("video_files.id", ondelete="CASCADE"), nullable=False)
    status = Column(Enum(TrimStatus), default=TrimStatus.pending, index=True)

    # Trim parameters
    # mode: 'keep' = keep [start_time, end_time]; 'remove' = remove remove_segments, keep/concat the rest
    mode = Column(String(16), nullable=False, server_default="keep", default="keep")
    start_time = Column(Integer, nullable=False)  # seconds (keep: range start; remove: 0)
    end_time = Column(Integer, nullable=False)    # seconds (keep: range end; remove: source duration)
    # Kept segments (JSON list of {"start": int, "end": int}) produced by the trim request;
    # for remove mode this is the concatenated result structure.
    segments_json = Column(Text, nullable=True)

    # Options
    extract_audio = Column(Boolean, default=False)
    keep_original = Column(Boolean, default=False)
    audio_bitrate = Column(String(8), default="192k")

    # Output paths
    trimmed_video_path = Column(String(512), nullable=True)
    extracted_audio_path = Column(String(512), nullable=True)

    # Metadata
    created_at = Column(DateTime, server_default=func.now())
    completed_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)

    # Relationships
    video = relationship("VideoFile", back_populates="trim_tasks")

    # Indexes
    __table_args__ = (
        Index("ix_video_trim_tasks_video_id", "video_id"),
    )

    @property
    def segments(self) -> list:
        """Kept segments of the trimmed result as [{'start': s, 'end': e}, ...]."""
        if self.segments_json:
            try:
                data = json.loads(self.segments_json)
            except (TypeError, ValueError):
                data = None
            if isinstance(data, list) and data:
                return data
        # Legacy tasks (keep mode) have no segments_json.
        return [{"start": int(self.start_time or 0), "end": int(self.end_time or 0)}]
