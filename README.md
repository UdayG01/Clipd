# Clipd

Clipd is a local video clipping project for turning recordings into vertical shorts, starting with gameplay. The `autoclip` CLI analyzes recordings with Codex or converts manual analysis into a review CSV, and renders selected clips offline while leaving the original recording intact.

Use [uv](https://docs.astral.sh/uv/getting-started/installation/) for setup and development, with FFmpeg and FFprobe on `PATH`. The wrapper supports Python 3.11 or newer and uses Python 3.13 for development.

From PowerShell, clone the repository and sync its locked dependencies:

```powershell
git clone https://github.com/UdayG01/Clipd.git
Set-Location Clipd
uv sync --locked
```

## Set up a folder for each game

Create a game folder and an editable profile once, then open it in Notepad:

```powershell
uv run --locked autoclip profile init ".\recordings\Dragon Ball Sparking Zero" --game "Dragon Ball: Sparking! ZERO"
notepad ".\recordings\Dragon Ball Sparking Zero\clipd-profile.toml"
```

Fill in `highlights` for moments you want to find and `hook_style` for the voice of the on-screen text. Optionally add two or three `hook_examples` as style guidance. Clipd asks Codex to write a fresh hook grounded in the footage or recording note. The profile template leaves these values empty until you edit them. Profile initialization does not overwrite an existing profile or recording.

For example, the editable fields can look like this:

```toml
highlights = "Clean combos and close comebacks."
hook_style = "Playful and short."
hook_examples = ["That last hit was personal.", "I had no business winning that."]
```

Place recordings beside the profile. Clipd automatically reads the profile next to the video. For a recording in a different directory, pass `--profile` with the profile path. Without a profile, Clipd uses its normal analysis instructions. An invalid profile is reported before analysis starts.

## Analyze a short recording with Codex

Install the Codex CLI, sign in with your ChatGPT account, and keep FFmpeg and FFprobe on `PATH`. For the local sample video and its adjacent profile, run this with a fresh job folder:

```powershell
uv run --locked autoclip analyze ".\sample_data\test_video.mp4" --job-dir ".\work\sparking-zero-profile" --csv ".\work\sparking-zero-profile\highlights.csv" --mode pilot --budget 1 --note "Prioritize a clean combo with a satisfying finish."
```

The sample video and its profile are local files and are not included in the repository. To use the render command below with this sample, set:

```powershell
$clipVideo = ".\sample_data\test_video.mp4"
$clipJob = ".\work\sparking-zero-profile"
$clipCsv = Join-Path $clipJob "highlights.csv"
```

For your own recording, set these paths and run analysis:

```powershell
$clipVideo = ".\recordings\Dragon Ball Sparking Zero\match.mp4"
$clipJob = ".\work\dragon-ball-match"
$clipCsv = Join-Path $clipJob "highlights.csv"
uv run --locked autoclip analyze $clipVideo --job-dir $clipJob --csv $clipCsv --mode pilot --budget 1 --note "Prioritize the moment I turn the fight around."
```

The optional `--note` applies only to that run and takes priority when it describes what to look for. To use a profile stored elsewhere, add `--profile ".\recordings\Dragon Ball Sparking Zero\clipd-profile.toml"`. Omit either option when it is not needed.

Analysis samples frames every two seconds and makes one Codex request for at most one highlight. The job folder contains `frames.json`, the sampled JPEGs, `analysis.json`, and `codex.log`. The CSV contains zero or one editable suggestion; a header-only CSV means no highlight was proposed. On failure the command reports the error and leaves an existing review CSV intact. A successful run replaces the specified CSV, so use a new path if you want to keep previous edits.

The instructions and response schema ship with Clipd; you do not need to supply them. Open the CSV in Excel to review the suggested times and copy. Analysis does not render or upload a clip. The manual workflow remains available below.

## Analyze a full recording with Codex

Use the same setup and a separate job folder for each recording. For example:

```powershell
$clipVideo = ".\recordings\Dragon Ball Sparking Zero\match.mp4"
$clipJob = ".\work\dragon-ball-full"
$clipCsv = Join-Path $clipJob "highlights.csv"
uv run --locked autoclip analyze $clipVideo --job-dir $clipJob --csv $clipCsv --mode full
```

Full mode samples the entire recording every five seconds in overlapping five-minute batches. It then samples up to eight promising windows every second to choose cuts and write hooks and upload copy. It ranks scores 4–5 and writes at most five suggestions; a header-only CSV means none qualified. Times in the CSV refer to the original recording. Review the CSV and edit it before rendering.

The default budget is 24 Codex request attempts across both passes. Override either limit for one run, for example:

```powershell
uv run --locked autoclip analyze $clipVideo --job-dir $clipJob --csv $clipCsv --mode full --max-clips 3 --budget 16 --note "Look for close comebacks."
```

The adjacent game profile and optional `--profile` and `--note` work as in pilot mode. Highlight preferences and the note guide both passes; hook style and examples guide refinement. The job folder keeps labeled evidence, successful cached responses, and `coverage.json`. When Codex has an explicit top-level `model` in its `config.toml`, repeating the command with the same job folder resumes matching successful requests; attempts from earlier runs do not count against the new run's budget. If no model is explicitly configured, Clipd cannot identify the effective default reliably and does not reuse cached responses across runs. Configure a model in Codex before starting if you need resume. Changes to the recording, context, prompt, schema, or Codex configuration invalidate affected cached results. A successful run replaces the chosen CSV, so choose a new path to preserve edits.

If a request fails or the budget is exhausted, the command reports covered and missing windows and writes available results to `highlights.partial.csv`, leaving any existing `highlights.csv` untouched. Inspect `coverage.json`, then rerun with the same paths and a suitable budget to resume. An incomplete run can have a header-only partial CSV. Analysis makes Codex requests only when you run the command; it does not render or upload clips.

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

## Run the tests

```powershell
$env:AUTOCLIP_RENDERER_PYTHON = (Resolve-Path ".\.deps\zhou-autoclip\.venv\Scripts\python.exe").Path
uv run --locked pytest -q
```
