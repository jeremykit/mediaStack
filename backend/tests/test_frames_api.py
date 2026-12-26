"""在线裁剪预览端点测试：按时间点抽帧与故事板，不加载整片。"""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api import frames as frames_api
from app.services import frame_extractor


class _FakeResult:
    def __init__(self, row=None):
        self._row = row

    def scalar_one_or_none(self):
        return self._row


class _FakeDB:
    def __init__(self, row=None):
        self.row = row

    async def execute(self, stmt):
        return _FakeResult(self.row)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(frame_extractor.settings, "storage_path", tmp_path)
    path = tmp_path / "sample.mp4"
    path.write_bytes(b"fake-video")
    return tmp_path, path, _FakeDB(SimpleNamespace(id=1, file_path=str(path), duration=180.0))


def test_get_frame_returns_jpeg(setup, monkeypatch):
    _, _, db = setup
    captured = []

    async def fake_extract(path, t, **kwargs):
        captured.append(t)
        return b"\xff\xd8fake\xff\xd9"

    monkeypatch.setattr(frames_api.frame_extractor, "extract_frame", fake_extract)
    resp = asyncio.run(frames_api.get_frame(1, t=150, db=db, _=object()))

    assert captured == [150]
    assert resp.media_type == "image/jpeg"
    assert resp.body == b"\xff\xd8fake\xff\xd9"


def test_get_frame_rejects_out_of_range(setup):
    _, _, db = setup
    with pytest.raises(HTTPException) as exc:
        asyncio.run(frames_api.get_frame(1, t=999, db=db, _=object()))
    assert exc.value.status_code == 400


def test_get_frame_422_on_extract_failure(setup, monkeypatch):
    _, _, db = setup

    async def fake_extract(path, t, **kwargs):
        return None

    monkeypatch.setattr(frames_api.frame_extractor, "extract_frame", fake_extract)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(frames_api.get_frame(1, t=10, db=db, _=object()))
    assert exc.value.status_code == 422


def test_get_storyboard_returns_metadata(setup, monkeypatch, tmp_path):
    _, _, db = setup

    async def fake_build(path, duration, count):
        return tmp_path / "sprite.jpg"

    monkeypatch.setattr(frames_api.frame_extractor, "build_storyboard", fake_build)
    meta = asyncio.run(frames_api.get_storyboard(1, count=10, db=db, _=object()))

    assert meta["sprite_url"] == "/api/videos/1/storyboard/sprite"
    assert meta["duration"] == 180.0
    assert meta["count"] == 10
    assert meta["times"][0] == 9.0 and meta["times"][-1] == 171.0


def test_get_storyboard_sprite(setup, tmp_path):
    _, path, db = setup
    sprite = frame_extractor.storyboard_dir_for(path) / "sprite.jpg"
    sprite.parent.mkdir(parents=True, exist_ok=True)
    sprite.write_bytes(b"\xff\xd8sprite\xff\xd9")

    resp = asyncio.run(frames_api.get_storyboard_sprite(1, db=db, _=object()))
    assert resp.path == sprite
    assert resp.media_type == "image/jpeg"


def test_get_storyboard_sprite_404_when_missing(setup):
    _, _, db = setup
    with pytest.raises(HTTPException) as exc:
        asyncio.run(frames_api.get_storyboard_sprite(1, db=db, _=object()))
    assert exc.value.status_code == 404
