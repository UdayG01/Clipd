import json
import os
from pathlib import Path
import subprocess
import sys


def run_prepare(video, job):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    return subprocess.run(
        [sys.executable, "-m", "autoclip.cli", "prepare", str(video), "--job-dir", str(job)],
        capture_output=True, text=True, env=env,
    )


def test_prepare_five_second_clip_writes_timestamped_evidence(tmp_path):
    source_dir = tmp_path / "source with spaces"
    source_dir.mkdir()
    video = source_dir / "gameplay sample.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10",
         "-t", "5", "-pix_fmt", "yuv420p", str(video)], check=True,
    )
    job = tmp_path / "job with spaces"
    result = run_prepare(video, job)
    assert result.returncode == 0, result.stderr
    manifest = json.loads((job / "frames.json").read_text(encoding="utf-8"))
    assert manifest["duration_seconds"] == 5.0
    frames = manifest["frames"]
    assert [frame["time_seconds"] for frame in frames] == [0.0, 2.0, 4.0]
    assert [frame["id"] for frame in frames] == ["F0001", "F0002", "F0003"]
    for frame in frames:
        image = job / frame["path"]
        assert image.suffix.lower() in (".jpg", ".jpeg")
        assert image.is_file()
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(image), "-f", "null", "-"], check=True)


def test_missing_input_reports_the_source(tmp_path):
    video = tmp_path / "missing source.mp4"
    job = tmp_path / "job"
    result = run_prepare(video, job)
    assert result.returncode != 0
    assert str(video) in result.stderr
    assert not (job / "frames.json").exists()
