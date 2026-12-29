import json
import os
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


def probe_duration(video: Path) -> float:
    """Read a recording's duration without changing the recording."""
    if not video.is_file():
        raise FileNotFoundError(f'Input video not found: {video}')
    try:
        result = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                 '-of', 'default=noprint_wrappers=1:nokey=1', str(video)],
                                check=True, capture_output=True, text=True)
        duration = float(result.stdout.strip())
        if not 0 < duration < float('inf'):
            raise ValueError('duration must be positive and finite')
        return duration
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        raise RuntimeError(f'Could not probe video {video}: {exc}') from exc


def sample_frames(video: Path, job_dir: Path, *, start_seconds: float, end_seconds: float, step_seconds: int) -> list[dict]:
    """Extract integer source-time frames with IDs shared across overlapping windows."""
    import hashlib
    import math
    stat = video.stat()
    source = f'{video.resolve()}:{stat.st_size}:{stat.st_mtime_ns}'
    source_id = hashlib.sha256(source.encode('utf-8')).hexdigest()[:16]
    folder = job_dir / 'frames' / source_id
    folder.mkdir(parents=True, exist_ok=True)
    times = list(range(math.ceil(start_seconds), math.ceil(end_seconds), step_seconds))
    frames = [{'id': f'F{time_seconds:06d}', 'time_seconds': float(time_seconds),
               'path': (folder / f'F{time_seconds:06d}.jpg').relative_to(job_dir).as_posix()}
              for time_seconds in times]
    if times and any(not (job_dir / frame['path']).is_file() for frame in frames):
        import tempfile
        with tempfile.TemporaryDirectory(dir=folder) as directory:
            temporary = Path(directory)
            command = ['ffmpeg', '-v', 'error', '-y', '-ss', str(times[0]), '-i', str(video),
                       '-vf', f'select=gte(t\\,selected_n*{step_seconds})', '-vsync', '0',
                       '-frames:v', str(len(times)), '-start_number', '0', str(temporary / '%06d.jpg')]
            try:
                subprocess.run(command, check=True, capture_output=True)
            except (OSError, subprocess.CalledProcessError) as exc:
                raise RuntimeError(f'Could not extract frames from {video}: {exc}') from exc
            images = [temporary / f'{index:06d}.jpg' for index in range(len(times))]
            if not all(image.is_file() for image in images):
                raise RuntimeError(f'Could not extract every requested frame from {video}')
            for image, frame in zip(images, frames):
                destination = job_dir / frame['path']
                if not destination.exists():
                    os.replace(image, destination)
    return frames


def contact_sheets(frames: list[dict], job_dir: Path) -> list[Path]:
    """Create labeled sheets of at most twelve source frames, preserving their order."""
    import hashlib
    folder = job_dir / 'sheets'
    folder.mkdir(parents=True, exist_ok=True)
    sheets = []
    for start in range(0, len(frames), 12):
        group = frames[start:start + 12]
        identity = hashlib.sha256(json.dumps(group, sort_keys=True).encode('utf-8')).hexdigest()[:20]
        sheet = folder / f'{identity}.jpg'
        manifest = sheet.with_suffix('.json')
        if not sheet.is_file() or not manifest.is_file():
            import shutil
            import tempfile
            with tempfile.TemporaryDirectory(dir=folder) as directory:
                temporary = Path(directory)
                for index, frame in enumerate(group):
                    shutil.copyfile(job_dir / frame['path'], temporary / f'{index:06d}.jpg')
                filters = ['scale=320:180:force_original_aspect_ratio=decrease',
                           'pad=320:210:(ow-iw)/2:30+(180-ih)/2:black']
                font = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / 'arial.ttf'
                font_path = font.as_posix().replace(':', r'\:').replace("'", r"\'")
                font_option = f"fontfile='{font_path}':" if font.is_file() else ''
                for index, frame in enumerate(group):
                    filters.append(f"drawtext={font_option}text='{frame['id']}':x=5:y=5:fontsize=20:fontcolor=white:enable='eq(n,{index})'")
                columns = min(4, len(group))
                rows = (len(group) + columns - 1) // columns
                filters.append(f'tile={columns}x{rows}:nb_frames={len(group)}')
                command = ['ffmpeg', '-v', 'error', '-y', '-framerate', '1', '-start_number', '0',
                           '-i', str(temporary / '%06d.jpg'), '-vf', ','.join(filters),
                           '-frames:v', '1', '-update', '1', str(sheet)]
                try:
                    subprocess.run(command, check=True, capture_output=True)
                except (OSError, subprocess.CalledProcessError) as exc:
                    sheet.unlink(missing_ok=True)
                    raise RuntimeError(f'Could not create contact sheet {sheet}: {exc}') from exc
            manifest.write_text(json.dumps({'frame_ids': [frame['id'] for frame in group]}, indent=2), encoding='utf-8')
        sheets.append(sheet)
    return sheets
