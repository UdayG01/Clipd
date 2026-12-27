"""Convert highlight analysis into editable, validated review rows."""

import csv
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import re


@dataclass
class Clip:
    clip_id: str
    start_seconds: float
    end_seconds: float
    evidence_seconds: float
    score: int
    title: str
    hook: str
    description: str
    reason: str
    duration_reason: str
    include: bool
    burn_hook: bool


COLUMNS = list(Clip.__dataclass_fields__)


def _number(value, name):
    try:
        number = float(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f'{name} must be a number') from exc
    if not math.isfinite(number):
        raise ValueError(f'{name} must be finite')
    return number


def _boolean(value, name):
    if isinstance(value, str) and value.strip().lower() in ('yes', 'no'):
        return value.strip().lower() == 'yes'
    raise ValueError(f'{name} must be yes or no')


def _clip(row, duration_seconds, *, check_evidence=False):
    clip_id = row['clip_id']
    if not isinstance(clip_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', clip_id):
        raise ValueError(f'invalid clip_id: {clip_id!r}')
    start = _number(row['start_seconds'], 'start_seconds')
    end = _number(row['end_seconds'], 'end_seconds')
    evidence = _number(row['evidence_seconds'], 'evidence_seconds')
    duration = _number(duration_seconds, 'source duration')
    if not (0 <= start < end <= duration and 0.5 <= end - start <= 90):
        raise ValueError(f'{clip_id}: invalid clip range {start}–{end} for duration {duration}')
    if check_evidence and not start <= evidence <= end:
        raise ValueError(f'{clip_id}: evidence is outside clip range')
    if end - start > 60 and not row['duration_reason'].strip():
        raise ValueError(f'{clip_id}: duration_reason required above 60 seconds')
    score = _number(row['score'], 'score')
    if score not in (1, 2, 3, 4, 5):
        raise ValueError(f'{clip_id}: score must be an integer from 1 to 5')
    for field, limit in [('title', 200), ('hook', 120), ('description', 2000)]:
        if not isinstance(row[field], str) or len(row[field]) > limit:
            raise ValueError(f'{clip_id}: invalid {field}')
    for field in ('reason', 'duration_reason'):
        if not isinstance(row[field], str):
            raise ValueError(f'{clip_id}: invalid {field}')
    return Clip(clip_id, start, end, evidence, int(score), row['title'], row['hook'],
                row['description'], row['reason'], row['duration_reason'],
                _boolean(row['include'], 'include'), _boolean(row['burn_hook'], 'burn_hook'))


def import_analysis(result_path: Path, manifest_path: Path, csv_path: Path) -> int:
    try:
        analysis = json.loads(result_path.read_text(encoding='utf-8-sig'))
        manifest = json.loads(manifest_path.read_text(encoding='utf-8-sig'))
        frames = {frame['id']: frame['time_seconds'] for frame in manifest['frames']}
        clips = []
        for index, suggestion in enumerate(analysis['clips'], 1):
            clip_id = f'clip_{index:03d}'
            try:
                row = dict(suggestion, clip_id=clip_id, include='yes', burn_hook='no')
                for kind in ('start', 'evidence', 'end'):
                    frame_id = suggestion[f'{kind}_frame_id']
                    if frame_id not in frames:
                        raise ValueError(f'unknown frame ID {frame_id!r}')
                    row[f'{kind}_seconds'] = frames[frame_id]
                clips.append(_clip(row, manifest['duration_seconds'], check_evidence=True))
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f'{clip_id}: {exc}') from exc
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError(f'invalid analysis or manifest ({result_path}, {manifest_path}): {exc}') from exc
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        for clip in clips:
            row = asdict(clip)
            row['include'] = 'yes' if clip.include else 'no'
            row['burn_hook'] = 'yes' if clip.burn_hook else 'no'
            writer.writerow(row)
    return len(clips)


def read_review(csv_path: Path, *, duration_seconds: float) -> list[Clip]:
    clips = []
    seen = set()
    with csv_path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != COLUMNS:
            raise ValueError(f'{csv_path}: invalid CSV columns')
        for line, row in enumerate(reader, 2):
            try:
                if not _boolean(row['include'], 'include'):
                    continue
                clip = _clip(row, duration_seconds)
                if clip.clip_id in seen:
                    raise ValueError(f'duplicate clip_id: {clip.clip_id}')
                seen.add(clip.clip_id)
                clips.append(clip)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f'{csv_path}: row {line}: {exc}') from exc
    return clips
