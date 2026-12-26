# Clipd

Clipd is a local video clipping project for turning recordings into vertical shorts, starting with gameplay. The current `autoclip` CLI prepares timestamped video frames offline and leaves the original recording intact. Highlight selection, CSV review, and vertical rendering are planned next.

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

The project-root `recordings/`, `work/`, and `exports/` folders are ignored by Git for local media and generated files.

Run the automated tests with:

```powershell
uv run --locked pytest -q
```
