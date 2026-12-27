import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.fixture
def inputs(tmp_path):
    manifest = tmp_path / 'frames.json'
    manifest.write_text((Path(__file__).parent / 'fixtures/frames.json').read_text(encoding='utf-8-sig'), encoding='utf-8')
    response = tmp_path / 'analysis.json'
    output = tmp_path / 'review.csv'
    return manifest, response, output


def pick(**changes):
    clip = json.loads((Path(__file__).parent / 'fixtures/analysis.json').read_text(encoding='utf-8-sig'))['clips'][0]
    clip.update(changes)
    return clip


def run_import(inputs, clips):
    manifest, response, output = inputs
    response.write_text(json.dumps({'clips': clips, 'notes': []}), encoding='utf-8')
    result = subprocess.run([sys.executable, '-m', 'autoclip.cli', 'import-analysis', str(response),
                             '--frames', str(manifest), '--csv', str(output)], capture_output=True, text=True)
    return result, output


def test_import_resolves_frame_ids_to_source_seconds(inputs):
    result, output = run_import(inputs, [pick()])
    assert result.returncode == 0, result.stderr
    with output.open(encoding='utf-8-sig', newline='') as f:
        row = next(csv.DictReader(f))
    assert (row['start_seconds'], row['evidence_seconds'], row['end_seconds']) == ('4.0', '12.0', '24.0')
    assert (row['title'], row['hook'], row['description'], row['reason']) == ('A title', 'A hook', 'A description, with punctuation', 'A payoff')
    assert (row['include'], row['burn_hook']) == ('yes', 'no')


def test_unknown_frame_id_produces_no_csv(inputs):
    result, output = run_import(inputs, [pick(end_frame_id='unknown')])
    assert result.returncode != 0
    assert 'unknown' in result.stderr
    assert not output.exists()


@pytest.mark.parametrize('changes', [
    {'start_frame_id': 'F3', 'end_frame_id': 'F1'},
    {'end_frame_id': 'BAD'}, {'end_frame_id': 'OUT'},
    {'evidence_frame_id': 'F4'},
])
def test_invalid_ranges_produce_no_csv(inputs, changes):
    result, output = run_import(inputs, [pick(**changes)])
    assert result.returncode != 0
    assert not output.exists()


def test_excel_csv_reads_multiline_copy_and_excludes_deselected_row(inputs):
    result, output = run_import(inputs, [pick(), pick(title='Excluded')])
    assert result.returncode == 0, result.stderr
    with output.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    rows[0].update(description='First line\n"Second", line', start_seconds='14', include='YES', burn_hook='YeS')
    rows[1]['include'] = 'No'
    with output.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator='\r\n')
        writer.writeheader()
        writer.writerows(rows)
    from autoclip.clips import read_review
    clips = read_review(output, duration_seconds=100)
    assert len(clips) == 1
    assert clips[0].description == 'First line\n"Second", line'
    assert clips[0].start_seconds == 14
    assert clips[0].burn_hook is True


def test_empty_response_writes_header_only_csv(inputs):
    result, output = run_import(inputs, [])
    assert result.returncode == 0, result.stderr
    with output.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == ['clip_id', 'start_seconds', 'end_seconds', 'evidence_seconds', 'score', 'title', 'hook', 'description', 'reason', 'duration_reason', 'include', 'burn_hook']
        assert list(reader) == []
    from autoclip.clips import read_review
    assert read_review(output, duration_seconds=100) == []


def test_long_clip_requires_reason_and_cannot_exceed_ninety_seconds(inputs):
    result, output = run_import(inputs, [pick(end_frame_id='F4')])
    assert result.returncode != 0 and not output.exists()
    result, output = run_import(inputs, [pick(end_frame_id='F5', duration_reason='Needed setup')])
    assert result.returncode != 0 and not output.exists()
    result, output = run_import(inputs, [pick(end_frame_id='F4', duration_reason='Needed setup')])
    assert result.returncode == 0, result.stderr

@pytest.mark.parametrize('field,value', [
    ('clip_id', '../unsafe'), ('start_seconds', 'NaN'), ('end_seconds', '101'),
    ('include', 'maybe'), ('burn_hook', 'maybe'),
])
def test_selected_csv_rejects_invalid_values(inputs, field, value):
    result, output = run_import(inputs, [pick()])
    assert result.returncode == 0, result.stderr
    with output.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    rows[0][field] = value
    with output.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    from autoclip.clips import read_review
    with pytest.raises(ValueError):
        read_review(output, duration_seconds=100)


def test_selected_csv_rejects_duplicate_ids(inputs):
    result, output = run_import(inputs, [pick(), pick()])
    assert result.returncode == 0, result.stderr
    with output.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    rows[1]['clip_id'] = rows[0]['clip_id']
    with output.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    from autoclip.clips import read_review
    with pytest.raises(ValueError, match='duplicate'):
        read_review(output, duration_seconds=100)
