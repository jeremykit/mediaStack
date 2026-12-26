"""回归：分段录制 + remux 后 AAC 的 AudioSpecificConfig 必须留在 esds 里。

2026-12-26 生产事故：录制命令只有 `+empty_moov` 时，moov 在 `aac_adtstoasc` 生成
AudioSpecificConfig 前就被写出，esds 缺 0x05 描述符。ffmpeg/ffprobe 能容忍，
但 nginx-vod-module 要求 AAC 轨有 extra_data（"no extra data was parsed for track"）
否则返回 VOD_BAD_DATA → /vod/<file>/index.m3u8 全部 404。

需要 ffmpeg/ffprobe；没有时跳过。
"""
import shutil
import struct
import subprocess

import pytest

from app.config import settings
from app.services.recorder import RecorderService

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")

pytestmark = pytest.mark.skipif(
    not (FFMPEG and FFPROBE), reason="ffmpeg/ffprobe not installed"
)


def _esds_body(data: bytes) -> bytes:
    idx = data.find(b"esds")
    assert idx > 0, "esds box not found"
    size = struct.unpack(">I", data[idx - 4:idx])[0]
    return data[idx + 4:idx + size - 4]


def _read_desc_len(body: bytes, pos: int) -> tuple[int, int]:
    length = 0
    for _ in range(4):
        byte = body[pos]
        pos += 1
        length = (length << 7) | (byte & 0x7F)
        if not byte & 0x80:
            break
    return length, pos


def _has_audio_specific_config(esds_body: bytes) -> bool:
    """Walk the MPEG-4 descriptors looking for tag 0x05 (DecoderSpecificInfo)."""
    pos = 4  # version + flags
    while pos < len(esds_body):
        tag = esds_body[pos]
        length, start = _read_desc_len(esds_body, pos + 1)
        if tag == 0x05 and length > 0:
            return True
        if tag == 0x03 and len(esds_body) > start + 3:
            pos = start + 3  # ES_ID(2) + flags(1)
            continue
        if tag == 0x04 and length >= 13:
            pos = start + 13  # objectType(1)+streamType(1)+buf(3)+max(4)+avg(4)
            continue
        pos = start + length
    return False


def test_recording_and_remux_keep_aac_specific_config(tmp_path, monkeypatch):
    # Build a TS/ADTS AAC source the same way HLS live segments carry audio.
    source = tmp_path / "source.ts"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
         "-t", "3", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "64k", "-f", "mpegts", str(source)],
        check=True,
    )

    raw = tmp_path / "record.mp4"
    monkeypatch.setattr(settings, "record_io_timeout_us", 0)
    cmd = RecorderService._build_command(str(source), raw)
    assert "delay_moov" in cmd[cmd.index("-movflags") + 1]
    subprocess.run(cmd, check=True, capture_output=True)

    # The fragmented recording itself must already carry the ASC ...
    assert _has_audio_specific_config(_esds_body(raw.read_bytes()))

    # ... and the post-recording faststart remux must preserve it.
    final = tmp_path / "final.mp4"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw),
         "-c", "copy", "-movflags", "+faststart", str(final)],
        check=True,
    )
    assert _has_audio_specific_config(_esds_body(final.read_bytes()))

    probe = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=profile", "-of", "csv=p=0", str(final)],
        check=True, capture_output=True, text=True,
    )
    assert probe.stdout.strip() == "LC"
