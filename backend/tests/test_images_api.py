"""关联图片访问端点测试。

`video_extensions.image_to_response()` 返回 `/api/images/<filename>`，此前后端没有
对应路由，nginx 又把 /api/ 全部代理到后端，导致上传成功但图片显示 404。
"""
import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api import images as images_api
from app.api import video_extensions as extensions_api


@pytest.fixture
def image_store(tmp_path, monkeypatch):
    monkeypatch.setattr(images_api.settings, "storage_path", tmp_path)
    store = tmp_path / "images"
    store.mkdir()
    return store


def test_image_path_for_accepts_uploaded_filename(image_store):
    filename = "ec4ad1a7-753b-4745-8dc1-83146dc32c34.png"
    assert images_api.image_path_for(filename) == (image_store / filename).resolve()


@pytest.mark.parametrize("filename", [
    "../secret.png",
    "..%2Fsecret.png",
    "sub/secret.png",
    ".env",
    "photo.exe",
    "photo.PNG.bak",
    "",
])
def test_image_path_for_rejects_unsafe_filenames(image_store, filename):
    assert images_api.image_path_for(filename) is None


def test_get_image_returns_file_response(image_store, monkeypatch):
    filename = "ec4ad1a7-753b-4745-8dc1-83146dc32c34.png"
    target = image_store / filename
    payload = b"\x89PNG\r\n\x1a\n" + b"fake-body"
    target.write_bytes(payload)

    # settings is shared between modules, so the fixture applies here too
    response = asyncio.run(images_api.get_image(filename))

    assert response.path == target
    assert response.media_type == "image/png"
    assert response.headers["Cache-Control"] == "public, max-age=3600"


def test_get_image_404_for_missing_or_unsafe(image_store):
    with pytest.raises(HTTPException) as exc:
        asyncio.run(images_api.get_image("missing.png"))
    assert exc.value.status_code == 404

    with pytest.raises(HTTPException) as exc:
        asyncio.run(images_api.get_image("../../etc/passwd.png"))
    assert exc.value.status_code == 404


def test_image_url_contract_matches_serving_route(image_store):
    """The URL emitted by the upload response must resolve to the stored file."""
    filename = "ec4ad1a7-753b-4745-8dc1-83146dc32c34.png"
    target = image_store / filename
    target.write_bytes(b"image")

    row = SimpleNamespace(
        id=1,
        video_id=7,
        image_path=str(target),
        sort_order=0,
        created_at=datetime.now(),
    )
    response = extensions_api.image_to_response(row)
    assert response.image_url == f"/api/images/{filename}"

    served = images_api.image_path_for(response.image_url.removeprefix("/api/images/"))
    assert served == target.resolve()


def test_image_url_from_windows_path(image_store):
    """Locally uploaded rows may hold Windows paths; the URL must still be a basename."""
    filename = "ec4ad1a7-753b-4745-8dc1-83146dc32c34.png"
    row = SimpleNamespace(
        id=1,
        video_id=7,
        image_path=r"E:\237\live\mediaStack\data\videos\images" + "\\" + filename,
        sort_order=0,
        created_at=datetime.now(),
    )
    assert extensions_api.image_to_response(row).image_url == f"/api/images/{filename}"
