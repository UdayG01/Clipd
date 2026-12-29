import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest

from autoclip.cli import main


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    video = tmp_path / 'input video.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=160x90:rate=10', '-t', '5', '-pix_fmt', 'yuv420p', str(video)], check=True)
    job = tmp_path / 'job'
    output = tmp_path / 'review.csv'
    calls = []
    real_run = subprocess.run
    response = json.loads((Path(__file__).parent / 'fixtures/analysis.json').read_text(encoding='utf-8'))
    response['clips'][0].update(start_frame_id='F0001', evidence_frame_id='F0002', end_frame_id='F0003')
    state = {'response': json.dumps(response), 'returncode': 0}

    def fake_run(args, **kwargs):
        if str(args[0]) != 'codex':
            return real_run(args, **kwargs)
        calls.append((args, kwargs))
        if state['returncode'] == 0:
            Path(args[args.index('--output-last-message') + 1]).write_text(state['response'], encoding='utf-8')
        return subprocess.CompletedProcess(args, state['returncode'], '', 'fake failure' if state['returncode'] else '')

    monkeypatch.setattr(subprocess, 'run', fake_run)
    def run(*extra):
        monkeypatch.setattr(sys, 'argv', ['autoclip', 'analyze', str(video), '--job-dir', str(job), '--csv', str(output), '--mode', 'pilot', '--budget', '1', *extra])
        return main()
    return run, job, output, calls, state


def test_pilot_saved_response_produces_the_review_csv(pilot):
    run, job, output, calls, state = pilot
    assert run() == 0
    with output.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 1
    assert (rows[0]['start_seconds'], rows[0]['evidence_seconds'], rows[0]['end_seconds']) == ('0.0', '2.0', '4.0')
    assert rows[0]['hook'] == 'A hook'
    assert (job / 'analysis.json').is_file()
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args[:2] == ['codex', 'exec']
    assert args[args.index('--sandbox') + 1] == 'read-only'
    assert '--output-schema' in args and '--output-last-message' in args
    assert len([arg for arg in args if arg == '--image']) == 3
    assert 'at most one' in kwargs['input'].lower()
    assert 'F0001' in kwargs['input'] and 'F0003' in kwargs['input']


def test_failed_model_process_produces_no_review_csv(pilot, capsys):
    run, job, output, calls, state = pilot
    state['returncode'] = 1
    assert run() != 0
    assert not output.exists()
    assert 'fake failure' in capsys.readouterr().err
    assert len(calls) == 1


def test_non_json_model_output_reports_analysis_failure(pilot, capsys):
    run, job, output, calls, state = pilot
    state['response'] = 'not json'
    assert run() != 0
    assert not output.exists()
    assert 'analysis' in capsys.readouterr().err.lower()
    assert (job / 'analysis.json').read_text(encoding='utf-8') == 'not json'


def test_existing_review_csv_is_preserved_on_failure(pilot):
    run, job, output, calls, state = pilot
    output.write_text('existing review', encoding='utf-8')
    state['response'] = 'not json'
    assert run() != 0
    assert output.read_text(encoding='utf-8') == 'existing review'


def test_pilot_rejects_more_than_one_highlight(pilot):
    run, job, output, calls, state = pilot
    response = json.loads(state['response'])
    response['clips'].append(response['clips'][0])
    state['response'] = json.dumps(response)
    assert run() != 0
    assert not output.exists()


def test_pilot_sends_tested_editorial_guidance(pilot):
    run, job, output, calls, state = pilot
    assert run() == 0
    prompt = ' '.join(calls[0][1]['input'].split())
    assert 'short, punchy on-screen hook' in prompt
    assert 'spark curiosity' in prompt
    assert 'Use an emoji in the hook only if it strengthens the emotion or meaning' in prompt
    assert 'Aim for 20–45 seconds when the source allows it' in prompt
    assert 'Leave names, claims, and quotes out when you cannot verify them' in prompt
    assert 'Select an evidence ID between the start and end IDs' in prompt


def test_pilot_prompt_describes_its_response_without_a_schema(pilot):
    run, job, output, calls, state = pilot
    assert run() == 0
    prompt = ' '.join(calls[0][1]['input'].split())
    assert 'supplied schema' not in prompt.lower()
    assert 'overview mode' not in prompt.lower()
    assert '"clips"' in prompt and '"notes"' in prompt
    for field in ('start_frame_id', 'evidence_frame_id', 'end_frame_id', 'score',
                  'title', 'hook', 'description', 'reason', 'duration_reason'):
        assert field in prompt
    assert 'notes may be empty' in prompt.lower()
    assert 'empty string for duration_reason' in prompt.lower()


def test_pilot_sends_profile_and_note_in_prompt(pilot):
    run, job, output, calls, state = pilot
    profile = job.parent / 'clipd-profile.toml'
    profile.write_text('game = "Sample game"\nhighlights = "Big comebacks"\nhook_style = "Playful"\nhook_examples = ["First sample", "Second sample"]\n', encoding='utf-8')
    assert run('--note', 'Look for a finishing combo') == 0
    prompt = calls[0][1]['input']
    for value in ('Sample game', 'Big comebacks', 'Playful', 'First sample', 'Second sample', 'Look for a finishing combo'):
        assert value in prompt
    assert prompt.index('First sample') < prompt.index('Second sample')
    assert 'fresh' in prompt.lower()
    assert len(calls) == 1 and output.exists()


@pytest.mark.parametrize('content', ['game = "Game"\nhook_examples = "example"', 'game = "Game"\nhook_examples = [42]', 'game = "Game"\nhook_examples = [" "]', 'game = ['])
def test_bad_profile_names_the_file_and_stops_before_codex(pilot, capsys, content):
    run, job, output, calls, state = pilot
    profile = job.parent / 'bad.toml'
    profile.write_text(content, encoding='utf-8')
    assert run('--profile', str(profile)) != 0
    assert str(profile) in capsys.readouterr().err
    assert not calls and not job.exists() and not output.exists()


def test_missing_explicit_profile_stops_before_codex(pilot, capsys):
    run, job, output, calls, state = pilot
    profile = job.parent / 'missing.toml'
    assert run('--profile', str(profile)) != 0
    assert str(profile) in capsys.readouterr().err
    assert not calls and not job.exists()


def test_pilot_uses_explicit_profile_and_note_does_not_persist(pilot):
    run, job, output, calls, state = pilot
    sibling = job.parent / 'clipd-profile.toml'
    sibling.write_text('game = "Sibling game"', encoding='utf-8')
    selected = job.parent / 'selected.toml'
    selected.write_text('game = "Selected game"', encoding='utf-8')
    original = selected.read_bytes()
    assert run('--profile', str(selected), '--note', 'Only this time') == 0
    assert run('--profile', str(selected)) == 0
    first, second = (call[1]['input'] for call in calls)
    assert 'Selected game' in first and 'Sibling game' not in first
    assert 'Only this time' in first and 'Only this time' not in second
    assert selected.read_bytes() == original
