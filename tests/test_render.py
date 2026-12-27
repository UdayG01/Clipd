import csv
from pathlib import Path

import pytest

from autoclip.clips import Clip, COLUMNS
from autoclip.render import build_plan, render_review


def clip(**changes):
    values = dict(clip_id='one', start_seconds=2.0, end_seconds=7.0,
                  evidence_seconds=4.0, score=4, title='Title', hook='Hook',
                  description='Copy', reason='', duration_reason='', include=True, burn_hook=False)
    values.update(changes)
    return Clip(**values)


def test_plan_uses_source_times_full_frame_and_copy():
    plan = build_plan([clip(), clip(clip_id='skip', include=False)])
    assert len(plan['clips']) == 1
    item = plan['clips'][0]
    assert (item['start'], item['end'], item['hook'], item['caption']) == (2.0, 7.0, 'Hook', 'Copy')
    assert plan['portrait_layout'] == 'blur'
    assert plan['template'] == 'classic'


def test_no_selected_rows_leaves_output_folder_empty(tmp_path, monkeypatch):
    csv_path = tmp_path / 'review.csv'
    with csv_path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerow(dict(clip().__dict__, include='no'))
    monkeypatch.setattr('autoclip.render.probe_duration', lambda video: 10.0)
    assert render_review(tmp_path / 'video.mp4', csv_path, tmp_path / 'out', autoclip_python=Path('python'), work_dir=tmp_path / 'work') == []
    assert not list((tmp_path / 'out').glob('*'))


def test_failed_or_existing_exports_are_preserved(tmp_path, monkeypatch):
    csv_path = tmp_path / 'review.csv'
    with csv_path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerow(dict(clip().__dict__, include='yes', burn_hook='no'))
    out = tmp_path / 'out'
    out.mkdir()
    existing = out / 'video_one.mp4'
    existing.write_bytes(b'original')
    monkeypatch.setattr('autoclip.render.probe_duration', lambda video: 10.0)
    with pytest.raises((FileExistsError, RuntimeError)):
        render_review(tmp_path / 'video.mp4', csv_path, out, autoclip_python=Path('python'), work_dir=tmp_path / 'work')
    assert existing.read_bytes() == b'original'


def test_failed_render_keeps_unrelated_exports(tmp_path, monkeypatch):
    csv_path = tmp_path / 'review.csv'
    with csv_path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerow(dict(clip().__dict__, include='yes', burn_hook='no'))
    out = tmp_path / 'out'
    out.mkdir()
    existing = out / 'previous.mp4'
    existing.write_bytes(b'original')
    monkeypatch.setattr('autoclip.render.probe_duration', lambda video: 10.0)
    with pytest.raises(RuntimeError):
        render_review(tmp_path / 'video.mp4', csv_path, out, autoclip_python=tmp_path / 'missing.exe', work_dir=tmp_path / 'work')
    assert existing.read_bytes() == b'original'
    assert list(out.iterdir()) == [existing]
