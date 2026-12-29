from autoclip import analysis


def test_hour_overview_covers_quiet_and_boundary_sections():
    batches = analysis.overview_batches(3600)
    assert len(batches) == 12
    assert batches[0] == (0, 310)
    assert batches[1] == (290, 610)
    assert batches[-1] == (3290, 3600)



def test_duplicate_candidates_only_get_refined_once():
    candidates = [
        {'start_seconds': 20, 'end_seconds': 60, 'evidence_frame_id': 'F0009', 'description': 'Big finish', 'score': 5},
        {'start_seconds': 25, 'end_seconds': 60, 'evidence_frame_id': 'F0009', 'description': 'Big finish', 'score': 4},
        {'start_seconds': 30, 'end_seconds': 65, 'evidence_frame_id': 'F0011', 'description': 'Different moment', 'score': 4},
    ]
    assert analysis.shortlist_candidates(candidates) == [candidates[0], candidates[2]]


def test_full_cli_defaults_and_overrides(tmp_path, monkeypatch):
    import sys
    from autoclip import cli
    calls = []
    monkeypatch.setattr(cli, 'analyze_full', lambda *args, **kwargs: calls.append(kwargs) or 0, raising=False)
    video = tmp_path / 'video.mp4'
    common = ['autoclip', 'analyze', str(video), '--job-dir', str(tmp_path / 'job'), '--csv', str(tmp_path / 'review.csv'), '--mode', 'full']
    monkeypatch.setattr(sys, 'argv', common)
    assert cli.main() == 0
    monkeypatch.setattr(sys, 'argv', common + ['--max-clips', '3', '--budget', '16'])
    assert cli.main() == 0
    assert [(item['max_clips'], item['budget']) for item in calls] == [(5, 24), (3, 16)]
import csv
import json
from pathlib import Path

import pytest


@pytest.fixture
def full_run(tmp_path, monkeypatch):
    from autoclip.profiles import AnalysisContext
    video = tmp_path / 'recording.mp4'
    video.write_bytes(b'synthetic recording')
    job, output = tmp_path / 'job', tmp_path / 'review.csv'
    calls = []
    codex_home = tmp_path / 'codex-home'
    codex_home.mkdir()
    (codex_home / 'config.toml').write_text('model = "test-model"\n', encoding='utf-8')
    monkeypatch.setenv('CODEX_HOME', str(codex_home))
    monkeypatch.setattr(analysis, 'probe_duration', lambda video: 65.0, raising=False)

    def sample(video, job_dir, *, start_seconds, end_seconds, step_seconds):
        job_dir.mkdir(parents=True, exist_ok=True)
        return [{'id': f'F{t:06d}', 'time_seconds': float(t), 'path': f'frames/F{t:06d}.jpg'}
                for t in range(int(start_seconds), int(end_seconds), int(step_seconds))]

    monkeypatch.setattr(analysis, 'sample_frames', sample, raising=False)
    monkeypatch.setattr(analysis, 'contact_sheets', lambda frames, job_dir: [job_dir / 'sheet.jpg'], raising=False)
    response = json.loads((Path(__file__).parent / 'fixtures/analysis.json').read_text(encoding='utf-8'))
    def codex(prompt, images, schema, output_path, *, timeout):
        calls.append((prompt, schema.name))
        if schema.name == 'candidate-schema.json':
            result = {'candidates': [{'start_frame_id': 'F000010', 'evidence_frame_id': 'F000020', 'end_frame_id': 'F000030', 'score': 5, 'description': 'A finish'}], 'notes': []}
        else:
            clip = dict(response['clips'][0], start_frame_id='F000008', evidence_frame_id='F000020', end_frame_id='F000032', score=5)
            result = {'clips': [clip], 'notes': []}
        output_path.write_text(json.dumps(result), encoding='utf-8')
    monkeypatch.setattr(analysis, 'run_codex', codex)
    context = AnalysisContext('Game', 'Combos', 'Playful', ['Example one'], 'Final battle')
    def run(**kwargs):
        return analysis.analyze_full(video, job, output, context=kwargs.pop('context', context), **kwargs)
    return run, job, output, calls, context


def test_full_run_maps_source_times_and_resumes_cached_responses(full_run):
    run, job, output, calls, context = full_run
    assert run() == 1
    with output.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert [(r['start_seconds'], r['evidence_seconds'], r['end_seconds']) for r in rows] == [('8.0', '20.0', '32.0')]
    assert len(calls) == 2
    assert run() == 1
    assert len(calls) == 2


def test_context_reaches_both_passes_and_changes_cache_identity(full_run):
    run, job, output, calls, context = full_run
    run()
    overview, refine = calls
    for prompt, _ in calls:
        assert all(value in prompt for value in ('Game', 'Combos', 'Final battle'))
    assert 'Playful' not in overview[0] and 'Example one' not in overview[0]
    assert 'Playful' in refine[0] and 'Example one' in refine[0]
    context.hook_examples = ['Example two']
    run()
    assert len(calls) == 3 and calls[-1][1] != 'candidate-schema.json'
    context.hook_style = 'Dry'
    run()
    assert len(calls) == 4 and calls[-1][1] != 'candidate-schema.json'


def test_budget_exhaustion_preserves_final_and_writes_partial(full_run):
    run, job, output, calls, context = full_run
    output.write_text('existing review', encoding='utf-8')
    with pytest.raises(RuntimeError, match='budget'):
        run(budget=1)
    assert output.read_text(encoding='utf-8') == 'existing review'
    assert (output.parent / 'review.partial.csv').exists()
    coverage = json.loads((job / 'coverage.json').read_text(encoding='utf-8'))
    assert coverage['overview']['covered'] and coverage['refinement']['missing']
    assert len(calls) == 1
    assert run(budget=1) == 1
    assert len(calls) == 2


def test_max_clips_is_a_cap_and_weak_results_can_return_zero(full_run, monkeypatch):
    run, job, output, calls, context = full_run
    fixture_dir = Path(__file__).parent / 'fixtures'
    overview = json.loads((fixture_dir / 'overview.json').read_text(encoding='utf-8-sig'))
    refinements = json.loads((fixture_dir / 'refinements.json').read_text(encoding='utf-8-sig'))
    def saved(prompt, images, schema, output_path, *, timeout):
        calls.append((prompt, schema.name))
        if schema.name == 'candidate-schema.json':
            response = overview
        else:
            response = refinements[0 if len(calls) == 2 else 1]
        output_path.write_text(json.dumps(response), encoding='utf-8')
    monkeypatch.setattr(analysis, 'run_codex', saved)
    assert run(max_clips=1) == 1
    with output.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert [row['title'] for row in rows] == ['Second']
    assert len(calls) == 3
    assert run(max_clips=0) == 0
    assert len(calls) == 3
    with output.open(encoding='utf-8-sig', newline='') as stream:
        assert list(csv.DictReader(stream)) == []
    # A changed recording must not reuse the previous successful results.
    (job.parent / 'recording.mp4').write_bytes(b'changed synthetic recording')
    calls.clear()
    for response in refinements:
        response['clips'][0]['score'] = 3
    assert run(max_clips=5) == 0
    assert len(calls) == 3


def test_failed_attempt_counts_against_budget_and_can_resume(full_run, monkeypatch):
    run, job, output, calls, context = full_run
    real_codex = analysis.run_codex
    def fail(prompt, images, schema, output_path, *, timeout):
        calls.append((prompt, schema.name))
        raise RuntimeError('offline fake failure')
    monkeypatch.setattr(analysis, 'run_codex', fail)
    output.write_text('previous final', encoding='utf-8')
    with pytest.raises(RuntimeError, match='offline fake failure'):
        run(budget=1)
    coverage = json.loads((job / 'coverage.json').read_text(encoding='utf-8'))
    assert coverage['attempts'] == 1
    assert coverage['overview']['missing'] == [[0, 65.0]]
    assert output.read_text(encoding='utf-8') == 'previous final'
    assert (job / 'cache').is_dir() and not list((job / 'cache').glob('*.json'))
    monkeypatch.setattr(analysis, 'run_codex', real_codex)
    assert run(budget=2) == 1
    assert len(calls) == 3


def test_malformed_cached_response_is_not_reused(full_run):
    run, job, output, calls, context = full_run
    assert run() == 1
    cache = list((job / 'cache').glob('*.json'))
    for path in cache:
        path.write_text('{}', encoding='utf-8')
    assert run() == 1
    assert len(calls) == 4


def test_partial_error_reports_covered_and_missing_windows(full_run):
    run, job, output, calls, context = full_run
    with pytest.raises(RuntimeError) as failure:
        run(budget=1)
    message = str(failure.value).lower()
    assert 'covered overview' in message and '0' in message and '65' in message
    assert 'missing refinement' in message


def test_changing_codex_executable_invalidates_cache(full_run, monkeypatch, tmp_path):
    run, job, output, calls, context = full_run
    executable = tmp_path / 'codex.cmd'
    executable.write_text('version one', encoding='utf-8')
    monkeypatch.setattr(analysis.shutil, 'which', lambda name: str(executable))
    assert run() == 1
    assert run() == 1 and len(calls) == 2
    executable.write_text('version two with different size', encoding='utf-8')
    assert run() == 1
    assert len(calls) == 4


def test_duplicate_event_description_is_normalized_without_merging_unrelated_moments():
    candidates = [
        {'start_seconds': 10, 'end_seconds': 30, 'evidence_frame_id': 'F000015', 'description': 'Boss FINISH!', 'score': 5},
        {'start_seconds': 12, 'end_seconds': 32, 'evidence_frame_id': 'F000020', 'description': ' boss finish ', 'score': 4},
        {'start_seconds': 12, 'end_seconds': 32, 'evidence_frame_id': 'F000025', 'description': 'A rescue', 'score': 4},
    ]
    assert analysis.shortlist_candidates(candidates) == [candidates[0], candidates[2]]


def test_full_hour_samples_every_section_with_shared_overlap(tmp_path, monkeypatch):
    from autoclip.profiles import AnalysisContext
    video = tmp_path / 'hour.mp4'
    video.write_bytes(b'synthetic hour')
    samples, prompts = [], []
    monkeypatch.setattr(analysis, 'probe_duration', lambda video: 3600.0)
    def sample(video, job, *, start_seconds, end_seconds, step_seconds):
        frames = [{'id': f'F{t:06d}', 'time_seconds': float(t), 'path': f'frames/F{t:06d}.jpg'}
                  for t in range(int(start_seconds), int(end_seconds), step_seconds)]
        samples.append((step_seconds, frames))
        return frames
    monkeypatch.setattr(analysis, 'sample_frames', sample)
    monkeypatch.setattr(analysis, 'contact_sheets', lambda frames, job: [job / 'sheet.jpg'])
    def saved(prompt, images, schema, output_path, *, timeout):
        prompts.append(prompt)
        output_path.write_text('{"candidates": [], "notes": []}', encoding='utf-8')
    monkeypatch.setattr(analysis, 'run_codex', saved)
    assert analysis.analyze_full(video, tmp_path / 'job', tmp_path / 'review.csv', context=AnalysisContext()) == 0
    assert len(samples) == len(prompts) == 12
    assert all(step == 5 for step, frames in samples)
    assert samples[0][1][-1] == samples[1][1][3]
    assert samples[0][1][-1]['time_seconds'] == 305
    assert samples[-1][1][-1]['time_seconds'] == 3595
    coverage = json.loads((tmp_path / 'job' / 'coverage.json').read_text(encoding='utf-8'))
    assert coverage['overview']['covered'][-1][1] == 3600
    assert not coverage['overview']['missing']


def test_long_candidate_refines_ninety_seconds_centered_on_payoff(tmp_path, monkeypatch):
    from autoclip.profiles import AnalysisContext
    video = tmp_path / 'source.mp4'
    video.write_bytes(b'synthetic')
    samples = []
    monkeypatch.setattr(analysis, 'probe_duration', lambda video: 200.0)
    def sample(video, job, *, start_seconds, end_seconds, step_seconds):
        samples.append((start_seconds, end_seconds, step_seconds))
        return [{'id': f'F{t:06d}', 'time_seconds': float(t), 'path': f'frames/F{t:06d}.jpg'}
                for t in range(int(start_seconds), int(end_seconds), step_seconds)]
    monkeypatch.setattr(analysis, 'sample_frames', sample)
    monkeypatch.setattr(analysis, 'contact_sheets', lambda frames, job: [job / 'sheet.jpg'])
    def saved(prompt, images, schema, output_path, *, timeout):
        if schema.name == 'candidate-schema.json':
            result = {'candidates': [{'start_frame_id': 'F000010', 'evidence_frame_id': 'F000070', 'end_frame_id': 'F000150', 'score': 5, 'description': 'Long fight'}], 'notes': []}
        else:
            result = {'clips': [], 'notes': []}
        output_path.write_text(json.dumps(result), encoding='utf-8')
    monkeypatch.setattr(analysis, 'run_codex', saved)
    assert analysis.analyze_full(video, tmp_path / 'job', tmp_path / 'review.csv', context=AnalysisContext()) == 0
    assert samples == [(0, 200.0, 5), (25.0, 115.0, 1)]


def test_note_change_invalidates_both_passes(full_run):
    run, job, output, calls, context = full_run
    assert run() == 1
    context.note = 'A new session note'
    assert run() == 1
    assert len(calls) == 4
    assert all('A new session note' in prompt for prompt, _ in calls[2:])


def test_partial_csv_contains_successful_refinement(full_run, monkeypatch):
    run, job, output, calls, context = full_run
    fixtures = Path(__file__).parent / 'fixtures'
    overview = json.loads((fixtures / 'overview.json').read_text(encoding='utf-8-sig'))
    first = json.loads((fixtures / 'refinements.json').read_text(encoding='utf-8-sig'))[0]
    def saved(prompt, images, schema, output_path, *, timeout):
        calls.append((prompt, schema.name))
        result = overview if schema.name == 'candidate-schema.json' else first
        output_path.write_text(json.dumps(result), encoding='utf-8')
    monkeypatch.setattr(analysis, 'run_codex', saved)
    output.write_text('protected final', encoding='utf-8')
    with pytest.raises(RuntimeError, match='budget'):
        run(budget=2)
    with (output.parent / 'review.partial.csv').open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert [row['title'] for row in rows] == ['First']
    assert output.read_text(encoding='utf-8') == 'protected final'
    assert len(calls) == 2


def test_interruption_writes_partial_and_stops_requests(full_run, monkeypatch):
    run, job, output, calls, context = full_run
    original = analysis.run_codex
    def interrupted(prompt, images, schema, output_path, *, timeout):
        if calls:
            calls.append((prompt, schema.name))
            raise KeyboardInterrupt
        return original(prompt, images, schema, output_path, timeout=timeout)
    monkeypatch.setattr(analysis, 'run_codex', interrupted)
    output.write_text('existing final', encoding='utf-8')
    with pytest.raises(RuntimeError, match='interrupted'):
        run()
    assert output.read_text(encoding='utf-8') == 'existing final'
    assert (output.parent / 'review.partial.csv').exists()
    assert len(calls) == 2
    coverage = json.loads((job / 'coverage.json').read_text(encoding='utf-8'))
    assert coverage['attempts'] == 2 and coverage['refinement']['missing']


def test_offline_full_cli_runs_both_passes_with_saved_responses(tmp_path, monkeypatch):
    import subprocess
    import sys
    from autoclip.cli import main
    video = tmp_path / 'short.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=160x90:rate=2', '-t', '8', '-pix_fmt', 'yuv420p', str(video)], check=True)
    (tmp_path / 'clipd-profile.toml').write_text('game = "Test game"\nhighlights = "Finish"\nhook_style = "Playful"\nhook_examples = ["Sample hook"]\n', encoding='utf-8')
    job, output = tmp_path / 'job', tmp_path / 'review.csv'
    calls = []
    real_run = subprocess.run
    fixtures = Path(__file__).parent / 'fixtures'
    def fake_subprocess(args, **kwargs):
        if str(args[0]) != 'codex':
            return real_run(args, **kwargs)
        calls.append(kwargs['input'])
        fixture = fixtures / ('overview-short.json' if len(calls) == 1 else 'refine-short.json')
        Path(args[args.index('--output-last-message') + 1]).write_bytes(fixture.read_bytes())
        return subprocess.CompletedProcess(args, 0, '', '')
    monkeypatch.setattr(subprocess, 'run', fake_subprocess)
    monkeypatch.setattr(sys, 'argv', ['autoclip', 'analyze', str(video), '--job-dir', str(job), '--csv', str(output), '--mode', 'full', '--note', 'The final round'])
    assert main() == 0
    with output.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert [(row['start_seconds'], row['evidence_seconds'], row['end_seconds'], row['hook']) for row in rows] == [('0.0', '3.0', '7.0', 'A hook')]
    assert len(calls) == 2 and all('Test game' in prompt and 'The final round' in prompt for prompt in calls)
    assert 'Sample hook' not in calls[0] and 'Sample hook' in calls[1]


def test_equal_scores_are_ranked_by_earlier_evidence(full_run, monkeypatch):
    run, job, output, calls, context = full_run
    fixtures = Path(__file__).parent / 'fixtures'
    overview = json.loads((fixtures / 'overview.json').read_text(encoding='utf-8-sig'))
    refinements = json.loads((fixtures / 'refinements.json').read_text(encoding='utf-8-sig'))
    refinements[0]['clips'][0]['score'] = 5
    def saved(prompt, images, schema, output_path, *, timeout):
        calls.append((prompt, schema.name))
        response = overview if schema.name == 'candidate-schema.json' else refinements[len(calls) - 2]
        output_path.write_text(json.dumps(response), encoding='utf-8')
    monkeypatch.setattr(analysis, 'run_codex', saved)
    assert run() == 2
    with output.open(encoding='utf-8-sig', newline='') as stream:
        assert [row['title'] for row in csv.DictReader(stream)] == ['First', 'Second']


def test_shortlist_keeps_at_most_eight_best_candidates():
    candidates = [{'start_seconds': i * 30, 'end_seconds': i * 30 + 20,
                   'evidence_frame_id': f'F{i:06d}', 'description': f'Event {i}',
                   'score': 5 if i == 9 else 4} for i in range(10)]
    selected = analysis.shortlist_candidates(candidates)
    assert len(selected) == 8
    assert selected[0] == candidates[9]
    assert candidates[7] not in selected and candidates[8] not in selected


def test_full_analysis_never_overwrites_source_recording(tmp_path, monkeypatch):
    from autoclip.profiles import AnalysisContext
    video = tmp_path / 'recording.mp4'
    video.write_bytes(b'original recording')
    monkeypatch.setattr(analysis, 'probe_duration', lambda path: 10.0)
    with pytest.raises(ValueError, match='source'):
        analysis.analyze_full(video, tmp_path / 'job', video, context=AnalysisContext())
    assert video.read_bytes() == b'original recording'


def test_unknown_codex_model_does_not_reuse_cross_run_cache(full_run, tmp_path):
    run, job, output, calls, context = full_run
    (tmp_path / 'codex-home' / 'config.toml').write_text('', encoding='utf-8')
    assert run() == 1
    assert run() == 1
    assert len(calls) == 4
