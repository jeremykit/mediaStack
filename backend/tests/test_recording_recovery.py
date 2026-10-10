"""媒体索引探测与启动对账测试（P1：识别/隔离不能播放的录制文件）。

需要本机或容器内有 ffmpeg/ffprobe；没有时整个模块跳过。
"""
import asyncio
import shutil
import subprocess

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.models import LiveSource, RecordTask, TaskStatus, VideoFile, VideoStatus
from app.services import media_probe
from app.services.reconciler import reconcile_recordings

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")

pytestmark = pytest.mark.skipif(
    not (FFMPEG and FFPROBE), reason="ffmpeg/ffprobe not installed"
)


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    """Small recordings covering every index layout we care about."""
    tmp = tmp_path_factory.mktemp("media")
    source = tmp / "source.mp4"        # moov at the end
    faststart = tmp / "faststart.mp4"  # moov at the front
    fragmented = tmp / "fragmented.mp4"
    broken = tmp / "broken.mp4"        # cut short: index is gone

    encode = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
              "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10", "-t", "2",
              "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    subprocess.run([*encode, str(source)], check=True)
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
                    "-c", "copy", "-movflags", "+faststart", str(faststart)], check=True)
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
                    "-c", "copy", "-f", "mp4",
                    "-movflags", "+frag_keyframe+empty_moov+default_base_moof",
                    str(fragmented)], check=True)

    payload = source.read_bytes()
    broken.write_bytes(payload[: len(payload) // 2])
    return {"faststart": faststart, "fragmented": fragmented, "broken": broken}


def test_has_index_accepts_complete_recordings(samples):
    assert media_probe.has_index(samples["faststart"]) is True
    assert media_probe.has_index(samples["fragmented"]) is True


def test_has_index_rejects_files_without_an_index(samples):
    assert media_probe.has_index(samples["broken"]) is False
    assert media_probe.has_index(samples["broken"].parent / "missing.mp4") is False


def test_probe_reports_playable_media(samples):
    info = asyncio.run(media_probe.probe(samples["fragmented"]))
    assert info.ok is True
    assert info.has_video is True
    assert info.duration


def test_probe_reports_missing_index(samples):
    info = asyncio.run(media_probe.probe(samples["broken"]))
    assert info.ok is False
    assert info.duration is None
    assert info.error


def test_probe_reports_missing_file(samples):
    info = asyncio.run(media_probe.probe(samples["broken"].parent / "missing.mp4"))
    assert info.ok is False
    assert info.error == "file not found"


async def _reconcile(tmp_path, file_path) -> dict:
    """Run reconcile_recordings against an in-memory database with one stale task."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as db:
        source = LiveSource(name="test", protocol="rtmp", url="rtmp://example.com/live")
        db.add(source)
        await db.commit()
        await db.refresh(source)

        task = RecordTask(source_id=source.id, status=TaskStatus.recording, file_path=str(file_path))
        db.add(task)
        await db.commit()
        await db.refresh(task)

        video = VideoFile(task_id=task.id, title="recording", file_path=str(file_path),
                          duration=120, status=VideoStatus.pending)
        db.add(video)
        await db.commit()
        await db.refresh(video)

        summary = await reconcile_recordings(db)

        await db.refresh(task)
        await db.refresh(video)
        result = {
            "summary": summary,
            "task_status": task.status,
            "error_message": task.error_message or "",
            "video_status": video.status,
        }

    await engine.dispose()
    return result


def test_reconcile_flags_unplayable_recording(samples, tmp_path):
    result = asyncio.run(_reconcile(tmp_path, samples["broken"]))

    assert result["summary"] == {"stale": 1, "damaged": 1}
    assert result["task_status"] == TaskStatus.interrupted
    assert "not playable" in result["error_message"]
    assert result["video_status"] == VideoStatus.offline, "damaged video must leave the catalogue"


def test_reconcile_keeps_playable_recording_available(samples, tmp_path):
    result = asyncio.run(_reconcile(tmp_path, samples["fragmented"]))

    assert result["summary"] == {"stale": 1, "damaged": 0}
    assert result["task_status"] == TaskStatus.interrupted
    assert "playable" in result["error_message"]
    assert result["video_status"] == VideoStatus.pending