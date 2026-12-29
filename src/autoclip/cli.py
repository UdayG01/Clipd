import argparse
from pathlib import Path
import sys

from autoclip.analysis import analyze_full, analyze_pilot
from autoclip.clips import import_analysis
from autoclip.media import prepare_frames
from autoclip.profiles import init_profile, load_context
from autoclip.render import render_review


def main():
    parser = argparse.ArgumentParser(prog="autoclip")
    commands = parser.add_subparsers(dest="command", required=True)
    profile = commands.add_parser("profile", help="Manage game profiles")
    profile_commands = profile.add_subparsers(dest="profile_command", required=True)
    profile_init = profile_commands.add_parser("init", help="Create an editable game profile")
    profile_init.add_argument("directory", type=Path)
    profile_init.add_argument("--game", required=True)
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
    analyze.add_argument("--mode", required=True, choices=["pilot", "full"])
    analyze.add_argument("--budget", type=int)
    analyze.add_argument("--max-clips", type=int)
    analyze.add_argument("--profile", type=Path)
    analyze.add_argument("--note", default="")
    render = commands.add_parser("render", help="Render reviewed clips offline")
    render.add_argument("video", type=Path)
    render.add_argument("--csv", required=True, type=Path)
    render.add_argument("--out", required=True, type=Path)
    render.add_argument("--autoclip-python", required=True, type=Path)
    render.add_argument("--work-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "profile":
            print(init_profile(args.directory, args.game))
        elif args.command == "prepare":
            print(prepare_frames(args.video, args.job_dir))
        elif args.command == "import-analysis":
            count = import_analysis(args.result, args.frames, args.csv)
            print(f"Wrote {count} clips to {args.csv}")
        elif args.command == "analyze":
            context = load_context(args.video, profile_path=args.profile, note=args.note)
            if args.mode == "pilot":
                if args.budget != 1 or args.max_clips is not None:
                    raise ValueError("pilot mode requires --budget 1 and does not accept --max-clips")
                count = analyze_pilot(args.video, args.job_dir, args.csv, context=context)
            else:
                count = analyze_full(args.video, args.job_dir, args.csv, context=context,
                                     max_clips=5 if args.max_clips is None else args.max_clips,
                                     budget=24 if args.budget is None else args.budget)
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
