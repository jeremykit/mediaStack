"""多段移除裁剪：区间校验、保留段推导与真实 FFmpeg 无损拼接测试。"""
import asyncio
import shutil
import subprocess
import types
from pathlib import Path

import pytest

from app.schemas.video_trim import TrimSegment
from app.services.video_trimmer import VideoTrimmerService, derive_keep_segments

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


def test_derive_keep_segments_multiple_remove_intervals():
    kept = derive_keep_segments(150, [
        {"start": 18, "end": 42},
        {"start": 66, "end": 98},
        {"start": 118, "end": 132},
    ])
    assert kept == [
        {"start": 0, "end": 18},
        {"start": 42, "end": 66},
        {"start": 98, "end": 118},
        {"start": 132, "end": 150},
    ]
    assert sum(s["end"] - s["start"] for s in kept) == 80


def test_derive_keep_segments_accepts_schema_models_and_unsorted_input():
    kept = derive_keep_segments(100, [
        TrimSegment(start=60, end=70),
        TrimSegment(start=10, end=20),
    ])
    assert kept == [
        {"start": 0, "end": 10},
        {"start": 20, "end": 60},
        {"start": 70, "end": 100},
    ]


def test_derive_keep_segments_handles_edge_touching_intervals():
    # Cut from the start / to the end: one side of the kept list is omitted.
    assert derive_keep_segments(60, [{"start": 0, "end": 10}, {"start": 40, "end": 60}]) == [
        {"start": 10, "end": 40}
    ]


@pytest.mark.parametrize(
    "duration, cuts, message",
    [
        (150, [], "请至少添加"),
        (150, [{"start": 10, "end": 10}], "必须大于开始时间"),
        (150, [{"start": 10, "end": 9}], "必须大于开始时间"),
        (150, [{"start": 10, "end": 200}], "超出视频总时长"),
        (150, [{"start": 10, "end": 60}, {"start": 50, "end": 80}], "不能重叠"),
        (150, [{"start": 10, "end": 60}, {"start": 60, "end": 80}], "至少保留 1 秒"),
        (150, [{"start": 0, "end": 150}], "至少需要保留 1 秒"),
        (0, [{"start": 0, "end": 5}], "无法获取视频时长"),
    ],
)
def test_derive_keep_segments_rejects_invalid_input(duration, cuts, message):
    with pytest.raises(ValueError, match=message):
        derive_keep_segments(duration, cuts)


def _make_source(path: Path, seconds: int = 24) -> None:
    subprocess.run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
        "-t", str(seconds),
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-g", "50", "-keyint_min", "50", "-sc_threshold", "0",
        "-c:a", "aac", "-b:a", "96k",
        "-movflags", "+faststart", str(path),
    ], check=True)


def test_trim_segments_media_real_ffmpeg_concat(tmp_path):
    """Kept segments [0-4], [8-14], [17-24] are copied and concatenated without re-encoding."""
    src = tmp_path / "src.mp4"
    out = tmp_path / "trimmed.mp4"
    _make_source(src)

    kept = [
        {"start": 0, "end": 4},
        {"start": 8, "end": 14},
        {"start": 17, "end": 24},
    ]
    asyncio.run(
        VideoTrimmerService._trim_segments_media(
            999_001, str(src), str(out), kept, work_dir=tmp_path / "work"
        )
    )

    assert out.exists() and out.stat().st_size > 100_000

    probe = subprocess.run([
        FFPROBE, "-v", "error",
        "-show_entries", "format=duration",
        "-show_entries", "stream=codec_name,codec_type",
        "-of", "default=noprint_wrappers=1", str(out),
    ], capture_output=True, text=True, check=True).stdout
    assert "codec_name=h264" in probe and "codec_name=aac" in probe
    assert "codec_type=video" in probe and "codec_type=audio" in probe
    duration = float([line for line in probe.splitlines() if line.startswith("duration=")][0].split("=")[1])
    # Copy cuts align to keyframes (2s GOP here), so allow up to a couple of GOPs.
    assert 16.0 <= duration <= 20.5, duration

    # Full decode must be clean (valid container/index + no broken audio/video).
    decode = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(out), "-f", "null", "-"],
        capture_output=True, text=True,
    )
    assert decode.returncode == 0, decode.stderr
    assert decode.stderr.strip() == "", decode.stderr

    # The source is untouched and temporary work dir was created by caller (not removed).
    assert src.exists()


def test_start_trimming_remove_mode_stores_kept_segments(tmp_path, monkeypatch):
    source = tmp_path / "record.mp4"
    source.write_bytes(b"fake")

    class CaptureDB:
        def __init__(self):
            self.added = []
            self.statements = []

        def add(self, obj):
            self.added.append(obj)

        async def commit(self):
            pass

        async def refresh(self, obj):
            pass

        async def execute(self, stmt):
            self.statements.append(str(stmt))
            text = str(stmt)
            if "FROM video_files" in text:
                video = types.SimpleNamespace(
                    id=1, file_type="video", duration=150,
                    file_path=str(source), status="pending",
                )
                return types.SimpleNamespace(scalar_one_or_none=lambda: video)
            return types.SimpleNamespace(scalar_one_or_none=lambda: None)

    created = []

    class _DummyTask:
        def add_done_callback(self, cb):
            pass

    def _fake_create_task(coro):
        coro.close()
        created.append(True)
        return _DummyTask()

    monkeypatch.setattr(asyncio, "create_task", _fake_create_task)

    db = CaptureDB()
    task = asyncio.run(
        VideoTrimmerService.start_trimming(
            1, 0, 150, False, False, db,
            mode="remove",
            remove_segments=[
                {"start": 18, "end": 42},
                {"start": 66, "end": 98},
                {"start": 118, "end": 132},
            ],
        )
    )
    assert task.mode == "remove"
    assert task.start_time == 0 and task.end_time == 150
    assert task.segments == [
        {"start": 0, "end": 18},
        {"start": 42, "end": 66},
        {"start": 98, "end": 118},
        {"start": 132, "end": 150},
    ]
    assert len(created) == 1
    assert db.added and db.added[0] is task
