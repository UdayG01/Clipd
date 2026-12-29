import argparse
from pathlib import Path
import sys

from autoclip.analysis import analyze_pilot
from autoclip.clips import import_analysis
from autoclip.media import prepare_frames
from autoclip.render import render_review


def main():
    parser = argparse.ArgumentParser(prog="autoclip")
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="Extract timestamped video frames")
    prepare.add_argument("video", type=Path)
    prepare.add_argument("--job-dir", required=True, type=Path)
    imported = commands.add_parser("import-analysis", help="Convert analysis JSON to a review CSV")
    imported.add_argument("result", type=Path)
    imported.add_argument("--frames", required=True, type=Path)
    imported.add_argument("--csv", required=True, type=Path)
    analyze = commands.add_parser("analyze", help="Analyze a short recording with Codex")
    analyze.add_argument("video", type=Path)
    analyze.add_argument("--job-dir", required=True, type=Path)
    analyze.add_argument("--csv", required=True, type=Path)
    analyze.add_argument("--mode", required=True, choices=["pilot"])
    analyze.add_argument("--budget", required=True, type=int, choices=[1])
    render = commands.add_parser("render", help="Render reviewed clips offline")
    render.add_argument("video", type=Path)
    render.add_argument("--csv", required=True, type=Path)
    render.add_argument("--out", required=True, type=Path)
    render.add_argument("--autoclip-python", required=True, type=Path)
    render.add_argument("--work-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            print(prepare_frames(args.video, args.job_dir))
        elif args.command == "import-analysis":
            count = import_analysis(args.result, args.frames, args.csv)
            print(f"Wrote {count} clips to {args.csv}")
        elif args.command == "analyze":
            count = analyze_pilot(args.video, args.job_dir, args.csv)
            print(f"Wrote {count} clips to {args.csv}")
        else:
            for path in render_review(args.video, args.csv, args.out, autoclip_python=args.autoclip_python, work_dir=args.work_dir):
                print(path)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"{args.command}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
