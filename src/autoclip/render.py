"""Render reviewed clips locally through the separate AutoClip environment."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from autoclip.clips import read_review


def build_plan(clips):
    return {'platforms': ['youtube_shorts'], 'template': 'classic', 'subtitles': False,
            'portrait_layout': 'blur', 'clips': [
                {'id': c.clip_id, 'title': c.title, 'start': c.start_seconds,
                 'end': c.end_seconds, 'hook': c.hook, 'caption': c.description,
                 'burn_hook': False} for c in clips if c.include]}


def probe_duration(video):
    result = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                             '-of', 'default=noprint_wrappers=1:nokey=1', str(video)],
                            check=True, capture_output=True, text=True)
    return float(result.stdout.strip())


def render_review(video: Path, csv_path: Path, output_dir: Path, *, autoclip_python: Path, work_dir: Path) -> list[Path]:
    video, output_dir, work_dir = video.resolve(), output_dir.resolve(), work_dir.resolve()
    clips = read_review(csv_path, duration_seconds=probe_duration(video))
    if not clips:
        return []
    paths = [(output_dir / f'{video.stem}_{c.clip_id}.mp4', output_dir / f'{video.stem}_{c.clip_id}.txt') for c in clips]
    for pair in paths:
        for path in pair:
            if path.exists():
                raise FileExistsError(f'Export already exists: {path}')
    work_dir.mkdir(parents=True, exist_ok=True)
    python = autoclip_python.resolve()
    checkout = python.parent.parent.parent
    env = dict(os.environ, PYTHONUTF8='1')
    def upstream(*args):
        result = subprocess.run([str(python), '-m', 'backend.cli', '--data-dir', str(work_dir / 'data'), *map(str, args)],
                                cwd=checkout, env=env, capture_output=True, text=True, encoding='utf-8')
        if result.returncode:
            raise RuntimeError(f'AutoClip failed: {result.stderr or result.stdout}')
        return json.loads(result.stdout)
    try:
        with tempfile.TemporaryDirectory(dir=work_dir) as stage_name:
            stage = Path(stage_name)
            plan = stage / 'plan.json'
            plan.write_text(json.dumps(build_plan(clips), ensure_ascii=False), encoding='utf-8')
            project = upstream('ingest', video, '--no-transcribe')['project_id']
            result = upstream('render', project, '--plan', plan, '--no-kits')
            outputs = {item['clip_id']: Path(item['video_path']) for item in result['outputs']}
            if set(outputs) != {c.clip_id for c in clips}:
                raise RuntimeError('AutoClip did not return every selected clip')
            staged = []
            for c in clips:
                rendered = outputs[c.clip_id]
                target = stage / f'{c.clip_id}.mp4'
                if c.burn_hook:
                    hook_file = stage / 'hook.txt'
                    hook_file.write_text(c.hook, encoding='utf-8')
                    card = stage / 'card.png'
                    subprocess.run([str(python), str(Path(__file__).with_name('card.py')), str(hook_file), str(card)],
                                   check=True, capture_output=True)
                    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(rendered), '-loop', '1', '-i', str(card),
                                    '-filter_complex', '[0:v][1:v]overlay=shortest=1',
                                    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-c:a', 'copy', str(target)],
                                   cwd=stage, check=True, capture_output=True)
                else:
                    shutil.copyfile(rendered, target)
                # Upstream normalizes the mix. Restore the selected source audio
                # so the reviewed cut retains the recording's original level.
                restored = stage / f'{c.clip_id}-audio.mp4'
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(target),
                                '-ss', str(c.start_seconds), '-i', str(video),
                                '-map', '0:v:0', '-map', '1:a:0?', '-c:v', 'copy',
                                '-c:a', 'aac', '-t', str(c.end_seconds - c.start_seconds),
                                '-movflags', '+faststart', str(restored)],
                               check=True, capture_output=True)
                target = restored
                if abs(probe_duration(target) - (c.end_seconds - c.start_seconds)) > .12:
                    raise RuntimeError(f'{c.clip_id}: unexpected rendered duration')
                sidecar = stage / f'{c.clip_id}.txt'
                sidecar.write_text(f'Title: {c.title}\nHook: {c.hook}\nDescription: {c.description}\n', encoding='utf-8')
                staged.append((target, sidecar))
            output_dir.mkdir(parents=True, exist_ok=True)
            created = []
            try:
                for sources, destinations in zip(staged, paths):
                    for src, dest in zip(sources, destinations):
                        with dest.open('xb') as out:
                            created.append(dest)
                            with src.open('rb') as inp:
                                shutil.copyfileobj(inp, out)
            except Exception:
                for dest in created:
                    dest.unlink(missing_ok=True)
                raise
    except (subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
        raise RuntimeError(f'Render failed: {exc}') from exc
    return [pair[0] for pair in paths]
