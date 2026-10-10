import asyncio
import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.config import settings
from app.models import LiveSource, RecordTask, VideoFile, TaskStatus
from app.services import media_probe

logger = logging.getLogger(__name__)

# Bytes of FFmpeg stderr kept in memory for the task error message (full log goes to file).
STDERR_TAIL_BYTES = 8192


class RecorderService:
    _processes: dict[int, asyncio.subprocess.Process] = {}
    _tasks: dict[int, asyncio.Task] = {}
    _watchers: dict[int, asyncio.Task] = {}
    _stopping: set[int] = set()
    _forced_kill: set[int] = set()
    _idle_stop: set[int] = set()

    @classmethod
    async def start_recording(cls, source_id: int, db: AsyncSession) -> RecordTask:
        result = await db.execute(
            select(RecordTask).where(
                RecordTask.source_id == source_id,
                RecordTask.status == TaskStatus.recording
            )
        )
        if result.scalar_one_or_none():
            raise ValueError("Source is already being recorded")

        result = await db.execute(select(LiveSource).where(LiveSource.id == source_id))
        source = result.scalar_one_or_none()
        if not source:
            raise ValueError("Source not found")

        cls.ensure_free_space()

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"record_{timestamp}.mp4"
        file_path = settings.storage_path / filename

        task = RecordTask(
            source_id=source_id,
            status=TaskStatus.pending,
            file_path=str(file_path)
        )
        db.add(task)
        await db.commit()
        await db.refresh(task)

        cls._tasks[task.id] = asyncio.create_task(cls._run_ffmpeg(task.id, source.url, file_path))
        return task

    @classmethod
    def ensure_free_space(cls) -> None:
        """Refuse to start a recording when the storage volume is nearly full."""
        if settings.record_min_free_mb <= 0:
            return
        try:
            usage = shutil.disk_usage(settings.storage_path)
        except OSError as exc:
            logger.warning("cannot check free space of %s: %s", settings.storage_path, exc)
            return
        free_mb = usage.free // (1024 * 1024)
        if free_mb < settings.record_min_free_mb:
            raise ValueError(
                f"Not enough free disk space to start a recording "
                f"({free_mb} MB available, {settings.record_min_free_mb} MB required)"
            )

    @classmethod
    def _build_command(cls, url: str, output_path: Path) -> list[str]:
        """Build the FFmpeg command for one recording task.

        Fragmented MP4 (the default) has no finalize step: the moov index is written up
        front and every fragment carries its own index, so a recording that gets killed
        is still playable - losing at most the last fragment.
        """
        cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "info"]

        if settings.record_io_timeout_us > 0:
            # End a dead-but-open upstream connection instead of idling forever.
            cmd += ["-rw_timeout", str(settings.record_io_timeout_us)]

        cmd += ["-i", url, "-c", "copy", "-f", "mp4"]

        if settings.record_fragmented_mp4:
            cmd += ["-movflags", "+frag_keyframe+empty_moov+default_base_moof"]
            if settings.record_fragment_duration_us > 0:
                cmd += [
                    "-frag_duration", str(settings.record_fragment_duration_us),
                    "-min_frag_duration", str(settings.record_fragment_duration_us // 2),
                ]
        else:
            # Legacy mode: moov is written only when FFmpeg exits, so an interruption
            # before that point leaves an unplayable file (requires untrunc to repair).
            cmd += ["-movflags", "+faststart"]

        cmd.append(str(output_path))
        return cmd

    @classmethod
    def _log_path(cls, task_id: int) -> Path:
        return settings.record_log_dir / f"record_{task_id}.log"

    @classmethod
    async def _drain_stderr(cls, process: asyncio.subprocess.Process, log_file) -> str:
        """Stream FFmpeg stderr into the task log, returning the tail for the error message."""
        tail = bytearray()
        while True:
            chunk = await process.stderr.read(65536)
            if not chunk:
                break
            # FFmpeg progress lines end with \r; normalise them for a readable log file.
            log_file.write(chunk.replace(b"\r", b"\n"))
            tail += chunk
            if len(tail) > STDERR_TAIL_BYTES:
                del tail[:-STDERR_TAIL_BYTES]
        await process.wait()
        return tail.decode(errors="replace")

    @classmethod
    async def _watch_progress(cls, task_id: int, output_path: Path, process: asyncio.subprocess.Process):
        """Stop a recording whose output stopped growing (upstream died without closing).

        Without this the FFmpeg process can sit on an open connection forever, recording
        nothing until somebody stops it - which is how the 2026-10-10 incident ended up
        with a file that had no index.
        """
        timeout = settings.record_idle_timeout
        interval = max(settings.record_idle_check_interval, 1)
        if timeout <= 0:
            return

        last_size = -1
        idle_seconds = 0
        while True:
            await asyncio.sleep(interval)
            if process.returncode is not None:
                return
            try:
                size = output_path.stat().st_size
            except OSError:
                size = 0
            if size > last_size:
                last_size = size
                idle_seconds = 0
                continue
            idle_seconds += interval
            if idle_seconds >= timeout:
                logger.warning(
                    "record task %s: no new data for %ss, stopping (upstream ended?)",
                    task_id, idle_seconds,
                )
                cls._idle_stop.add(task_id)
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
                return

    @classmethod
    async def _run_ffmpeg(cls, task_id: int, url: str, output_path: Path):
        from app.database import async_session

        async with async_session() as db:
            result = await db.execute(select(RecordTask).where(RecordTask.id == task_id))
            task = result.scalar_one()

            cmd = cls._build_command(url, output_path)
            log_path = cls._log_path(task_id)
            log_file = None

            try:
                log_path.parent.mkdir(parents=True, exist_ok=True)
                log_file = open(log_path, "wb", buffering=0)
                header = (
                    f"# {datetime.now().isoformat(timespec='seconds')} record task {task_id}\n"
                    f"# cmd: {' '.join(cmd)}\n"
                )
                log_file.write(header.encode())

                process = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.PIPE
                )
                cls._processes[task_id] = process
                cls._watchers[task_id] = asyncio.create_task(
                    cls._watch_progress(task_id, output_path, process)
                )

                task.status = TaskStatus.recording
                task.started_at = datetime.now()
                await db.commit()

                stderr_tail = await cls._drain_stderr(process, log_file)
                cls._processes.pop(task_id, None)
                cls._cancel_watcher(task_id)

                returncode = process.returncode
                if returncode == 0:
                    task.status = TaskStatus.completed
                elif returncode == 255:
                    task.status = TaskStatus.interrupted
                else:
                    task.status = TaskStatus.failed
                    if returncode < 0:
                        task.error_message = f"FFmpeg killed by signal {-returncode}"
                    else:
                        task.error_message = stderr_tail[-500:] or f"FFmpeg exit code {returncode}"

                for marker, note in (
                    (cls._forced_kill, f"graceful stop timed out after {settings.record_stop_timeout}s and "
                                       "SIGKILL was sent; the recording may be missing its index"),
                    (cls._idle_stop, f"stopped automatically after {settings.record_idle_timeout}s without "
                                     "new data (upstream ended or stalled)"),
                ):
                    if task_id in marker:
                        marker.discard(task_id)
                        task.error_message = f"{task.error_message} ({note})" if task.error_message else note

                task.ended_at = datetime.now()

                if output_path.exists():
                    info = await media_probe.probe(output_path)
                    task.file_size = output_path.stat().st_size
                    task.duration = info.duration

                    if not info.ok:
                        # Never register an unplayable file as a video; keep it on disk so
                        # that it can be repaired (see app/services/repair_service.py).
                        task.error_message = (
                            f"{task.error_message}; output file is not playable ({info.error}) - repair required"
                            if task.error_message
                            else f"output file is not playable ({info.error}) - repair required"
                        )
                        logger.error("record task %s produced an unplayable file: %s", task_id, info.error)
                    else:
                        await cls._register_video(db, task, output_path)
                else:
                    task.error_message = task.error_message or "no output file was produced"

                await db.commit()

            except Exception as e:
                cls._processes.pop(task_id, None)
                task.status = TaskStatus.failed
                task.error_message = str(e)
                task.ended_at = datetime.now()
                await db.commit()
                logger.exception("record task %s failed with an unexpected error", task_id)

            finally:
                cls._cancel_watcher(task_id)
                if log_file:
                    log_file.close()
                cls._stopping.discard(task_id)
                cls._tasks.pop(task_id, None)

    @classmethod
    def _cancel_watcher(cls, task_id: int) -> None:
        watcher = cls._watchers.pop(task_id, None)
        if watcher and not watcher.done():
            watcher.cancel()

    @classmethod
    async def _register_video(cls, db: AsyncSession, task: RecordTask, output_path: Path) -> None:
        """Create the VideoFile row for a recording whose file passed the ffprobe check."""
        # Get category from source or use default
        source_result = await db.execute(select(LiveSource).where(LiveSource.id == task.source_id))
        source = source_result.scalar_one()

        category_id = source.category_id
        if category_id is None:
            from app.models.category import Category
            default_result = await db.execute(select(Category).where(Category.name == "未分类"))
            default_category = default_result.scalar_one()
            category_id = default_category.id

        video = VideoFile(
            task_id=task.id,
            title=output_path.stem,
            file_path=str(output_path),
            file_size=task.file_size,
            duration=task.duration,
            category_id=category_id
        )
        db.add(video)

    @classmethod
    async def stop_recording(cls, task_id: int, db: AsyncSession) -> RecordTask:
        """Ask FFmpeg to finish gracefully.

        FFmpeg flushes the stream and writes the trailer on SIGTERM, which can take a
        while for long recordings, so the wait happens in the background and the process
        is only SIGKILLed when it exceeds record_stop_timeout.
        """
        result = await db.execute(select(RecordTask).where(RecordTask.id == task_id))
        task = result.scalar_one_or_none()
        if not task:
            raise ValueError("Task not found")
        if task.status != TaskStatus.recording:
            raise ValueError("Task is not recording")

        process = cls._processes.get(task_id)
        if not process:
            logger.warning("record task %s has no running process to stop", task_id)
            return task

        if task_id in cls._stopping:
            return task
        cls._stopping.add(task_id)

        try:
            process.terminate()
        except ProcessLookupError:
            pass  # Process already exited

        asyncio.create_task(cls._finalize_stop(task_id, process))
        return task

    @classmethod
    async def _finalize_stop(cls, task_id: int, process: asyncio.subprocess.Process) -> None:
        try:
            await asyncio.wait_for(process.wait(), timeout=settings.record_stop_timeout)
        except asyncio.TimeoutError:
            logger.warning(
                "record task %s did not finalize within %ss, sending SIGKILL",
                task_id, settings.record_stop_timeout
            )
            cls._forced_kill.add(task_id)
            process.kill()
            await process.wait()
        except ProcessLookupError:
            pass

    @classmethod
    async def shutdown_all(cls) -> None:
        """Finalize every running recording before the application exits.

        Called from the FastAPI lifespan shutdown so that a deploy / container restart
        cannot kill FFmpeg in the middle of the trailer write.
        """
        running = dict(cls._processes)
        if not running:
            return

        timeout = settings.record_stop_timeout
        logger.info("stopping %d running recording(s) gracefully (timeout=%ss)", len(running), timeout)

        for task_id, process in running.items():
            cls._stopping.add(task_id)
            try:
                process.terminate()
            except ProcessLookupError:
                pass

        for task_id, process in running.items():
            try:
                await asyncio.wait_for(process.wait(), timeout=timeout)
            except asyncio.TimeoutError:
                logger.warning(
                    "record task %s did not finalize within %ss, sending SIGKILL", task_id, timeout
                )
                cls._forced_kill.add(task_id)
                process.kill()
                await process.wait()
            except ProcessLookupError:
                pass

        # Let the recorder tasks persist their final status before the loop closes.
        pending = [task for task in cls._tasks.values() if not task.done()]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)