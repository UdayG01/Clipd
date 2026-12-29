import subprocess
import sys
import tomllib
from pathlib import Path

import pytest


def run_init(directory, game):
    return subprocess.run([sys.executable, '-m', 'autoclip.cli', 'profile', 'init', str(directory), '--game', game], capture_output=True, text=True)


def test_profile_init_creates_folder_and_editable_template(tmp_path):
    folder = tmp_path / 'test folder'
    result = run_init(folder, 'Dragon Ball: Sparking! ZERO')
    path = folder / 'clipd-profile.toml'
    assert result.returncode == 0, result.stderr
    assert str(path) in result.stdout
    assert tomllib.loads(path.read_text(encoding='utf-8')) == {'game': 'Dragon Ball: Sparking! ZERO', 'highlights': '', 'hook_style': '', 'hook_examples': []}


def test_profile_init_preserves_existing_profile_and_recording(tmp_path):
    folder = tmp_path / 'game'
    folder.mkdir()
    profile = folder / 'clipd-profile.toml'
    profile.write_bytes(b'existing profile')
    video = folder / 'recording.mp4'
    video.write_bytes(b'recording')
    result = run_init(folder, 'Game')
    assert result.returncode != 0
    assert str(profile) in result.stderr
    assert profile.read_bytes() == b'existing profile'
    assert video.read_bytes() == b'recording'


def test_profile_init_rejects_blank_game(tmp_path):
    result = run_init(tmp_path / 'game', '  ')
    assert result.returncode != 0
    assert 'game name' in result.stderr.lower()
    assert not (tmp_path / 'game' / 'clipd-profile.toml').exists()


def test_load_context_reuses_sibling_profile_with_a_fresh_note(tmp_path):
    from autoclip.profiles import load_context
    (tmp_path / 'clipd-profile.toml').write_text('game = "A game"\nhighlights = "Combos"\nhook_style = "Playful"\nhook_examples = ["First", "Second"]\n', encoding='utf-8')
    first = load_context(tmp_path / 'one.mp4', note='First session')
    second = load_context(tmp_path / 'two.mp4')
    assert first.game == second.game == 'A game'
    assert first.note == 'First session' and second.note == ''
    assert first.hook_examples == ['First', 'Second']
    assert 'First session' in first.prompt_text(include_hook_guidance=True)
    assert 'First session' not in second.prompt_text(include_hook_guidance=True)
    overview = first.prompt_text(include_hook_guidance=False)
    assert 'Combos' in overview and 'First session' in overview
    assert 'Playful' not in overview and 'First' not in overview.replace('First session', '')


def test_explicit_profile_takes_priority(tmp_path):
    from autoclip.profiles import load_context
    (tmp_path / 'clipd-profile.toml').write_text('game = "Sibling"', encoding='utf-8')
    chosen = tmp_path / 'chosen.toml'
    chosen.write_text('game = "Explicit"', encoding='utf-8')
    assert load_context(tmp_path / 'video.mp4', profile_path=chosen).game == 'Explicit'


def test_no_profile_uses_defaults_and_accepts_a_note(tmp_path):
    from autoclip.profiles import load_context
    context = load_context(tmp_path / 'video.mp4', note='A fresh note')
    assert context.game == '' and context.hook_examples == []
    assert 'A fresh note' in context.prompt_text(include_hook_guidance=True)


def test_profile_without_hook_examples_uses_existing_hook_style(tmp_path):
    from autoclip.profiles import load_context
    (tmp_path / 'clipd-profile.toml').write_text('game = "Game"\nhook_style = "Playful"', encoding='utf-8')
    context = load_context(tmp_path / 'video.mp4')
    assert context.hook_examples == []
    assert 'Playful' in context.prompt_text(include_hook_guidance=True)


@pytest.mark.parametrize('content', [
    'game = " "', 'game = 42', 'highlights = "x"', 'game = "Game"\nhighlights = 4',
    'game = "Game"\nhook_style = 4', 'game = "Game"\nhook_examples = "example"',
    'game = "Game"\nhook_examples = [42]', 'game = "Game"\nhook_examples = [" "]',
    'game = [',
])
def test_invalid_profile_names_file(tmp_path, content):
    from autoclip.profiles import load_context
    profile = tmp_path / 'clipd-profile.toml'
    profile.write_text(content, encoding='utf-8')
    with pytest.raises((ValueError, OSError), match='clipd-profile.toml'):
        load_context(tmp_path / 'video.mp4')


def test_missing_explicit_profile_names_file(tmp_path):
    from autoclip.profiles import load_context
    profile = tmp_path / 'missing.toml'
    with pytest.raises((ValueError, OSError), match='missing.toml'):
        load_context(tmp_path / 'video.mp4', profile_path=profile)
