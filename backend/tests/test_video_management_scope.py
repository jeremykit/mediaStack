"""视频管理/录制管理数据域隔离与上传视频裁剪测试。"""
import asyncio
import types
from pathlib import Path

from app.api.videos import list_videos
from app.models.video import FileType, SourceType
from app.services.video_trimmer import VideoTrimmerService


class _CaptureSession:
    """Capture SQL statements issued by an endpoint without touching a real DB."""

    def __init__(self):
        self.statements = []

    def add(self, obj):
        pass

    async def commit(self):
        pass

    async def refresh(self, obj):
        pass

    async def execute(self, stmt):
        self.statements.append(str(stmt.compile(compile_kwargs={"literal_binds": True})))
        return types.SimpleNamespace(
            scalar=lambda: 0,
            scalars=lambda: types.SimpleNamespace(all=lambda: []),
            scalar_one_or_none=lambda: None,
        )


def test_list_videos_filters_by_source_type_in_query_and_count():
    db = _CaptureSession()
    asyncio.run(list_videos(source_type=SourceType.uploaded, db=db, current_user=object()))

    filtered = [s for s in db.statements if "source_type" in s]
    assert len(filtered) == 2, "both data query and count query must apply the filter"
    assert all("uploaded" in s for s in filtered)

    db_all = _CaptureSession()
    asyncio.run(list_videos(source_type=None, db=db_all, current_user=object()))
    assert not any("source_type" in s for s in db_all.statements)


def _fake_video(source_type, file_type, path):
    return types.SimpleNamespace(
        id=1,
        source_type=source_type,
        file_type=file_type,
        duration=10,
        file_path=str(path),
    )


def test_trimming_allows_uploaded_video_and_rejects_audio(tmp_path, monkeypatch):
    source = tmp_path / "upload.mp4"
    source.write_bytes(b"fake mp4")
    db = _CaptureSession()
    db.execute = _fake_execute(_fake_video(SourceType.uploaded, FileType.video, source), db)

    created = []
    monkeypatch.setattr(
        asyncio,
        "create_task",
        lambda coro: (coro.close(), created.append(True))[1] and None,
    )

    task = asyncio.run(
        VideoTrimmerService.start_trimming(
            video_id=1,
            start_time=1,
            end_time=5,
            extract_audio=False,
            keep_original=True,
            db=db,
        )
    )
    assert task.video_id == 1
    assert len(created) == 1

    db_audio = _CaptureSession()
    db_audio.execute = _fake_execute(_fake_video(SourceType.uploaded, FileType.audio, source), db_audio)
    try:
        asyncio.run(
            VideoTrimmerService.start_trimming(
                video_id=1, start_time=1, end_time=5,
                extract_audio=False, keep_original=True, db=db_audio,
            )
        )
    except ValueError as e:
        assert "Only video files" in str(e)
    else:
        raise AssertionError("audio files must not be trimmed")


def _fake_execute(video, db):
    async def execute(stmt):
        text = str(stmt)
        if "FROM video_files" in text or "video_files." in text:
            return types.SimpleNamespace(scalar_one_or_none=lambda: video)
        return await db.__class__.execute(db, stmt)
    return execute
