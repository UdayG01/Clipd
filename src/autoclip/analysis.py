"""Analyze a short recording and produce an editable review CSV."""

import json
import hashlib
import shutil
import math
import os
import re
from pathlib import Path
import tempfile
import tomllib

from autoclip.clips import import_analysis
from autoclip.codex import run_codex
from autoclip.media import prepare_frames, probe_duration, sample_frames, contact_sheets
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


def overview_batches(duration_seconds: float) -> list[tuple[float, float]]:
    """Cover the source in five-minute sections with ten-second overlaps."""
    return [(max(0, start - 10), min(duration_seconds, start + 310))
            for start in range(0, math.ceil(duration_seconds), 300)]


def shortlist_candidates(candidates: list[dict]) -> list[dict]:
    """Rank candidate windows, removing duplicate descriptions of the same payoff."""
    shortlisted = []
    for candidate in sorted(candidates, key=lambda item: (-item['score'], item['start_seconds'])):
        for previous in shortlisted:
            overlap = max(0, min(candidate['end_seconds'], previous['end_seconds']) - max(candidate['start_seconds'], previous['start_seconds']))
            shorter = min(candidate['end_seconds'] - candidate['start_seconds'], previous['end_seconds'] - previous['start_seconds'])
            description = re.findall(r'\w+', candidate['description'].casefold())
            previous_description = re.findall(r'\w+', previous['description'].casefold())
            same_payoff = (candidate.get('evidence_frame_id') and candidate['evidence_frame_id'] == previous.get('evidence_frame_id')) or (description and description == previous_description)
            if same_payoff and overlap >= 0.7 * shorter:
                break
        else:
            shortlisted.append(candidate)
            if len(shortlisted) == 8:
                break
    return shortlisted


def analyze_full(video: Path, job_dir: Path, csv_path: Path, *, context: AnalysisContext,
                 max_clips: int = 5, budget: int = 24) -> int:
    """Review the whole recording, then refine and rank up to eight candidate windows."""
    if max_clips < 0 or budget < 0:
        raise ValueError('max-clips and budget must be nonnegative')
    partial_path = csv_path.with_name(csv_path.stem + '.partial.csv')
    if video.resolve() in (csv_path.resolve(), partial_path.resolve()):
        raise ValueError('CSV output must not replace the source recording')
    duration = probe_duration(video)
    job_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = job_dir / 'cache'
    cache_dir.mkdir(exist_ok=True)
    resources = Path(__file__).parent / 'resources'
    stat = video.stat()
    source = {'path': str(video.resolve()), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns}
    executable = shutil.which('codex')
    config = Path(os.environ.get('CODEX_HOME', str(Path.home() / '.codex'))) / 'config.toml'
    executable_stat = Path(executable).stat() if executable else None
    config_text = config.read_text(encoding='utf-8') if config.is_file() else ''
    try:
        model = tomllib.loads(config_text).get('model')
    except tomllib.TOMLDecodeError:
        model = None
    reusable_cache = isinstance(model, str) and bool(model.strip())
    model_identity = {'executable': executable,
                      'executable_size': executable_stat.st_size if executable_stat else None,
                      'executable_mtime_ns': executable_stat.st_mtime_ns if executable_stat else None,
                      'config': config_text}
    if not reusable_cache:
        print('Codex model is not explicitly configured; cached responses cannot be reused across runs.')
    created_in_run = set()
    attempts = 0
    coverage = {'overview': {'covered': [], 'missing': []}, 'refinement': {'covered': [], 'missing': []}}
    errors = []
    candidates = []
    clips = []
    dense_frames = {}
    interrupted = False

    def request(mode, frames, validate):
        nonlocal attempts
        schema = resources / ('candidate-schema.json' if mode == 'overview' else 'highlight-schema.json')
        prompt = (resources / f'{mode}.txt').read_text(encoding='utf-8').replace(
            '{game_context}', context.prompt_text(include_hook_guidance=mode == 'refine'))
        prompt += '\n\nFrames in source-time order:\n' + '\n'.join(
            f"{frame['id']}: {frame['time_seconds']} seconds" for frame in frames)
        identity = {'source': source, 'frames': frames, 'mode': mode, 'model': model_identity,
                    'prompt': prompt, 'schema': schema.read_text(encoding='utf-8')}
        key = hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
        cached = cache_dir / f'{key}.json'
        if cached.exists() and (reusable_cache or key in created_in_run):
            try:
                response = json.loads(cached.read_text(encoding='utf-8-sig'))
                return validate(response, frames)
            except (ValueError, TypeError, KeyError, OSError):
                pass
        if attempts >= budget:
            raise RuntimeError(f'Codex request budget exhausted after {attempts} attempts')
        images = (contact_sheets(frames, job_dir) if len(frames) > 12
                  else [job_dir / frame['path'] for frame in frames])
        response_path = job_dir / 'response.tmp.json'
        response_path.unlink(missing_ok=True)
        attempts += 1
        run_codex(prompt, images, schema, response_path, timeout=600)
        try:
            response = json.loads(response_path.read_text(encoding='utf-8-sig'))
            value = validate(response, frames)
        except (ValueError, TypeError, KeyError, OSError) as exc:
            raise RuntimeError(f'invalid {mode} response: {exc}') from exc
        temporary = cached.with_suffix('.tmp')
        temporary.write_text(json.dumps(response, ensure_ascii=False), encoding='utf-8')
        os.replace(temporary, cached)
        created_in_run.add(key)
        return value

    def validate_overview(response, frames):
        if not isinstance(response, dict) or set(response) != {'candidates', 'notes'} or not isinstance(response['candidates'], list) or not isinstance(response['notes'], list) or any(not isinstance(note, str) for note in response['notes']):
            raise ValueError('expected candidates and notes arrays')
        times = {frame['id']: frame['time_seconds'] for frame in frames}
        result = []
        fields = {'start_frame_id', 'evidence_frame_id', 'end_frame_id', 'score', 'description'}
        for item in response['candidates']:
            if not isinstance(item, dict) or set(item) != fields or type(item['score']) is not int or item['score'] not in range(1, 6) or not isinstance(item['description'], str) or not item['description'].strip():
                raise ValueError('invalid candidate fields')
            start, evidence, end = (times[item[f'{name}_frame_id']] for name in ('start', 'evidence', 'end'))
            if not start <= evidence <= end or start >= end:
                raise ValueError('invalid candidate frame range')
            result.append(dict(item, start_seconds=start, evidence_seconds=evidence, end_seconds=end))
        return result

    def validate_refine(response, frames):
        fields = {'start_frame_id', 'evidence_frame_id', 'end_frame_id', 'score', 'title', 'hook', 'description', 'reason', 'duration_reason'}
        if not isinstance(response, dict) or set(response) != {'clips', 'notes'} or not isinstance(response['clips'], list) or len(response['clips']) > 1 or not isinstance(response['notes'], list) or any(not isinstance(note, str) for note in response['notes']):
            raise ValueError('expected at most one clip and notes array')
        for item in response['clips']:
            if not isinstance(item, dict) or set(item) != fields or type(item['score']) is not int or any(not isinstance(item[field], str) for field in fields - {'score'}):
                raise ValueError('invalid clip fields')
        with tempfile.TemporaryDirectory(dir=job_dir) as directory:
            folder = Path(directory)
            result_path, manifest_path = folder / 'response.json', folder / 'frames.json'
            result_path.write_text(json.dumps(response), encoding='utf-8')
            manifest_path.write_text(json.dumps({'duration_seconds': duration, 'frames': frames}), encoding='utf-8')
            import_analysis(result_path, manifest_path, folder / 'validate.csv')
        return response['clips']

    for start, end in overview_batches(duration):
        window = [start, end]
        if interrupted:
            coverage['overview']['missing'].append(window)
            continue
        try:
            frames = sample_frames(video, job_dir, start_seconds=start, end_seconds=end, step_seconds=5)
            candidates.extend(request('overview', frames, validate_overview))
            coverage['overview']['covered'].append(window)
        except KeyboardInterrupt:
            interrupted = True
            coverage['overview']['missing'].append(window)
            errors.append(f'overview {start}–{end}: interrupted')
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            coverage['overview']['missing'].append(window)
            errors.append(f'overview {start}–{end}: {exc}')

    for candidate in shortlist_candidates(candidates):
        start = max(0, candidate['start_seconds'] - 10)
        end = min(duration, candidate['end_seconds'] + 10)
        if end - start > 90:
            start = max(0, min(candidate['evidence_seconds'] - 45, duration - 90))
            end = min(duration, start + 90)
        window = [start, end]
        if interrupted:
            coverage['refinement']['missing'].append(window)
            continue
        try:
            frames = sample_frames(video, job_dir, start_seconds=start, end_seconds=end, step_seconds=1)
            dense_frames.update({frame['id']: frame for frame in frames})
            clips.extend(request('refine', frames, validate_refine))
            coverage['refinement']['covered'].append(window)
        except KeyboardInterrupt:
            interrupted = True
            coverage['refinement']['missing'].append(window)
            errors.append(f'refinement {start}–{end}: interrupted')
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            coverage['refinement']['missing'].append(window)
            errors.append(f'refinement {start}–{end}: {exc}')

    clips = [clip for clip in clips if clip['score'] >= 4]
    clips.sort(key=lambda clip: (-clip['score'], dense_frames[clip['evidence_frame_id']]['time_seconds']))
    clips = clips[:max_clips]
    destination = partial_path if errors else csv_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=job_dir) as directory:
        folder = Path(directory)
        result_path, manifest_path = folder / 'result.json', folder / 'frames.json'
        result_path.write_text(json.dumps({'clips': clips, 'notes': []}), encoding='utf-8')
        manifest_path.write_text(json.dumps({'duration_seconds': duration, 'frames': list(dense_frames.values())}), encoding='utf-8')
        with tempfile.NamedTemporaryFile(dir=destination.parent, suffix='.csv', delete=False) as temporary:
            staged = Path(temporary.name)
        try:
            count = import_analysis(result_path, manifest_path, staged)
            os.replace(staged, destination)
        finally:
            staged.unlink(missing_ok=True)
    coverage['attempts'] = attempts
    coverage['cross_run_cache_reuse'] = reusable_cache
    coverage['errors'] = errors
    (job_dir / 'coverage.json').write_text(json.dumps(coverage, indent=2), encoding='utf-8')
    if errors:
        raise RuntimeError(f"Analysis incomplete; partial results: {destination}; coverage: {job_dir / 'coverage.json'}; "
                           f"covered overview {coverage['overview']['covered']}; missing overview {coverage['overview']['missing']}; "
                           f"covered refinement {coverage['refinement']['covered']}; missing refinement {coverage['refinement']['missing']}; " + '; '.join(errors))
    return count
