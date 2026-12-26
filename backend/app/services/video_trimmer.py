"""Video trimming service using FFmpeg."""
import asyncio
import json
import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.config import settings
from app.services import media_probe
from app.models import VideoFile, VideoTrimTask, TrimStatus, FileType, VideoStatus

MIN_SEGMENT_SECONDS = 1
MIN_GAP_SECONDS = 1


def _segment_dict(item) -> dict:
    """Normalize a remove segment from a Pydantic model or dict into ints."""
    if isinstance(item, dict):
        start, end = item.get("start"), item.get("end")
    else:
        start, end = getattr(item, "start", None), getattr(item, "end", None)
    if start is None or end is None:
        raise ValueError("移除区间格式无效")
    try:
        start_i, end_i = int(start), int(end)
    except (TypeError, ValueError):
        raise ValueError("移除区间格式无效")
    return {"start": start_i, "end": end_i}


def derive_keep_segments(duration: int, remove_segments) -> list[dict]:
    """Validate remove intervals and return the kept (kept/concat) segments.

    Rules (matching the trim editor UI):
    - at least one remove segment
    - 0 <= start < end <= duration, each segment at least 1 second
    - segments are non-overlapping and sorted; adjacent segments keep >= 1s gap
    - the final output keeps at least 1 second
    """
    if not duration or duration <= 0:
        raise ValueError("无法获取视频时长，无法执行多段移除")
    cuts = [_segment_dict(item) for item in (remove_segments or [])]
    if not cuts:
        raise ValueError("请至少添加一个要移除的区间")

    for cut in cuts:
        if cut["start"] < 0:
            raise ValueError("移除开始时间不能为负数")
        if cut["end"] <= cut["start"]:
            raise ValueError("移除结束时间必须大于开始时间")
        if cut["end"] > duration:
            raise ValueError(f"移除结束时间超出视频总时长（{duration}s）")
        if cut["end"] - cut["start"] < MIN_SEGMENT_SECONDS:
            raise ValueError(f"每个移除区间至少 {MIN_SEGMENT_SECONDS} 秒")

    cuts.sort(key=lambda c: (c["start"], c["end"]))
    for prev, cur in zip(cuts, cuts[1:]):
        if cur["start"] < prev["end"]:
            raise ValueError("移除区间不能重叠")
        if cur["start"] - prev["end"] < MIN_GAP_SECONDS:
            raise ValueError(f"相邻移除区间之间至少保留 {MIN_GAP_SECONDS} 秒内容")

    kept: list[dict] = []
    cursor = 0
    for cut in cuts:
        if cut["start"] > cursor:
            kept.append({"start": cursor, "end": cut["start"]})
        cursor = max(cursor, cut["end"])
    if cursor < duration:
        kept.append({"start": cursor, "end": duration})

    kept_total = sum(seg["end"] - seg["start"] for seg in kept)
    if not kept or kept_total < MIN_SEGMENT_SECONDS:
        raise ValueError(f"移除后成片至少需要保留 {MIN_SEGMENT_SECONDS} 秒内容")
    return kept


class VideoTrimmerService:
    """Service for trimming video files using FFmpeg."""

    _processes: dict[int, asyncio.subprocess.Process] = {}
    _background_tasks: set = set()  # Track background tasks to prevent garbage collection

    @classmethod
    async def start_trimming(
        cls,
        video_id: int,
        start_time: int,
        end_time: int,
        extract_audio: bool,
        keep_original: bool,
        db: AsyncSession,
        mode: str = "keep",
        remove_segments: Optional[list] = None,
    ) -> VideoTrimTask:
        """
        Start a video trimming operation.

        Args:
            video_id: ID of the video to trim
            start_time: Start time in seconds (keep mode)
            end_time: End time in seconds (keep mode)
            extract_audio: Whether to extract audio from trimmed video
            keep_original: Whether to keep the original file
            db: Database session
            mode: 'keep' keeps [start_time, end_time]; 'remove' cuts the
                intervals in `remove_segments` and concatenates the rest
            remove_segments: list of {'start': s, 'end': e} intervals to cut out

        Returns:
            VideoTrimTask: The created trim task

        Raises:
            ValueError: If validation fails
        """
        # Check if video exists
        result = await db.execute(
            select(VideoFile).where(VideoFile.id == video_id)
        )
        video = result.scalar_one_or_none()
        if not video:
            raise ValueError("Video not found")

        # Validate media type: both recorded and uploaded videos can be trimmed
        if video.file_type != FileType.video:
            raise ValueError("Only video files can be trimmed")

        if mode not in ("keep", "remove"):
            raise ValueError("Unsupported trim mode")

        # Get absolute path to video file
        video_path = Path(video.file_path)
        if not video_path.is_absolute():
            video_path = settings.storage_path / video.file_path

        # Check if video file exists
        if not video_path.exists():
            raise ValueError(f"Video file not found: {video_path}")

        if mode == "keep":
            if start_time is None or end_time is None:
                raise ValueError("Start time and end time are required")
            start_time = int(start_time)
            end_time = int(end_time)
            # Validate times (existing behavior)
            if start_time < 0:
                raise ValueError("Start time must be non-negative")
            if end_time <= start_time:
                raise ValueError("End time must be greater than start time")
            if video.duration and end_time > video.duration:
                raise ValueError(f"End time exceeds video duration ({video.duration}s)")
            kept_segments = [{"start": start_time, "end": end_time}]
        else:
            # remove mode: need source duration to validate intervals & derive kept pieces
            source_duration = int(video.duration) if video.duration else 0
            if source_duration <= 0:
                info = await media_probe.probe(video_path)
                if not info.ok or not info.duration:
                    raise ValueError("无法获取视频时长，无法执行移除裁剪")
                source_duration = int(info.duration)
                video.duration = source_duration
            kept_segments = derive_keep_segments(source_duration, remove_segments)
            # start_time/end_time describe the overall source span for remove tasks
            start_time, end_time = 0, source_duration

        # Check if there's already a processing task
        result = await db.execute(
            select(VideoTrimTask).where(
                VideoTrimTask.video_id == video_id,
                VideoTrimTask.status == TrimStatus.processing
            )
        )
        if result.scalar_one_or_none():
            raise ValueError("Video trimming already in progress for this video")

        # Generate output filenames with timestamp
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        trimmed_filename = f"trimmed_{timestamp_str}_{video_id}.mp4"
        trimmed_path = settings.storage_path / trimmed_filename

        # Generate audio filename if needed
        audio_path = None
        if extract_audio:
            audio_dir = settings.storage_path / "audio"
            audio_dir.mkdir(parents=True, exist_ok=True)
            audio_filename = f"audio_{timestamp_str}_{video_id}.mp3"
            audio_path = audio_dir / audio_filename

        # Create trim task
        task = VideoTrimTask(
            video_id=video_id,
            status=TrimStatus.pending,
            mode=mode,
            start_time=start_time,
            end_time=end_time,
            segments_json=json.dumps(kept_segments, ensure_ascii=False),
            extract_audio=extract_audio,
            keep_original=keep_original,
            audio_bitrate="192k",  # Use 192k for trim extraction
            trimmed_video_path=str(trimmed_path),
            extracted_audio_path=str(audio_path) if audio_path else None
        )
        db.add(task)
        await db.commit()
        await db.refresh(task)

        # Start trimming in background
        bg_task = asyncio.create_task(
            cls._run_trim_workflow(task.id, str(video_path))
        )
        cls._background_tasks.add(bg_task)
        bg_task.add_done_callback(cls._background_tasks.discard)

        return task

    @classmethod
    async def _run_trim_workflow(cls, task_id: int, input_path: str):
        """
        Run the complete trim workflow: trim video, optionally extract audio, handle original file.

        Args:
            task_id: ID of the trim task
            input_path: Path to input video file
        """
        from app.database import async_session

        async with async_session() as db:
            result = await db.execute(
                select(VideoTrimTask).where(VideoTrimTask.id == task_id)
            )
            task = result.scalar_one()

            try:
                # Step 1: Trim video (single range for keep; segment concat for remove)
                if task.mode == "remove":
                    await cls._run_ffmpeg_trim_segments(
                        task_id,
                        input_path,
                        task.trimmed_video_path,
                        task.segments,
                    )
                else:
                    await cls._run_ffmpeg_trim(
                        task_id,
                        input_path,
                        task.trimmed_video_path,
                        task.start_time,
                        task.end_time
                    )

                # Check if trim succeeded
                await db.refresh(task)
                if task.status == TrimStatus.failed:
                    return

                # Verify the multi-segment output is actually playable before replacing
                if task.mode == "remove" and task.trimmed_video_path:
                    output = Path(task.trimmed_video_path)
                    if not output.exists() or output.stat().st_size == 0:
                        task.status = TrimStatus.failed
                        task.error_message = "Trimmed output file is missing or empty"
                        await db.commit()
                        return
                    info = await media_probe.probe(output)
                    if not info.ok or not info.duration:
                        task.status = TrimStatus.failed
                        task.error_message = (
                            f"Trimmed output is not playable: {info.error or 'ffprobe failed'}"
                        )[:500]
                        await db.commit()
                        return

                # Step 2: Extract audio if requested
                if task.extract_audio and task.extracted_audio_path:
                    await cls._extract_audio_from_trim(
                        task_id,
                        task.trimmed_video_path,
                        task.extracted_audio_path,
                        task.audio_bitrate
                    )

                # Check if extraction succeeded (if it was requested)
                await db.refresh(task)
                if task.status == TrimStatus.failed:
                    return

                # Step 3: Handle original file and update video record
                await cls._handle_original_file(task.video_id, task.keep_original, db)

                # Mark task as completed
                task.status = TrimStatus.completed
                task.completed_at = datetime.now()
                await db.commit()

            except Exception as e:
                task.status = TrimStatus.failed
                task.error_message = str(e)[:500]
                await db.commit()

    @classmethod
    async def _run_ffmpeg_trim(
        cls,
        task_id: int,
        input_path: str,
        output_path: str,
        start_time: int,
        end_time: int
    ):
        """
        Run FFmpeg to trim video (single keep range, copy, no re-encoding).

        Args:
            task_id: ID of the trim task
            input_path: Path to input video file
            output_path: Path for output trimmed video
            start_time: Start time in seconds
            end_time: End time in seconds
        """
        from app.database import async_session

        async with async_session() as db:
            result = await db.execute(
                select(VideoTrimTask).where(VideoTrimTask.id == task_id)
            )
            task = result.scalar_one()

            # FFmpeg command for video trimming (fast, no re-encoding)
            # -ss: start time
            # -to: end time
            # -i: input file
            # -c copy: copy codec (no re-encoding)
            # -avoid_negative_ts make_zero: handle timestamp issues
            # -f mp4: force MP4 format
            # -movflags +faststart: optimize for streaming
            cmd = [
                "ffmpeg", "-y",
                "-ss", str(start_time),
                "-to", str(end_time),
                "-i", input_path,
                "-c", "copy",
                "-avoid_negative_ts", "make_zero",
                "-f", "mp4",
                "-movflags", "+faststart",
                output_path
            ]

            try:
                process = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                cls._processes[task_id] = process

                # Update status to processing
                task.status = TrimStatus.processing
                await db.commit()

                # Wait for process to complete
                _, stderr = await process.communicate()

                if task_id in cls._processes:
                    del cls._processes[task_id]

                if process.returncode != 0:
                    task.status = TrimStatus.failed
                    error_msg = stderr.decode()[-500:] if stderr else "Unknown error"
                    task.error_message = f"FFmpeg trim failed: {error_msg}"
                    await db.commit()

            except Exception as e:
                if task_id in cls._processes:
                    del cls._processes[task_id]
                task.status = TrimStatus.failed
                task.error_message = f"Trim error: {str(e)[:500]}"
                await db.commit()

    @classmethod
    async def _run_ffmpeg_step(
        cls,
        task_id: int,
        cmd: list[str],
        cwd: Optional[str] = None,
    ) -> None:
        """Run one FFmpeg step, tracking the active process for cancellation."""
        kwargs = {
            "stdout": asyncio.subprocess.PIPE,
            "stderr": asyncio.subprocess.PIPE,
        }
        if cwd:
            kwargs["cwd"] = cwd
        process = await asyncio.create_subprocess_exec(*cmd, **kwargs)
        cls._processes[task_id] = process
        try:
            _, stderr = await process.communicate()
        finally:
            if cls._processes.get(task_id) is process:
                cls._processes.pop(task_id, None)
        if process.returncode != 0:
            tail = stderr.decode(errors="replace")[-500:] if stderr else "Unknown error"
            raise RuntimeError(tail.strip() or "ffmpeg exited with an error")

    @classmethod
    async def _trim_segments_media(
        cls,
        task_id: int,
        input_path: str,
        output_path: str,
        segments: list[dict],
        work_dir: Optional[Path] = None,
    ) -> None:
        """Extract each kept segment with `-c copy` and concatenate them.

        The media-only step (no DB) is separated so it can be tested directly with
        real ffmpeg. Segments are cut on keyframes, same accuracy as the existing
        single-range copy trim; the result is a standard faststart MP4.
        """
        if not segments:
            raise ValueError("No kept segments to render")

        created_dir = work_dir is None
        work = Path(work_dir) if work_dir else Path(
            settings.storage_path / "temp" / f"trim_{task_id}_{uuid.uuid4().hex[:8]}"
        )
        work = work.resolve()
        work.mkdir(parents=True, exist_ok=True)
        input_abs = str(Path(input_path).resolve())
        output_abs = str(Path(output_path).resolve())

        try:
            if len(segments) == 1:
                seg = segments[0]
                start, end = int(seg["start"]), int(seg["end"])
                if end <= start:
                    raise ValueError("Invalid kept segment")
                cmd = [
                    "ffmpeg", "-hide_banner", "-nostdin", "-y",
                    "-ss", str(start), "-to", str(end),
                    "-i", input_abs,
                    "-c", "copy",
                    "-avoid_negative_ts", "make_zero",
                    "-f", "mp4", "-movflags", "+faststart",
                    output_abs,
                ]
                await cls._run_ffmpeg_step(task_id, cmd)
                return

            part_names: list[str] = []
            for idx, seg in enumerate(segments):
                start, end = int(seg["start"]), int(seg["end"])
                if end <= start:
                    raise ValueError("Invalid kept segment")
                name = f"part_{idx:02d}.mp4"
                cmd = [
                    "ffmpeg", "-hide_banner", "-nostdin", "-y",
                    "-ss", str(start), "-to", str(end),
                    "-i", input_abs,
                    "-c", "copy",
                    "-avoid_negative_ts", "make_zero",
                    "-f", "mp4",
                    name,
                ]
                await cls._run_ffmpeg_step(task_id, cmd, cwd=str(work))
                part_path = work / name
                if not part_path.exists() or part_path.stat().st_size == 0:
                    raise RuntimeError(f"Segment {idx + 1} produced no output")
                part_names.append(name)

            list_path = work / "concat.txt"
            list_path.write_text(
                "\n".join(f"file '{name}'" for name in part_names) + "\n",
                encoding="utf-8",
            )
            concat_cmd = [
                "ffmpeg", "-hide_banner", "-nostdin", "-y",
                "-f", "concat", "-safe", "0", "-i", list_path.name,
                "-c", "copy",
                "-movflags", "+faststart",
                "-avoid_negative_ts", "make_zero",
                output_abs,
            ]
            await cls._run_ffmpeg_step(task_id, concat_cmd, cwd=str(work))

            if not Path(output_abs).exists() or Path(output_abs).stat().st_size == 0:
                raise RuntimeError("Concat produced no output")
        finally:
            if created_dir:
                shutil.rmtree(work, ignore_errors=True)

    @classmethod
    async def _run_ffmpeg_trim_segments(
        cls,
        task_id: int,
        input_path: str,
        output_path: str,
        segments: list[dict],
    ):
        """DB wrapper around `_trim_segments_media`: tracks status and cleans temp files."""
        from app.database import async_session

        async with async_session() as db:
            result = await db.execute(
                select(VideoTrimTask).where(VideoTrimTask.id == task_id)
            )
            task = result.scalar_one()
            work_dir = settings.storage_path / "temp" / f"trim_{task_id}_{uuid.uuid4().hex[:8]}"
            try:
                task.status = TrimStatus.processing
                task.error_message = None
                await db.commit()
                await cls._trim_segments_media(task_id, input_path, output_path, segments, work_dir)
            except Exception as e:
                await db.refresh(task)
                # Keep the cancellation message if the user cancelled the task.
                if not (task.status == TrimStatus.failed and task.error_message == "Task cancelled by user"):
                    task.status = TrimStatus.failed
                    task.error_message = f"FFmpeg trim failed: {str(e)[:450]}"
                await db.commit()
            finally:
                cls._processes.pop(task_id, None)
                shutil.rmtree(work_dir, ignore_errors=True)

    @classmethod
    async def _extract_audio_from_trim(
        cls,
        task_id: int,
        trimmed_video_path: str,
        audio_output_path: str,
        bitrate: str
    ):
        """
        Extract audio from trimmed video.

        Args:
            task_id: ID of the trim task
            trimmed_video_path: Path to trimmed video file
            audio_output_path: Path for output audio file
            bitrate: Audio bitrate (e.g., "192k")
        """
        from app.database import async_session

        async with async_session() as db:
            result = await db.execute(
                select(VideoTrimTask).where(VideoTrimTask.id == task_id)
            )
            task = result.scalar_one()

            # FFmpeg command for audio extraction
            cmd = [
                "ffmpeg", "-y",
                "-i", trimmed_video_path,
                "-vn",
                "-acodec", "libmp3lame",
                "-ab", bitrate,
                "-ar", "44100",
                "-ac", "2",
                audio_output_path
            ]

            try:
                process = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )

                # Wait for process to complete
                _, stderr = await process.communicate()

                if process.returncode != 0:
                    task.status = TrimStatus.failed
                    error_msg = stderr.decode()[-500:] if stderr else "Unknown error"
                    task.error_message = f"Audio extraction failed: {error_msg}"
                    await db.commit()

            except Exception as e:
                task.status = TrimStatus.failed
                task.error_message = f"Audio extraction error: {str(e)[:500]}"
                await db.commit()

    @classmethod
    async def _handle_original_file(
        cls,
        video_id: int,
        keep_original: bool,
        db: AsyncSession
    ):
        """
        Handle original file based on keep_original flag and update video record.

        Args:
            video_id: ID of the video
            keep_original: Whether to keep the original file
            db: Database session
        """
        result = await db.execute(
            select(VideoFile).where(VideoFile.id == video_id)
        )
        video = result.scalar_one()

        # Get the latest completed trim task
        result = await db.execute(
            select(VideoTrimTask)
            .where(
                VideoTrimTask.video_id == video_id,
                VideoTrimTask.status == TrimStatus.processing
            )
            .order_by(VideoTrimTask.created_at.desc())
        )
        task = result.scalar_one_or_none()

        if not task or not task.trimmed_video_path:
            return

        # Get absolute paths
        original_path = Path(video.file_path)
        if not original_path.is_absolute():
            original_path = settings.storage_path / video.file_path

        trimmed_path = Path(task.trimmed_video_path)

        # Delete original file if keep_original is False
        if not keep_original and original_path.exists():
            try:
                os.remove(original_path)
            except Exception:
                pass  # Ignore deletion errors

        # Update video record to point to trimmed version
        # Store relative path
        video.file_path = str(trimmed_path.relative_to(settings.storage_path))

        # Reset video status to pending for re-approval
        video.status = VideoStatus.pending
        video.reviewed_at = None
        video.reviewed_by = None

        # Prefer the real probed duration (copy cuts align to keyframes, so the
        # actual output can differ slightly from the planned segment sum).
        segments = task.segments or []
        duration = int(round(sum(seg["end"] - seg["start"] for seg in segments)))
        try:
            info = await media_probe.probe(trimmed_path)
            if info.ok and info.duration:
                duration = int(round(info.duration))
        except Exception:
            pass
        video.duration = duration

        await db.commit()

    @classmethod
    async def get_task(cls, video_id: int, db: AsyncSession) -> Optional[VideoTrimTask]:
        """
        Get the latest trim task for a video.

        Args:
            video_id: ID of the video
            db: Database session

        Returns:
            VideoTrimTask or None
        """
        result = await db.execute(
            select(VideoTrimTask)
            .where(VideoTrimTask.video_id == video_id)
            .order_by(VideoTrimTask.created_at.desc())
        )
        return result.scalar_one_or_none()

    @classmethod
    async def get_task_by_id(cls, task_id: int, db: AsyncSession) -> Optional[VideoTrimTask]:
        """
        Get a specific trim task by ID.

        Args:
            task_id: ID of the task
            db: Database session

        Returns:
            VideoTrimTask or None
        """
        result = await db.execute(
            select(VideoTrimTask).where(VideoTrimTask.id == task_id)
        )
        return result.scalar_one_or_none()

    @classmethod
    async def cancel_task(cls, task_id: int, db: AsyncSession) -> bool:
        """
        Cancel an ongoing trim task.

        Args:
            task_id: ID of the task to cancel
            db: Database session

        Returns:
            bool: True if task was cancelled, False otherwise
        """
        result = await db.execute(
            select(VideoTrimTask).where(VideoTrimTask.id == task_id)
        )
        task = result.scalar_one_or_none()

        if not task or task.status != TrimStatus.processing:
            return False

        # Terminate FFmpeg process if running
        if task_id in cls._processes:
            process = cls._processes[task_id]
            try:
                process.terminate()
                await asyncio.wait_for(process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                process.kill()
            finally:
                del cls._processes[task_id]

        # Update task status
        task.status = TrimStatus.failed
        task.error_message = "Task cancelled by user"
        task.completed_at = datetime.now()
        await db.commit()

        return True
