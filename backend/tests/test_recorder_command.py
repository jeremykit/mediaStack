"""录制命令与看门狗测试。

对应 2026-10-10 线上事故：录制进程在 FFmpeg 写完 moov 之前被杀，留下
`ftyp + free + mdat(size=0)` 且没有索引的文件，播放器报 "moov atom not found"。
修复后录制改成分片 MP4（无需收尾步骤），并放宽停止超时、加空闲看门狗。
"""
import asyncio
import types
from pathlib import Path

from app.config import settings
from app.services import recorder
from app.services.recorder import RecorderService

URL = "rtmp://example.com/live/stream"
OUTPUT = Path("/app/data/videos/record_20261010_080823.mp4")


def _command(**overrides) -> list:
    """Build a command with temporary setting overrides."""
    saved = {}
    for key, value in overrides.items():
        saved[key] = getattr(settings, key)
        setattr(settings, key, value)
    try:
        return RecorderService._build_command(URL, OUTPUT)
    finally:
        for key, value in saved.items():
            setattr(settings, key, value)


def test_fragmented_recording_needs_no_finalize_step():
    cmd = _command(record_fragmented_mp4=True, record_fragment_duration_us=4_000_000)
    assert cmd[0] == "ffmpeg"
    assert "-nostdin" in cmd
    assert cmd[cmd.index("-movflags") + 1] == "+frag_keyframe+empty_moov+default_base_moof"
    assert "+faststart" not in cmd, "faststart would add a full-file rewrite on exit"
    assert cmd[cmd.index("-frag_duration") + 1] == "4000000"
    assert cmd[cmd.index("-min_frag_duration") + 1] == "2000000"
    assert cmd[-1] == str(OUTPUT)
    assert cmd.count("-i") == 1 and URL in cmd


def test_legacy_mode_is_still_available_for_rollback():
    cmd = _command(record_fragmented_mp4=False)
    assert cmd[cmd.index("-movflags") + 1] == "+faststart"


def test_input_read_timeout_is_applied_and_can_be_disabled():
    cmd = _command(record_io_timeout_us=15_000_000)
    assert cmd[cmd.index("-rw_timeout") + 1] == "15000000"
    assert "-rw_timeout" not in _command(record_io_timeout_us=0)


def test_free_space_guard_blocks_recording_when_storage_is_low(monkeypatch):
    monkeypatch.setattr(recorder.shutil, "disk_usage", lambda path: types.SimpleNamespace(free=1024))
    monkeypatch.setattr(settings, "record_min_free_mb", 2048)
    try:
        RecorderService.ensure_free_space()
        raise AssertionError("expected a ValueError for low disk space")
    except ValueError as exc:
        assert "disk space" in str(exc)

    monkeypatch.setattr(settings, "record_min_free_mb", 0)
    RecorderService.ensure_free_space()  # disabled -> must not raise


class _FakeProcess:
    returncode = None

    def __init__(self):
        self.terminated = False

    def terminate(self):
        self.terminated = True


def test_idle_watchdog_stops_a_stalled_recording(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "record_idle_timeout", 1)
    monkeypatch.setattr(settings, "record_idle_check_interval", 1)

    output = tmp_path / "record.mp4"
    output.write_bytes(b"0" * 32)  # no longer growing: upstream stopped sending data
    process = _FakeProcess()
    RecorderService._idle_stop.discard(7)

    asyncio.run(asyncio.wait_for(RecorderService._watch_progress(7, output, process), timeout=10))

    assert process.terminated is True
    assert 7 in RecorderService._idle_stop
    RecorderService._idle_stop.discard(7)


def test_idle_watchdog_can_be_disabled(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "record_idle_timeout", 0)
    output = tmp_path / "record.mp4"
    output.write_bytes(b"0" * 32)
    process = _FakeProcess()

    asyncio.run(asyncio.wait_for(RecorderService._watch_progress(8, output, process), timeout=5))

    assert process.terminated is False