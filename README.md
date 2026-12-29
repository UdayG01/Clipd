# Clipd

Clipd is a local video clipping project for turning recordings into vertical shorts, starting with gameplay. The `autoclip` CLI analyzes short recordings with Codex or converts manual analysis into a review CSV, and renders selected clips offline while leaving the original recording intact.

Use [uv](https://docs.astral.sh/uv/getting-started/installation/) for setup and development, with FFmpeg and FFprobe on `PATH`. The wrapper supports Python 3.11 or newer and uses Python 3.13 for development.

From PowerShell, clone the repository and sync its locked dependencies:

```powershell
git clone https://github.com/UdayG01/Clipd.git
Set-Location Clipd
uv sync --locked
```

## Set up a folder for each game

From the Clipd checkout, create a folder under `recordings/` and open its profile in a text editor:

```powershell
New-Item -ItemType Directory -Force -Path ".\recordings\Dragon Ball Sparking Zero"
notepad ".\recordings\Dragon Ball Sparking Zero\clipd-profile.toml"
```

If Save As opens in Notepad, choose **All files** so the name stays `clipd-profile.toml`. Use `highlights` for the moments you want to find, `hook_style` for how the on-screen text should sound, and optional `hook_examples` for lines that capture your voice:

```toml
game = "Dragon Ball: Sparking! ZERO"
highlights = "Clean combos, close comebacks, and unexpected exchanges."
hook_style = "Playful and short, written for fans of the game."
hook_examples = [
  "That last hit was personal.",
  "I had no business winning that.",
  "When your opponent makes it a show.",
]
```

Two or three varied examples are enough. Try one for a big finish, one for a comeback, and one for an entertaining exchange. Ask Codex to write a fresh hook in that voice and ground it in the footage or your recording note.

Put your recordings beside that file. The examples below use `recordings/Dragon Ball Sparking Zero/match.mp4`. Repeat the setup once per game. Clipd ignores the checkout's `recordings/`, `work/`, and `exports/` folders in Git.

## Analyze a short recording with Codex

Install the Codex CLI, sign in with your ChatGPT account, and keep FFmpeg and FFprobe on `PATH`. Run this command from the checkout with a fresh job folder:

```powershell
uv run --locked autoclip analyze ".\sample_data\test_video.mp4" --job-dir ".\work\task-4-pilot\my-run" --csv ".\work\task-4-pilot\my-run\highlights.csv" --mode pilot --budget 1
```

Replace the video and folder paths with your own. Pilot mode extracts frames every two seconds and makes one Codex request using your existing sign-in. It asks for at most one highlight. The job folder contains `frames.json`, the sampled JPEGs, `analysis.json`, and `codex.log`. The CSV contains zero or one editable suggestion; a header-only CSV means no highlight was proposed. On failure the command reports the error and leaves any existing review CSV intact. A successful run replaces the specified CSV, so use a new path if you want to keep previous edits.

The pilot instructions and response schema ship with Clipd; you do not need to supply a prompt or schema. The instructions ask for a short, punchy hook and allow a relevant emoji. The model chooses the final wording.

Open the CSV in Excel to review the suggested times and copy. Analysis does not render or upload a clip. The automatic pilot does not yet read game profiles or recording notes. The manual workflow remains available below.

## Prepare and review a recording manually

Set the source path and a fresh job folder for this recording, then extract its frames:

```powershell
$clipVideo = ".\recordings\Dragon Ball Sparking Zero\match.mp4"
$clipJob = ".\work\dragon-ball-match"
$clipCsv = Join-Path $clipJob "highlights.csv"
uv run --locked autoclip prepare $clipVideo --job-dir $clipJob
```

The command prints the path to `frames.json`, which maps the JPEGs to their times in the original video. Frames are sampled every two seconds. Give Codex the ordered JPEGs and the manifest, paste in your profile text, and add a note if this session has a specific story, such as “Prioritize the moment I turn the fight around.”

Ask Codex to suggest one highlight with a setup and payoff, using only frame IDs in the supplied manifest. Request a short, punchy hook grounded in the footage, optionally with one relevant emoji. Ask for JSON in the shape of the [example response](tests/fixtures/analysis.json), including a title, an on-screen hook, an upload description, and a reason. Save the answer as `analysis.json` in the job folder, then convert it:

```powershell
uv run --locked autoclip import-analysis "$clipJob\analysis.json" --frames "$clipJob\frames.json" --csv $clipCsv
```

Open `highlights.csv` in Excel. Edit the start and end times, hook, and upload description. Set `include` to `no` to skip a row, or set `burn_hook` to `yes` to add on-screen text. Both flags accept `yes` and `no` regardless of case. Keep the clip IDs unique and use letters, digits, underscores, or hyphens. Clip ranges must be 0.5–90 seconds, with a reason required above 60 seconds. The evidence time is a reference for reviewing the pick. An empty result produces a header-only CSV. Save any edits before rerunning the import, which replaces the CSV.

## Render reviewed clips

Set up the separately managed renderer once, using Python 3.13 and the pinned release:

```powershell
git clone --branch v1.8.3 --depth 1 https://github.com/zhouxiaoka/autoclip.git .deps/zhou-autoclip
uv venv --python 3.13 .deps/zhou-autoclip/.venv
uv pip install --python .deps/zhou-autoclip/.venv/Scripts/python.exe -r .deps/zhou-autoclip/requirements.txt
```

The tested upstream commit is `d29c1b008e3b0dfc75d514b98b1c07604428dc33`, with Python 3.13.9. Its optional OpenCV/YuNet framing runtime must remain absent so that gameplay is not speaker-tracked. The plain render uses upstream's `classic` blur layout. The selected source audio is restored after rendering to avoid upstream loudness normalization. Hooks are displayed in uppercase, with a condensed Impact font and optional color emoji on a compact light card above the gameplay. The renderer environment's Pillow package and the Windows Impact and Segoe UI Emoji fonts create the card; FFmpeg overlays it. The CSV and text sidecar retain your original wording and capitalization. No model calls are made during rendering.

With the variables from the review example, render into a new output folder:

```powershell
$clipRendererPython = ".\.deps\zhou-autoclip\.venv\Scripts\python.exe"
uv run --locked autoclip render $clipVideo --csv $clipCsv --out ".\exports\dragon-ball-match" --autoclip-python $clipRendererPython --work-dir "$clipJob\render"
```

Each selected row produces a vertical MP4 and a UTF-8 text file with the suggested copy. Existing exports are not overwritten. Review the MP4 and upload it manually.

## Planned workflow with automatic profile loading

The commands in this section describe planned analysis features. The automatic pilot and manual workflow above work in the current version; automatic profile loading is planned.

To set up a new game, `profile init` will create the folder and an editable profile. Open the file, fill in your preferences, and put recordings beside it:

```powershell
uv run --locked autoclip profile init ".\recordings\Dragon Ball Sparking Zero" --game "Dragon Ball: Sparking! ZERO"
notepad ".\recordings\Dragon Ball Sparking Zero\clipd-profile.toml"
```

Use the `$clipVideo`, `$clipJob`, and `$clipCsv` variables from the manual example. Choose a fresh job folder and CSV path if you already reviewed the manual result. Analyze a short recording and optionally add a note for this run:

```powershell
uv run --locked autoclip analyze $clipVideo --job-dir $clipJob --csv $clipCsv --mode pilot --budget 1 --note "Prioritize the moment I turn the fight around."
```

Clipd will look beside the video for `clipd-profile.toml`. For recordings stored in a session subfolder or elsewhere, append `--profile ".\recordings\Dragon Ball Sparking Zero\clipd-profile.toml"`. Leave out `--note` when the profile is enough. A note applies to that recording's analysis and stays separate from the saved profile.

Review the resulting CSV as described above. Once the local renderer is set up, run the export with the original recording and the edited CSV:

```powershell
$clipRendererPython = ".\.deps\zhou-autoclip\.venv\Scripts\python.exe"
uv run --locked autoclip render $clipVideo --csv $clipCsv --out ".\exports\dragon-ball-match" --autoclip-python $clipRendererPython --work-dir "$clipJob\render"
```

The export folder will contain a vertical MP4 and a text file with the suggested copy for each selected clip. Review the MP4 and upload it manually.

## Run the tests

```powershell
$env:AUTOCLIP_RENDERER_PYTHON = (Resolve-Path ".\.deps\zhou-autoclip\.venv\Scripts\python.exe").Path
uv run --locked pytest -q
```
