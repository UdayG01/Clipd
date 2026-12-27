import csv
import array
import json
import os
from pathlib import Path
import subprocess

import pytest

from autoclip.clips import COLUMNS
from autoclip.render import render_review


pytestmark = pytest.mark.integration


def run(*args):
    return subprocess.run(args, check=True, capture_output=True).stdout


@pytest.mark.parametrize('audio', [False, True])
def test_vertical_render_preserves_edges_timing_and_audio(tmp_path, audio):
    python = Path(os.environ['AUTOCLIP_RENDERER_PYTHON'])
    source = tmp_path / 'source.mp4'
    args = ['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
            'color=black:s=320x180:r=10:d=8', '-vf',
            "drawbox=x=0:y=0:w=20:h=180:color=red:t=fill,drawbox=x=300:y=0:w=20:h=180:color=blue:t=fill,drawbox=x=20:y=0:w=280:h=180:color=green:t=fill:enable='between(t,2,6)'", '-c:v', 'libx264']
    if audio:
        args[7:7] = ['-f', 'lavfi', '-i', 'sine=frequency=440:duration=8']
    run(*args, str(source))
    review = tmp_path / 'review.csv'
    row = dict(zip(COLUMNS, ['a', 2, 7, 4, 4, 'Title', 'A strong hook', 'Copy', '', '', 'yes', 'no']))
    with review.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS); writer.writeheader(); writer.writerow(row)
    [output] = render_review(source, review, tmp_path / 'out', autoclip_python=python, work_dir=tmp_path / 'work')
    data = json.loads(run('ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(output)))
    video = next(s for s in data['streams'] if s['codec_type'] == 'video')
    assert (video['width'], video['height'], video['codec_name']) == (1080, 1920, 'h264')
    assert abs(float(data['format']['duration']) - 5) < .12
    assert any(s['codec_type'] == 'audio' for s in data['streams']) == audio
    if audio:
        def level(path, start):
            raw = run('ffmpeg', '-v', 'error', '-ss', str(start), '-t', '1', '-i', str(path), '-vn', '-ac', '1', '-ar', '48000', '-f', 's16le', '-')
            samples = array.array('h', raw)
            return (sum(s*s for s in samples) / len(samples)) ** .5
        assert abs(level(output, .5) / level(source, 2.5) - 1) < .12
    def pixels(t):
        return run('ffmpeg', '-v', 'error', '-ss', str(t), '-i', str(output), '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-')
    first, last = pixels(.1), pixels(4.8)
    def pixel(frame, x, y):
        i = (y * 1080 + x) * 3
        return tuple(frame[i:i+3])
    assert pixel(first, 20, 960)[0] > 150
    assert pixel(first, 1060, 960)[2] > 150
    assert pixel(first, 540, 960)[1] > 70
    assert max(pixel(last, 540, 960)) < 50


def test_hook_card_stays_above_gameplay(tmp_path):
    python = Path(os.environ['AUTOCLIP_RENDERER_PYTHON'])
    source = tmp_path / 'source.mp4'
    run('ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=320x180:r=10:d=3',
        '-f', 'lavfi', '-i', 'sine=frequency=440:duration=3', '-vf',
        'drawbox=x=0:y=0:w=20:h=180:color=red:t=fill,drawbox=x=300:y=0:w=20:h=180:color=blue:t=fill',
        '-c:v', 'libx264', '-c:a', 'aac', str(source))
    outputs = []
    for hook in ('no', 'yes'):
        review = tmp_path / f'{hook}.csv'
        with review.open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS); writer.writeheader()
            writer.writerow(dict(zip(COLUMNS, ['a', 0, 2, 1, 4, 'Title', 'A strong hook', 'Copy', '', '', 'yes', hook])))
        outputs.extend(render_review(source, review, tmp_path / hook, autoclip_python=python, work_dir=tmp_path / f'work-{hook}'))
    for t in (0, 1):
        frames = [run('ffmpeg', '-v', 'error', '-ss', str(t), '-i', str(p), '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-') for p in outputs]
        def sample(frame, x, y):
            return frame[(y*1080+x)*3]
        assert sample(frames[0], 300, 350) < 50
        assert sample(frames[1], 300, 350) > 180
        assert sample(frames[1], 300, 700) < 50
        for frame in frames:
            left = (960*1080+20)*3
            right = (960*1080+1060)*3
            assert frame[left] > 150
            assert frame[right+2] > 150
    for output in outputs:
        data = json.loads(run('ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(output)))
        assert abs(float(data['format']['duration']) - 2) < .12
        assert any(s['codec_type'] == 'audio' for s in data['streams'])
        def level(path):
            raw = run('ffmpeg', '-v', 'error', '-ss', '0.5', '-t', '1', '-i', str(path), '-vn', '-ac', '1', '-ar', '48000', '-f', 's16le', '-')
            samples = array.array('h', raw)
            return (sum(s*s for s in samples) / len(samples)) ** .5
        assert abs(level(output) / level(source) - 1) < .12


def test_hook_renders_colored_emoji_on_a_compact_card(tmp_path):
    python = Path(os.environ['AUTOCLIP_RENDERER_PYTHON'])
    source = tmp_path / 'source.mp4'
    run('ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=320x180:r=10:d=2', '-c:v', 'libx264', str(source))
    review = tmp_path / 'review.csv'
    with review.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS); writer.writeheader()
        writer.writerow(dict(zip(COLUMNS, ['a', 0, 1, 0, 4, 'Title', 'LAST HIT 🔥', 'Copy', '', '', 'yes', 'yes'])))
    [output] = render_review(source, review, tmp_path / 'out', autoclip_python=python, work_dir=tmp_path / 'work')
    frame = run('ffmpeg', '-v', 'error', '-i', str(output), '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-')
    orange = 0
    for y in range(220, 600):
        for x in range(1080):
            i = (y * 1080 + x) * 3
            r, g, b = frame[i:i+3]
            orange += r > 180 and 55 < g < 210 and b < 80
    assert orange > 100, 'emoji should be rendered in color'
    assert frame[(350 * 1080 + 95) * 3] < 50, 'short hooks should not use a full-width card'
    assert 'LAST HIT 🔥' in output.with_suffix('.txt').read_text(encoding='utf-8')


def test_hook_art_accepts_a_line_break_and_stays_above_gameplay(tmp_path):
    hook = tmp_path / 'hook.txt'
    hook.write_text('FIRST LINE\nSECOND LINE 🔥', encoding='utf-8')
    card = tmp_path / 'card.png'
    script = Path(__file__).resolve().parents[1] / 'src/autoclip/card.py'
    result = subprocess.run([os.environ['AUTOCLIP_RENDERER_PYTHON'], str(script), str(hook), str(card)], capture_output=True)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    pixels = run('ffmpeg', '-v', 'error', '-i', str(card), '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-')
    assert max(pixels[(600*1080)*4+3::4]) == 0


def test_hook_wraps_at_word_boundaries():
    script = Path(__file__).resolve().parents[1] / 'src/autoclip/card.py'
    program = ("import importlib.util,json; "
               f"s=importlib.util.spec_from_file_location('card', {str(script)!r}); "
               "m=importlib.util.module_from_spec(s); s.loader.exec_module(m); "
               "print(json.dumps(m.wrap_hook('THAT LAST HIT WAS PERSONAL', len, 10)))")
    result = subprocess.run([os.environ['AUTOCLIP_RENDERER_PYTHON'], '-c', program], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == ['THAT LAST', 'HIT WAS', 'PERSONAL']
