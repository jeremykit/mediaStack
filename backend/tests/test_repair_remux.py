"""修复入口自动路由测试：分片 MP4 用 ffmpeg 转封装，普通 MP4 缺 moov 才用 untrunc。

需要本机或容器内有 ffmpeg/ffprobe；没有时整个模块跳过。
"""
import asyncio
import shutil
import subprocess

import pytest

from app.services import media_probe, repair_service

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")

pytestmark = pytest.mark.skipif(
    not (FFMPEG and FFPROBE), reason="ffmpeg/ffprobe not installed"
)


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("repair")
    source = tmp / "source.mp4"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10", "-t", "2",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(source)],
        check=True,
    )
    fragmented = tmp / "fragmented.mp4"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
         "-c", "copy", "-f", "mp4",
         "-movflags", "+frag_keyframe+empty_moov+default_base_moof",
         "-frag_duration", "4000000", str(fragmented)],
        check=True,
    )
    progressive = tmp / "progressive.mp4"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
         "-c", "copy", "-movflags", "+faststart", str(progressive)],
        check=True,
    )
    broken = tmp / "broken.mp4"
    payload = progressive.read_bytes()
    broken.write_bytes(payload[: len(payload) // 2])
    return {"fragmented": fragmented, "progressive": progressive, "broken": broken}


def test_choose_method_detects_fragmented_mp4(samples):
    assert media_probe.is_fragmented(samples["fragmented"]) is True
    assert media_probe.is_fragmented(samples["progressive"]) is False
    assert media_probe.is_fragmented(samples["broken"]) is False
    assert repair_service.choose_method(samples["fragmented"]) == "remux"
    assert repair_service.choose_method(samples["broken"]) == "untrunc"


def test_remux_repair_needs_no_untrunc_or_reference(samples, monkeypatch):
    monkeypatch.setattr(repair_service, "find_untrunc", lambda: None)
    fragmented = samples["fragmented"]
    original = fragmented.read_bytes()

    result = asyncio.run(repair_service.remux_file(fragmented))
    assert result.ok is True, result.message
    assert result.method == "remux"
    assert result.output == repair_service.fixed_path_for(fragmented)
    assert result.output.exists()
    assert fragmented.read_bytes() == original, "damaged/original file must be untouched"

    info = asyncio.run(media_probe.probe(result.output))
    decode_ok, detail = asyncio.run(media_probe.decode_verified(result.output))
    assert info.ok and info.has_video
    assert decode_ok is True, detail
    assert media_probe.is_fragmented(result.output) is False
