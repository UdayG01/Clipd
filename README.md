# Clipd

Clipd is a local video clipping project for turning recordings into vertical shorts, starting with gameplay. The current `autoclip` CLI prepares timestamped video frames offline and leaves the original recording intact. It also converts manually produced highlight analysis into an editable review CSV. Vertical rendering is planned next.

Use [uv](https://docs.astral.sh/uv/getting-started/installation/) for setup and development, with FFmpeg and FFprobe on `PATH`. The wrapper supports Python 3.11 or newer and uses Python 3.13 for development.

From PowerShell, clone the repository and sync its locked dependencies:

```powershell
git clone https://github.com/UdayG01/Clipd.git
Set-Location Clipd
uv sync --locked
```

Prepare a local recording:

```powershell
uv run --locked autoclip prepare "C:\path to\sample.mp4" --job-dir ".\work\pilot"
```

The command prints the path to `frames.json`. The manifest contains the recording duration and frame IDs, source times in seconds, and JPEG paths relative to the manifest. Frames are sampled every two seconds beginning at zero. Choose a new job folder for each recording; rerunning in the same folder can overwrite its frames and manifest.

Use `prompts/codex-highlights.md` with the ordered frames and manifest in a Codex session. Save its JSON response locally, then convert it:

```powershell
uv run --locked autoclip import-analysis .\work\pilot\analysis.json --frames .\work\pilot\frames.json --csv .\work\pilot\highlights.csv
```

Open the CSV in Excel to review the suggested source-time boundaries and copy. Set `include` to `no` to exclude a row; `burn_hook` defaults to `no`. Both flags accept yes or no, regardless of case. Clip IDs must be unique and use only letters, digits, underscores, and hyphens. Ranges must be 0.5–90 seconds, with a duration reason required above 60 seconds. The evidence time documents the model's selection and need not remain inside a user-trimmed range. An empty result produces a header-only CSV. Import validates all suggestions before writing, and rerunning it replaces the review CSV, so preserve any edits first.

The project-root `recordings/`, `work/`, and `exports/` folders are ignored by Git for local media and generated files.

Run the automated tests with:

```powershell
uv run --locked pytest -q
```
