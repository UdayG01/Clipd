import json
import subprocess
from pathlib import Path


def prepare_frames(video: Path, job_dir: Path, *, step_seconds: float = 2.0) -> Path:
    """Extract JPEG evidence on a source-time schedule and write its manifest."""
    if not video.is_file():
        raise FileNotFoundError(f"Input video not found: {video}")
    if step_seconds <= 0:
        raise ValueError("Frame interval must be positive")
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(video)],
            check=True, capture_output=True, text=True,
        )
        duration = float(probe.stdout.strip())
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        raise RuntimeError(f"Could not probe video {video}: {exc}") from exc

    frames_dir = job_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    index = 0
    while (time_seconds := index * step_seconds) < duration:
        frame_id = f"F{index + 1:04d}"
        image = frames_dir / f"{frame_id}.jpg"
        try:
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-i", str(video), "-ss", str(time_seconds),
                 "-frames:v", "1", "-update", "1", str(image)],
                check=True, capture_output=True, text=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise RuntimeError(f"Could not extract frame at {time_seconds}s from {video}: {exc}") from exc
        if not image.is_file():
            raise RuntimeError(f"No frame at {time_seconds}s in {video}")
        frames.append({"id": frame_id, "time_seconds": time_seconds, "path": image.relative_to(job_dir).as_posix()})
        index += 1

    manifest = job_dir / "frames.json"
    manifest.write_text(json.dumps({"duration_seconds": duration, "frames": frames}, indent=2) + "\n", encoding="utf-8")
    return manifest
