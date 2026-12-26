"""修复：AAC 缺 AudioSpecificConfig 的 MP4 通过重编码音频修复（视频无损拷贝）。

复现路径与 2026-12-26 线上事故一致：HLS/TS（ADTS AAC）用 `+empty_moov` 分片录制
（没有 `+delay_moov`）→ moov 的 esds 缺 0x05 → 再 remux 成 faststart 仍是缺的。
ffprobe 正常但 nginx-vod-module 返回 404；`repair_audio_file` 修复后 ASC 回来。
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
def broken_without_asc(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("asc")
    source = tmp / "source.ts"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
         "-t", "3", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "64k", "-f", "mpegts", str(source)],
        check=True,
    )
    raw = tmp / "raw.mp4"
    # The old flags (no delay_moov) write moov before the ASC exists.
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
         "-bsf:a", "aac_adtstoasc", "-c", "copy", "-f", "mp4",
         "-movflags", "+frag_keyframe+empty_moov+default_base_moof",
         "-frag_duration", "2000000", "-min_frag_duration", "1000000", str(raw)],
        check=True,
    )
    broken = tmp / "broken.mp4"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw),
         "-c", "copy", "-movflags", "+faststart", str(broken)],
        check=True,
    )
    return broken


def test_detects_missing_aac_specific_config(broken_without_asc):
    assert asyncio.run(media_probe.audio_asc_missing(broken_without_asc)) is True
    assert asyncio.run(repair_service.detect_method(broken_without_asc)) == "audio"


def test_repair_audio_restores_aac_specific_config(broken_without_asc):
    original = broken_without_asc.read_bytes()
    result = asyncio.run(repair_service.repair_audio_file(broken_without_asc))

    assert result.ok is True, result.message
    assert result.method == "audio"
    assert result.output == repair_service.fixed_path_for(broken_without_asc)
    assert result.output.exists()
    assert broken_without_asc.read_bytes() == original, "damaged file must stay untouched"

    assert asyncio.run(media_probe.audio_asc_missing(result.output)) is False
    info = asyncio.run(media_probe.probe(result.output))
    assert info.ok and info.has_video and info.has_audio
    assert asyncio.run(repair_service.detect_method(result.output)) == "none"


def test_remux_only_keeps_missing_asc_so_repair_waits_for_audio_step(tmp_path):
    """A fragmented file without ASC must not be considered fixed by remux alone."""
    source = tmp_path / "source.ts"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
         "-t", "2", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "64k", "-f", "mpegts", str(source)],
        check=True,
    )
    raw = tmp_path / "raw.mp4"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
         "-bsf:a", "aac_adtstoasc", "-c", "copy", "-f", "mp4",
         "-movflags", "+frag_keyframe+empty_moov+default_base_moof", str(raw)],
        check=True,
    )
    assert asyncio.run(repair_service.detect_method(raw)) == "remux"
    remuxed = asyncio.run(repair_service.remux_file(raw))
    assert remuxed.ok, remuxed.message
    assert asyncio.run(media_probe.audio_asc_missing(remuxed.output)) is True
