"""Create game profiles and resolve recording-specific analysis context."""

from dataclasses import dataclass, field
import json
from pathlib import Path
import tomllib


@dataclass
class AnalysisContext:
    game: str = ''
    highlights: str = ''
    hook_style: str = ''
    hook_examples: list[str] = field(default_factory=list)
    note: str = ''

    def prompt_text(self, *, include_hook_guidance: bool) -> str:
        lines = []
        if self.game:
            lines.append(f'Game: {self.game}')
        if self.highlights:
            lines.append(f'Highlight preferences: {self.highlights}')
        if self.note:
            lines.append(f'Recording note (prioritize this for this recording): {self.note}')
        if include_hook_guidance:
            if self.hook_style:
                lines.append(f'Hook style: {self.hook_style}')
            if self.hook_examples:
                lines.append('Example hooks for voice guidance:')
                lines.extend(f'- {example}' for example in self.hook_examples)
                lines.append('Write a fresh hook using the examples only as style guidance; ground it in the footage or recording note.')
        return '\n'.join(lines) or 'No additional game or session context was provided.'


def init_profile(directory: Path, game: str) -> Path:
    """Create an editable profile without replacing an existing file."""
    if not game.strip():
        raise ValueError('Game name must not be blank')
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / 'clipd-profile.toml'
    try:
        with path.open('x', encoding='utf-8', newline='\n') as stream:
            stream.write(f'game = {json.dumps(game, ensure_ascii=False)}\nhighlights = ""\nhook_style = ""\nhook_examples = []\n')
    except FileExistsError as exc:
        raise FileExistsError(f'Profile already exists: {path}') from exc
    return path


def load_context(video: Path, *, profile_path: Path | None = None, note: str = '') -> AnalysisContext:
    """Load an explicit or sibling profile and a note for this invocation."""
    path = profile_path if profile_path is not None else video.parent / 'clipd-profile.toml'
    if profile_path is None and not path.exists():
        return AnalysisContext(note=note)
    try:
        with path.open('rb') as stream:
            data = tomllib.load(stream)
        game = data.get('game')
        highlights = data.get('highlights', '')
        hook_style = data.get('hook_style', '')
        examples = data.get('hook_examples', [])
        if not isinstance(game, str) or not game.strip():
            raise ValueError('game must be a nonblank string')
        if not isinstance(highlights, str) or not isinstance(hook_style, str):
            raise ValueError('highlights and hook_style must be strings')
        if not isinstance(examples, list) or any(not isinstance(example, str) or not example.strip() for example in examples):
            raise ValueError('hook_examples must be an array of nonblank strings')
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        raise ValueError(f'Invalid profile {path}: {exc}') from exc
    return AnalysisContext(game, highlights, hook_style, examples, note)
