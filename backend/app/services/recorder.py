import asyncio
import logging
import os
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

# FFmpeg exit code 255 is ambiguous: it is both a graceful SIGTERM exit and the process
# status of "Task finished with error code: -1". Use stderr markers to tell them apart.
MUX_ERROR_MARKERS = (
    "Conversion failed",
    "Error muxing",
    "Task finished with error code",
    "Error submitting a packet",
)


class RecorderService:
    _processes: dict[int, asyncio.subprocess.Process] = {}
    _tasks: dict[int, asyncio.Task] = {}
    _watchers: dict[int, asyncio.Task] = {}
    _progress_drains: dict[int, asyncio.Task] = {}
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

        # Two recordings started in the same second must never overwrite each other.
        if file_path.exists():
            file_path = settings.storage_path / f"record_{timestamp}_{task.id}.mp4"
            task.file_path = str(file_path)
            await db.commit()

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
        -bsf:a aac_adtstoasc is required for ADTS AAC carried by HLS/TS (and some RTMP
        streams); it is a no-op when the input already carries an ASC.
        """
        cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "info"]

        if settings.record_io_timeout_us > 0:
            # End a dead-but-open upstream connection instead of idling forever.
            cmd += ["-rw_timeout", str(settings.record_io_timeout_us)]

        cmd += ["-i", url, "-bsf:a", "aac_adtstoasc", "-c", "copy", "-f", "mp4"]

        if settings.record_fragmented_mp4:
            # `delay_moov` waits until the first fragment before writing moov. With only
            # `empty_moov`, moov is written before `aac_adtstoasc` has produced the AAC
            # AudioSpecificConfig, so the mp4a/esds box lacks tag 0x05. FFmpeg/ffprobe
            # tolerate that (profile=-1), but nginx-vod-module rejects the file with
            # VOD_BAD_DATA ("no extra data was parsed for track") and every /vod/ URL 404s.
            cmd += ["-movflags", "+frag_keyframe+empty_moov+default_base_moof+delay_moov"]
            if settings.record_fragment_duration_us > 0:
                cmd += [
                    "-frag_duration", str(settings.record_fragment_duration_us),
                    "-min_frag_duration", str(settings.record_fragment_duration_us // 2),
                ]
        else:
            # Legacy mode: moov is written only when FFmpeg exits, so an interruption
            # before that point leaves an unplayable file (requires untrunc to repair).
            cmd += ["-movflags", "+faststart"]

        cmd += ["-progress", "pipe:1", str(output_path)]
        return cmd

    @classmethod
    def _log_path(cls, task_id: int) -> Path:
        return settings.record_log_dir / f"record_{task_id}.log"

    @classmethod
    def _parse_progress_time(cls, line: str) -> Optional[int]:
        """Return microseconds from an 'out_time_us=<int>' progress line."""
        line = line.strip()
        if not line.startswith("out_time_us="):
            return None
        try:
            return int(line.split("=", 1)[1])
        except ValueError:
            return None

    @classmethod
    async def _drain_progress(cls, stream, state: dict) -> None:
        """Consume FFmpeg -progress output so the pipe never blocks FFmpeg."""
        loop = asyncio.get_running_loop()
        try:
            while True:
                line = await stream.readline()
                if not line:
                    return
                value = cls._parse_progress_time(line.decode(errors="replace"))
                if value is not None and value > state["last_time_us"]:
                    state["last_time_us"] = value
                    state["last_advance"] = loop.time()
        except (OSError, ValueError, asyncio.CancelledError):
            return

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
    async def _watch_progress(
        cls, task_id: int, output_path: Path, process: asyncio.subprocess.Process, state: Optional[dict] = None
    ):
        """Stop a recording whose output stopped advancing (upstream died without closing).

        Both FFmpeg's `out_time_us` progress and output file growth count as progress, so a
        fragment boundary does not cause a false positive while a silently dead upstream
        still ends within `record_idle_timeout` seconds.
        """
        timeout = settings.record_idle_timeout
        interval = max(settings.record_idle_check_interval, 1)
        if timeout <= 0:
            return

        loop = asyncio.get_running_loop()
        if state is None:
            state = {"last_time_us": -1, "last_advance": loop.time()}
        last_size = -1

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
                state["last_advance"] = loop.time()
                continue
            if loop.time() - state["last_advance"] < timeout:
                continue

            logger.warning(
                "record task %s: no progress for %ss, stopping (upstream ended?)",
                task_id, timeout,
            )
            cls._idle_stop.add(task_id)
            try:
                process.terminate()
            except ProcessLookupError:
                pass
            return

    @classmethod
    def _classify_exit(cls, task_id: int, returncode: int, stderr_tail: str) -> tuple[TaskStatus, Optional[str]]:
        """Distinguish a graceful stop from an FFmpeg error that also exits with 255."""
        has_mux_error = any(marker in stderr_tail for marker in MUX_ERROR_MARKERS)
        was_stopped = task_id in cls._stopping or task_id in cls._idle_stop
        if task_id in cls._forced_kill:
            return TaskStatus.failed, "FFmpeg killed by signal 9 (graceful stop timed out)"
        if has_mux_error:
            return TaskStatus.failed, stderr_tail[-500:] or "FFmpeg muxing error"
        if returncode == 0:
            return TaskStatus.completed, None
        if was_stopped:
            # FFmpeg's exit code on SIGTERM varies by platform (0/1/255); with no
            # muxing error this is a graceful stop, not a failure.
            return TaskStatus.interrupted, None
        if returncode < 0:
            return TaskStatus.failed, f"FFmpeg killed by signal {-returncode}"
        return TaskStatus.failed, stderr_tail[-500:] or f"FFmpeg exit code {returncode}"

    @classmethod
    def _append_note(cls, message: Optional[str], note: str) -> str:
        return f"{message}; {note}" if message else note

    @classmethod
    async def _remux_recording(cls, task_id: int, raw_path: Path) -> tuple[bool, Path, str]:
        """Remux a fragmented MP4 into a standard moov-at-front MP4 in place.

        The raw file is only replaced after the temp output passes ffprobe (and optional
        full-decode check), so a failed remux leaves the playable raw file untouched.
        """
        tmp_path = raw_path.with_name(f"{raw_path.stem}_{task_id}.tmp.mp4")
        if tmp_path.exists():
            tmp_path.unlink()

        cmd = [
            "ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
            "-i", str(raw_path), "-c", "copy", "-movflags", "+faststart", str(tmp_path),
        ]
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
            )
        except OSError as exc:
            return False, raw_path, f"cannot run ffmpeg: {exc}"

        try:
            _, stderr = await asyncio.wait_for(
                process.communicate(), timeout=settings.record_remux_timeout
            )
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            tmp_path.unlink(missing_ok=True)
            return False, raw_path, f"remux timed out after {settings.record_remux_timeout}s"

        if process.returncode != 0:
            lines = [line.strip() for line in stderr.decode(errors="replace").splitlines() if line.strip()]
            tmp_path.unlink(missing_ok=True)
            return False, raw_path, lines[-1] if lines else f"ffmpeg exit code {process.returncode}"
        if not tmp_path.exists() or tmp_path.stat().st_size == 0:
            return False, raw_path, "remux produced no output"

        info = await media_probe.probe(tmp_path)
        if not info.ok:
            tmp_path.unlink(missing_ok=True)
            return False, raw_path, f"remuxed file is not playable ({info.error})"
        if settings.record_decode_check:
            decode_ok, detail = await media_probe.decode_verified(tmp_path)
            if decode_ok is False:
                tmp_path.unlink(missing_ok=True)
                return False, raw_path, f"remuxed file failed decode check ({detail})"

        try:
            os.replace(tmp_path, raw_path)
        except OSError as exc:
            tmp_path.unlink(missing_ok=True)
            return False, raw_path, f"cannot replace raw file: {exc}"
        return True, raw_path, "remuxed to standard faststart MP4"

    @classmethod
    async def _run_ffmpeg(cls, task_id: int, url: str, output_path: Path):
        from app.database import async_session

        async with async_session() as db:
            result = await db.execute(select(RecordTask).where(RecordTask.id == task_id))
            task = result.scalar_one()

            cmd = cls._build_command(url, output_path)
            log_path = cls._log_path(task_id)
            log_file = None
            progress_state = {
                "last_time_us": -1,
                "last_advance": asyncio.get_running_loop().time(),
            }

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
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                cls._processes[task_id] = process
                cls._progress_drains[task_id] = asyncio.create_task(
                    cls._drain_progress(process.stdout, progress_state)
                )
                cls._watchers[task_id] = asyncio.create_task(
                    cls._watch_progress(task_id, output_path, process, progress_state)
                )

                task.status = TaskStatus.recording
                task.started_at = datetime.now()
                await db.commit()

                stderr_tail = await cls._drain_stderr(process, log_file)
                cls._processes.pop(task_id, None)
                cls._cancel_watcher(task_id)

                task.status, task.error_message = cls._classify_exit(
                    task_id, process.returncode, stderr_tail
                )

                for marker, note in (
                    (cls._forced_kill, None),
                    (cls._idle_stop, f"stopped automatically after {settings.record_idle_timeout}s without "
                                     "new data (upstream ended or stalled)"),
                ):
                    if task_id in marker:
                        marker.discard(task_id)
                        if note:
                            task.error_message = cls._append_note(task.error_message, note)

                task.ended_at = datetime.now()

                if output_path.exists() and output_path.stat().st_size > 0:
                    final_path = output_path
                    if (
                        settings.record_remux_enabled
                        and settings.record_fragmented_mp4
                        and media_probe.has_index(output_path)
                    ):
                        ok, path, detail = await cls._remux_recording(task_id, output_path)
                        final_path = path
                        if ok:
                            task.error_message = cls._append_note(task.error_message, detail)
                        else:
                            logger.warning("record task %s remux failed: %s", task_id, detail)
                            task.error_message = cls._append_note(
                                task.error_message, f"remux failed ({detail}); kept fragmented file"
                            )

                    info = await media_probe.probe(final_path)
                    task.file_size = final_path.stat().st_size
                    task.duration = info.duration

                    decode_ok = None
                    decode_detail = None
                    if info.ok and settings.record_decode_check:
                        decode_ok, decode_detail = await media_probe.decode_verified(final_path)
                        if decode_ok is None:
                            task.error_message = cls._append_note(
                                task.error_message, f"decode check incomplete ({decode_detail})"
                            )

                    if not info.ok or decode_ok is False:
                        # Never register an unplayable file as a video; keep it on disk so
                        # that it can be repaired (see app/services/repair_service.py).
                        reason = info.error or decode_detail or "unknown error"
                        task.error_message = cls._append_note(
                            task.error_message, f"output file is not playable ({reason}) - repair required"
                        )
                        logger.error("record task %s produced an unplayable file: %s", task_id, reason)
                        task.status = TaskStatus.failed
                    else:
                        # A graceful stop (user stop / idle watchdog) may exit with 255 even
                        # though the final remuxed MP4 is complete and playable. Promote the
                        # provisional 'interrupted' status once the file passes validation.
                        if task.status == TaskStatus.interrupted:
                            task.status = TaskStatus.completed
                        await cls._register_video(db, task, final_path)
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
                cls._forced_kill.discard(task_id)
                cls._idle_stop.discard(task_id)
                cls._tasks.pop(task_id, None)

    @classmethod
    def _cancel_watcher(cls, task_id: int) -> None:
        for registry in (cls._watchers, cls._progress_drains):
            watcher = registry.pop(task_id, None)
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

        # Let the recorder tasks persist their final status and finish remuxing.
        pending = [task for task in cls._tasks.values() if not task.done()]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
