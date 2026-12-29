"""Analyze a short recording and produce an editable review CSV."""

import json
import os
from pathlib import Path
import tempfile

from autoclip.clips import import_analysis
from autoclip.codex import run_codex
from autoclip.media import prepare_frames
from autoclip.profiles import AnalysisContext


def analyze_pilot(video: Path, job_dir: Path, csv_path: Path, *, context: AnalysisContext) -> int:
    manifest_path = prepare_frames(video, job_dir)
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    resources = Path(__file__).parent / 'resources'
    prompt = (resources / 'pilot.txt').read_text(encoding='utf-8')
    prompt = prompt.replace('{game_context}', context.prompt_text(include_hook_guidance=True))
    prompt += '\n\nFrames in source-time order:\n' + '\n'.join(
        f"{frame['id']}: {frame['time_seconds']} seconds" for frame in manifest['frames'])
    images = [job_dir / frame['path'] for frame in manifest['frames']]
    response_path = job_dir / 'analysis.json'
    response_path.unlink(missing_ok=True)
    run_codex(prompt, images, resources / 'highlight-schema.json', response_path, timeout=600)
    try:
        response = json.loads(response_path.read_text(encoding='utf-8-sig'))
        if not isinstance(response, dict) or set(response) != {'clips', 'notes'}:
            raise ValueError('expected clips and notes')
        clips, notes = response['clips'], response['notes']
        if not isinstance(clips, list) or len(clips) > 1 or not isinstance(notes, list) or not all(isinstance(note, str) for note in notes):
            raise ValueError('expected at most one clip and a list of notes')
        fields = {'start_frame_id', 'evidence_frame_id', 'end_frame_id', 'score', 'title', 'hook', 'description', 'reason', 'duration_reason'}
        for clip in clips:
            if not isinstance(clip, dict) or set(clip) != fields or any(not isinstance(clip[field], str) for field in fields - {'score'}) or type(clip['score']) is not int:
                raise ValueError('invalid clip fields')
    except (ValueError, TypeError) as exc:
        raise ValueError(f'invalid analysis response {response_path}: {exc}') from exc
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=csv_path.parent, suffix='.csv', delete=False) as temporary:
        staged = Path(temporary.name)
    try:
        count = import_analysis(response_path, manifest_path, staged)
        os.replace(staged, csv_path)
    finally:
        staged.unlink(missing_ok=True)
    return count
