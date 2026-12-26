"""Rebuild a missing MP4 index (moov) with untrunc, from the command line.

Examples:

    # inside the backend container: repair the recording of one task (reference auto-picked)
    python scripts/repair_moov.py --task-id 42

    # inside the container, with an explicit reference recording
    python scripts/repair_moov.py --task-id 42 --reference /app/data/videos/record_20260920_093135.mp4

    # on a workstation that has the Windows untrunc build (no database involved)
    python scripts/repair_moov.py \
        --untrunc E:/tmp/untrunc_bin/untrunc_x64/untrunc.exe \
        --broken E:/data/record_20261010_080823.mp4 \
        --reference E:/data/record_20260920_093135.mp4

The damaged file is never modified: the repaired copy is written next to it as
`<name>_fixed.mp4` and verified with ffprobe before anything is reported as fixed.
"""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings  # noqa: E402
from app.services import media_probe, repair_service  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="repair an mp4 that is missing its moov index")
    parser.add_argument("--task-id", type=int, help="recording task to repair (uses the database)")
    parser.add_argument("--broken", type=Path, help="damaged file (file mode, no database needed)")
    parser.add_argument("--reference", type=Path, help="playable recording of the same source")
    parser.add_argument("--output", type=Path, help="output path (defaults to <broken>_fixed.mp4)")
    parser.add_argument("--untrunc", help="path to the untrunc binary (defaults to UNTRUNC_BIN / PATH)")
    parser.add_argument("--extra-args", help="extra untrunc flags, e.g. '-sv'")
    parser.add_argument("--method", choices=["auto", "remux", "audio", "untrunc"], default="auto",
                        help="repair strategy (default: auto = remux for fragmented MP4, "
                             "audio for a missing AAC AudioSpecificConfig, else untrunc)")
    args = parser.parse_args()

    if not args.task_id and not args.broken:
        parser.error("pass either --task-id or --broken")
    return args


async def run(args: argparse.Namespace) -> int:
    if args.untrunc:
        settings.untrunc_bin = args.untrunc
    if args.extra_args:
        settings.untrunc_args = args.extra_args

    needs_untrunc = False
    if args.method == "untrunc":
        needs_untrunc = True
    elif args.method == "auto" and args.broken:
        needs_untrunc = await repair_service.detect_method(args.broken.resolve()) == "untrunc"
    if needs_untrunc and not repair_service.find_untrunc():
        print("error: untrunc not found - pass --untrunc or set UNTRUNC_BIN", file=sys.stderr)
        return 1

    if args.task_id:
        result = await repair_service.repair_task(
            args.task_id, reference=args.reference, method=args.method
        )
    else:
        broken = args.broken.resolve()
        output = (args.output or repair_service.fixed_path_for(broken)).resolve()
        chosen = await repair_service.detect_method(broken) if args.method == "auto" else args.method
        if chosen == "untrunc" and not args.reference:
            print("error: untrunc repair requires --reference", file=sys.stderr)
            return 1
        if chosen == "remux":
            result = await repair_service.remux_file(broken, output=output, allow_outside=True)
            if result.ok and await media_probe.audio_asc_missing(result.output):
                audio_result = await repair_service.repair_audio_file(
                    result.output, output=result.output, allow_outside=True, in_place=True
                )
                if audio_result.ok:
                    result = audio_result
                else:
                    result = repair_service.RepairResult(
                        False, f"remux ok but audio repair failed: {audio_result.message}"
                    )
        elif chosen == "audio":
            result = await repair_service.repair_audio_file(broken, output=output, allow_outside=True)
        elif chosen == "none":
            print("nothing to repair: index and AAC config are present", file=sys.stderr)
            return 1
        else:
            result = await repair_service.repair_file(
                broken, args.reference.resolve(), output=output, allow_outside=True
            )

    if result.ok:
        info = await media_probe.probe(result.output)
        print(f"OK: {result.message}")
        print(f"    repaired file : {result.output}")
        print(f"    duration      : {info.duration}s" if info.duration else "    duration      : unknown")
        print(f"    damaged file  : left untouched, repair it back into place manually if needed")
        return 0

    print(f"FAILED: {result.message}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run(parse_args())))