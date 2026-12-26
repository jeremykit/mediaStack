"""List or gracefully stop the FFmpeg processes that are recording live streams.

A recording FFmpeg process is identified by its last command line argument - the output
file (`<storage>/record_YYYYMMDD_HHMMSS.mp4`). ffprobe / thumbnail / trim jobs never
match that pattern.

Usage (inside the backend container):

    python scripts/active_recordings.py           # exit 1 when a recording is running
    python scripts/active_recordings.py --stop    # SIGTERM them and wait for finalization

The deploy scripts run this before `docker compose down`: killing the container while
FFmpeg is still writing leaves a recording without its index, while a graceful stop keeps
the file playable (the API process persists the final task status).
"""
import argparse
import os
import re
import sys
import time

import psutil

RECORD_OUTPUT_RE = re.compile(r"record_\d{8}_\d{6}(?:_\d+)?\.mp4$")
DEFAULT_TIMEOUT = 30


def default_timeout() -> int:
    try:
        return int(os.environ.get("RECORD_STOP_TIMEOUT", DEFAULT_TIMEOUT))
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT


def find_recordings() -> list:
    """Return (process, output_path) for every FFmpeg process that writes a recording."""
    found = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            cmdline = proc.info.get("cmdline") or []
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if len(cmdline) < 2:
            continue
        if "ffmpeg" not in os.path.basename(cmdline[0]).lower():
            continue
        output = cmdline[-1]
        if RECORD_OUTPUT_RE.search(output):
            found.append((proc, output))
    return found


def is_alive(proc) -> bool:
    try:
        return proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="check/stop running recordings")
    parser.add_argument("--stop", action="store_true",
                        help="send SIGTERM to running recordings and wait for them to finalize")
    parser.add_argument("--timeout", type=int, default=default_timeout(),
                        help="seconds to wait for FFmpeg to finalize (default: RECORD_STOP_TIMEOUT or 30)")
    args = parser.parse_args()

    recordings = find_recordings()
    if not recordings:
        print("no active recording")
        return 0

    for proc, output in recordings:
        print(f"recording pid={proc.pid} output={output}")

    if not args.stop:
        print(f"found {len(recordings)} active recording(s) - stop them before deploying")
        return 1

    print(f"[1/2] sending SIGTERM to {len(recordings)} recording(s), waiting up to {args.timeout}s ...")
    for proc, _ in recordings:
        try:
            proc.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    deadline = time.monotonic() + args.timeout
    pending = [proc for proc, _ in recordings]
    while pending and time.monotonic() < deadline:
        time.sleep(1)
        pending = [proc for proc in pending if is_alive(proc)]

    if pending:
        print(f"[2/2] still running after {args.timeout}s: {[proc.pid for proc in pending]}")
        return 1

    print("[2/2] all recordings finalized")
    return 0


if __name__ == "__main__":
    sys.exit(main())