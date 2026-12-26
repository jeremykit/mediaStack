"""录制命令、断流看门狗与转封装测试。

对应 2026-10-10 线上事故（录制进程在 FFmpeg 写完 moov 之前被杀）以及 2026-12-25
HLS/TS 源 ADTS AAC 直接写入 MP4 导致的 Conversion failed。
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
    cmd = _command(record_fragmented_mp4=True, record_fragment_duration_us=2_000_000)
    assert cmd[0] == "ffmpeg"
    assert "-nostdin" in cmd
    assert "-progress" in cmd and cmd[cmd.index("-progress") + 1] == "pipe:1"
    assert cmd[cmd.index("-bsf:a") + 1] == "aac_adtstoasc"
    assert cmd[cmd.index("-movflags") + 1] == "+frag_keyframe+empty_moov+default_base_moof+delay_moov"
    # delay_moov is required for AAC: without it the moov is written before
    # aac_adtstoasc provides the AudioSpecificConfig, esds has no tag 0x05 and
    # nginx-vod-module answers 404 for every /vod/ URL of the recording.
    assert "delay_moov" in cmd[cmd.index("-movflags") + 1]
    assert "+faststart" not in cmd, "faststart would add a full-file rewrite on exit"
    assert cmd[cmd.index("-frag_duration") + 1] == "2000000"
    assert cmd[cmd.index("-min_frag_duration") + 1] == "1000000"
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


def test_parse_progress_time():
    assert RecorderService._parse_progress_time("out_time_us=2040000") == 2040000
    assert RecorderService._parse_progress_time("out_time_us=N/A") is None
    assert RecorderService._parse_progress_time("frame=19") is None


def test_mux_errors_are_distinguished_from_graceful_stop():
    assert any(m in "Malformed AAC bitstream detected ... Conversion failed!" for m in recorder.MUX_ERROR_MARKERS)
    assert not any(m in "Exiting normally, received signal 15." for m in recorder.MUX_ERROR_MARKERS)

    from app.models import TaskStatus
    status, message = RecorderService._classify_exit(
        53, 255, "Malformed AAC bitstream detected ... Conversion failed!"
    )
    assert status == TaskStatus.failed
    assert "Conversion failed" in message

    RecorderService._stopping.add(54)
    try:
        for rc in (1, 255):
            status, _ = RecorderService._classify_exit(54, rc, "Exiting normally, received signal 15.")
            assert status == TaskStatus.interrupted
        status, _ = RecorderService._classify_exit(54, 0, "Exiting normally, received signal 15.")
        assert status == TaskStatus.completed
        # A mux error during a stop must still be classified as failed
        status, message = RecorderService._classify_exit(
            54, 255, "Malformed AAC bitstream detected ... Conversion failed!"
        )
        assert status == TaskStatus.failed
        assert "Conversion failed" in message
    finally:
        RecorderService._stopping.discard(54)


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


def test_progress_advance_prevents_false_positive(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "record_idle_timeout", 1)
    monkeypatch.setattr(settings, "record_idle_check_interval", 1)

    output = tmp_path / "record.mp4"
    output.write_bytes(b"0" * 32)
    process = _FakeProcess()
    state = {"last_time_us": -1, "last_advance": asyncio.get_running_loop().time()}

    async def scenario():
        async def advance():
            for _ in range(3):
                await asyncio.sleep(0.4)
                state["last_advance"] = asyncio.get_running_loop().time()

        driver = asyncio.create_task(advance())
        watcher = asyncio.create_task(RecorderService._watch_progress(9, output, process, state))
        await asyncio.sleep(2.2)
        watcher.cancel()
        await driver
        assert process.terminated is False, "progress was advancing, watchdog must not stop"

    asyncio.run(asyncio.wait_for(scenario(), timeout=10))
