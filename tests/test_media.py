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


def test_full_sampling_preserves_source_ids_and_contact_sheet_order(tmp_path):
    from autoclip.media import sample_frames, contact_sheets
    video = tmp_path / 'source.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=160x90:rate=1', '-t', '13', '-pix_fmt', 'yuv420p', str(video)], check=True)
    job = tmp_path / 'job'
    frames = sample_frames(video, job, start_seconds=0, end_seconds=13, step_seconds=1)
    overlap = sample_frames(video, job, start_seconds=10, end_seconds=13, step_seconds=1)
    assert frames[10:] == overlap
    sheets = contact_sheets(frames, job)
    assert len(sheets) == 2 and all(sheet.is_file() for sheet in sheets)
    manifest = json.loads(sheets[0].with_suffix('.json').read_text(encoding='utf-8'))
    assert manifest['frame_ids'] == [f'F{t:06d}' for t in range(12)]
    assert json.loads(sheets[1].with_suffix('.json').read_text(encoding='utf-8'))['frame_ids'] == ['F000012']
    pixels = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(sheets[0]), '-vf', 'crop=1280:30:0:0',
                             '-pix_fmt', 'gray', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
    for column in range(4):
        label_area = [pixels[row * 1280 + column * 320 + x] for row in range(30) for x in range(320)]
        assert sum(value > 200 for value in label_area) > 10


def test_full_sampling_extracts_a_batch_without_one_process_per_frame(tmp_path, monkeypatch):
    import autoclip.media as media
    video = tmp_path / 'source.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=64x64:rate=2', '-t', '6', '-pix_fmt', 'yuv420p', str(video)], check=True)
    real_run = subprocess.run
    calls = []
    def record(command, **kwargs):
        calls.append(command)
        return real_run(command, **kwargs)
    monkeypatch.setattr(media.subprocess, 'run', record)
    frames = media.sample_frames(video, tmp_path / 'job', start_seconds=0, end_seconds=6, step_seconds=2)
    assert [frame['time_seconds'] for frame in frames] == [0.0, 2.0, 4.0]
    assert all((tmp_path / 'job' / frame['path']).is_file() for frame in frames)
    assert len(calls) == 1


def test_full_sampling_images_match_original_source_times(tmp_path):
    from autoclip.media import sample_frames
    video = tmp_path / 'colors.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=red:s=64x64:r=2:d=2',
                    '-f', 'lavfi', '-i', 'color=green:s=64x64:r=2:d=2',
                    '-f', 'lavfi', '-i', 'color=blue:s=64x64:r=2:d=2',
                    '-filter_complex', '[0:v][1:v][2:v]concat=n=3:v=1:a=0[out]', '-map', '[out]',
                    '-pix_fmt', 'yuv420p', str(video)], check=True)
    job = tmp_path / 'job'
    frames = sample_frames(video, job, start_seconds=0, end_seconds=6, step_seconds=2)
    colors = []
    for frame in frames:
        result = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(job / frame['path']), '-vf', 'scale=1:1',
                                 '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], check=True, capture_output=True)
        colors.append(tuple(result.stdout[:3]))
    assert colors[0][0] > 200 and colors[0][1] < 30 and colors[0][2] < 30
    assert colors[1][1] > 100 and colors[1][0] < 30 and colors[1][2] < 30
    assert colors[2][2] > 200 and colors[2][0] < 30 and colors[2][1] < 30
    later = sample_frames(video, tmp_path / 'later', start_seconds=2, end_seconds=6, step_seconds=2)
    pixel = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(tmp_path / 'later' / later[0]['path']), '-vf', 'scale=1:1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], check=True, capture_output=True).stdout
    assert pixel[1] > 100 and pixel[0] < 30 and pixel[2] < 30


def test_contact_sheet_uses_one_image_stream_per_sheet(tmp_path, monkeypatch):
    import autoclip.media as media
    job = tmp_path / 'job'
    job.mkdir()
    frames = []
    for index in range(12):
        path = job / f'F{index:06d}.jpg'
        path.write_bytes(b'synthetic image')
        frames.append({'id': path.stem, 'time_seconds': float(index), 'path': path.name})
    commands = []
    def run(command, **kwargs):
        commands.append(command)
        Path(command[-1]).write_bytes(b'synthetic sheet')
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(media.subprocess, 'run', run)
    assert len(media.contact_sheets(frames, job)) == 1
    assert commands[0].count('-i') == 1
    font = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / 'arial.ttf'
    if font.is_file():
        assert 'fontfile=' in commands[0][commands[0].index('-vf') + 1]
