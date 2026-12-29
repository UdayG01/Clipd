"""Run a signed-in Codex CLI request with image evidence."""

from pathlib import Path
import subprocess


def run_codex(prompt: str, images: list[Path], schema_path: Path, output_path: Path, *, timeout: float) -> None:
    command = ['codex', 'exec', '--sandbox', 'read-only', '--skip-git-repo-check',
               '--output-schema', str(schema_path.resolve()), '--output-last-message', str(output_path.resolve())]
    for image in images:
        command.extend(['--image', str(image.resolve())])
    command.append('-')
    try:
        result = subprocess.run(command, input=prompt, capture_output=True, text=True, encoding='utf-8', timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f'Codex analysis could not start or timed out: {exc}. Check Codex installation and sign-in.') from exc
    (output_path.parent / 'codex.log').write_text(result.stderr, encoding='utf-8')
    if result.returncode:
        raise RuntimeError(f'Codex analysis failed (exit {result.returncode}): {result.stderr.strip()}. Check Codex sign-in.')
    if not output_path.is_file():
        raise RuntimeError('Codex analysis failed: no response was written')
