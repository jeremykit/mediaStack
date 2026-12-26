"""发布与批量发布时相对存储路径的解析测试。

上传文件在数据库中保存相对 storage_path 的路径；发布前必须解析成实际文件路径，
否则 ffprobe 会在后端工作目录下找不到文件并报 "file not found"。
"""
import asyncio
import types

from app.api import videos as videos_api
from app.config import settings
from app.services.media_probe import MediaInfo, resolve_storage_path


def test_resolve_storage_path_handles_absolute_and_relative():
    assert resolve_storage_path(None) is None
    assert resolve_storage_path("") is None

    relative = resolve_storage_path("upload_20261226_abcd1234.mp4")
    assert relative == settings.storage_path / "upload_20261226_abcd1234.mp4"

    absolute = settings.storage_path / "record_20261226.mp4"
    assert resolve_storage_path(str(absolute)) == absolute


class _FakeResult:
    def __init__(self, row=None, rows=None):
        self._row = row
        self._rows = rows or []

    def scalar_one_or_none(self):
        return self._row

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _FakeDB:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows

    async def execute(self, stmt):
        if self.rows is not None:
            return _FakeResult(rows=self.rows)
        return _FakeResult(row=self.row)

    async def commit(self):
        pass


def test_publish_video_resolves_relative_file_path(monkeypatch):
    captured = []
    video = types.SimpleNamespace(
        id=1, file_path="upload_20261226_abcd1234.mp4",
        status="pending", duration=10, reviewed_at=None, reviewed_by=None,
    )

    async def fake_probe(path):
        captured.append(path)
        return MediaInfo(ok=True, duration=12, has_video=True, has_audio=True)

    monkeypatch.setattr(videos_api.media_probe, "probe", fake_probe)
    response = asyncio.run(
        videos_api.publish_video(1, db=_FakeDB(row=video), current_user=types.SimpleNamespace(id=1))
    )

    assert captured == [settings.storage_path / "upload_20261226_abcd1234.mp4"]
    assert video.status == "published"
    assert video.duration == 12


def test_batch_publish_resolves_relative_file_path(monkeypatch):
    captured = []
    video = types.SimpleNamespace(
        id=2, file_path="upload_20261226_abcd1234.mp4",
        status="pending", reviewed_at=None, reviewed_by=None,
    )

    monkeypatch.setattr(
        videos_api.media_probe, "has_index", lambda path: captured.append(path) or True
    )
    response = asyncio.run(
        videos_api.batch_publish_videos(
            types.SimpleNamespace(video_ids=[2]),
            db=_FakeDB(rows=[video]),
            current_user=types.SimpleNamespace(id=1),
        )
    )

    assert captured == [settings.storage_path / "upload_20261226_abcd1234.mp4"]
    assert response.success_count == 1
