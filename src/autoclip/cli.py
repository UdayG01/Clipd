import argparse
from pathlib import Path
import sys

from autoclip.media import prepare_frames


def main():
    parser = argparse.ArgumentParser(prog="autoclip")
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="Extract timestamped video frames")
    prepare.add_argument("video", type=Path)
    prepare.add_argument("--job-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        manifest = prepare_frames(args.video, args.job_dir)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"prepare: {exc}", file=sys.stderr)
        return 1
    print(manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
