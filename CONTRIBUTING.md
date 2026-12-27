# Contributing to Roodini

Roodini includes a [PhotoCraft companion](photocraft/) and a GIMP 3 plug-in. Both use Python. The GIMP plug-in folder is
`gimp-roodini/`: the entry point `gimp-roodini.py` and the package
`roodini/`. Everything except `roodini/gimp_io.py` and the entry point
is GIMP-free and covered by unit tests that run on any Python 3.10 or newer.

## Quick checks before every commit

From the repository root:

```sh
python -m unittest discover -t . -s tests -v
python -m unittest discover -s photocraft/tests -v
uv tool run ruff@0.14.0 check .
uv tool run ruff@0.14.0 format --check .
```

The tests of the shared core and the GIMP plug-in, in `tests/`, use only the
standard library. The much larger part for PhotoCraft, in `photocraft/tests/`,
needs [Pillow](https://pypi.org/project/pillow/) and a Python with Tk.
Ruff runs through [uv](https://docs.astral.sh/uv/) (`uv tool run` fetches a
pinned ruff into uv's cache, so no virtual environment or pip install is
needed). The configuration lives in `pyproject.toml`; each ignored rule has a
comment that says why. To fix a file you are changing:

```sh
uv tool run ruff@0.14.0 check --fix path/to/file.py
uv tool run ruff@0.14.0 format path/to/file.py
```

Format only the files you touch, so unrelated changes do not end up in your
diff. Run the checks locally before submitting a change. Pull requests do
not start the workflow in `.github/workflows/ci.yml`.

After editing `models/catalog.json`, run `python tests/check_catalog_urls.py`.
This network check sends a HEAD request to each page, license and file URL.
For gated files, it accepts a 401 or 403 response as evidence the URL resolves.

To include your [saved Hugging Face key](docs/models.md#models-that-need-a-hugging-face-login),
pass the Roodini settings **folder** containing `config.json`. For GIMP,
replace `<GIMP profile>` with your profile path.

```sh
python tests/check_catalog_urls.py --keys-from "<GIMP profile>/roodini"
```

The script reads the key from the key store. It ignores `HF_TOKEN`. Keep
the token itself off the command line.

## Testing against a real GIMP

The `tests/gimp_batch_*.py` scripts run inside GIMP through the python-fu-eval
batch interpreter and drive the registered procedures end to end. The exact
command line is at the top of each script, for example:

```bat
"C:\Users\<you>\AppData\Local\Programs\GIMP 3\bin\gimp-3.2.exe" --new-instance --no-splash ^
    --console-messages --batch-interpreter python-fu-eval ^
    -b "exec(open(r'C:\path\to\gimp-roodini\tests\gimp_batch_fill.py').read())"
```

Always pass `--new-instance`, so a GIMP you have open for real work is never
reused or closed by a test run.

### Isolated profile (GIMP3_DIRECTORY)

Run tests against a throw-away GIMP profile instead of your own. GIMP 3 uses
the folder named by the `GIMP3_DIRECTORY` environment variable as its profile:

```powershell
$env:GIMP3_DIRECTORY = "C:\scratch\gimp-profile-test"
powershell -ExecutionPolicy Bypass -File install.ps1 -Link      # junction into the test profile
# Choose your ComfyUI folder and model in the test profile's settings.
& "C:\Users\<you>\AppData\Local\Programs\GIMP 3\bin\gimp-3.2.exe" --new-instance
```

On Linux and macOS: `GIMP3_DIRECTORY=/tmp/gimp-profile-test sh install.sh --link`
(on macOS the GIMP binaries are in `/Applications/GIMP.app/Contents/MacOS/`, for
example `gimp-console-3.2`),
then start GIMP with the same variable set. The first start of a fresh profile
is slow (font cache); allow about two minutes. `install.ps1 -Uninstall` and
`sh install.sh --uninstall` remove the plug-in again (add `-RemoveConfig` or
`--remove-config` to delete the settings folder too).

Only one generation should run on a machine at a time; a second ComfyUI on
the same GPU fails or swaps heavily.

### Robustness and UI screenshot harnesses

Two harnesses cover what the generation scripts do not. Both are driven by
environment variables, which must be set before GIMP starts (the plug-in
processes inherit GIMP's environment, not the batch script's):

- `tests/gimp_batch_robustness.py` runs one failure scenario per GIMP start
  (backend not installed, port in use, cancel at each phase, backend crash,
  corrupt download, two GIMPs, ...). `ROODINI_ROB_CASE` names the case (a
  `rob-...` id), `ROODINI_ROB_OUT` the case's evidence folder. The scenario itself
  (a broken `config.json`, a listener on the port, a killed process) is set up
  by whoever starts GIMP; the script builds a small image with a selection,
  runs Generative Fill non-interactively and writes `gimp-report.json`,
  `before.png`, `after.png` and `plugin-log.txt`. Run it with
  `gimp-console-3.2.exe` and keep GIMP's stderr: in console mode the messages
  the user would see (`Gimp.message`) go there.
- `tests/gimp_batch_ui_screenshots.py` opens every dialog interactively in a
  GUI GIMP and captures each window, without generating, checking the backend
  or downloading. `ROODINI_TEST_UI_FILE` names a JSON hooks file that the script
  rewrites before each dialog (`autoclose`, `settings_tab`, `advanced`,
  `mode`, `fake_variations`, `progress_demo`, `type` / `press`, `dry_run`; see
  `_test_hooks` in `gimp-roodini.py`). `ROODINI_TEST_OUT` is the screenshot
  folder (default `docs/screenshots/`), `ROODINI_REPO` the checkout, and
  `ROODINI_TEST_MENU=1` also captures the Filters > Roodini menu.

The plug-in reads a few more test-only variables: `ROODINI_TEST_CANCEL_FILE` and
`ROODINI_TEST_CANCEL_AT` press Cancel at a given progress step (`runner.py`), and
`ROODINI_TEST_AUTOCLOSE` / `ROODINI_SETTINGS_TAB` are older forms of the UI hooks. None
of them is set in normal use, and they never change what a normal run does.

### Evidence

Results of GIMP runs go under `docs/evidence/<run-or-date>/<case-id>/` (for
example `docs/evidence/overnight-2026-10-09/rob-port-in-use-8188/`), with
short kebab-case case ids whose prefix says what is varied: `sel-` (the
selection), `img-` (image type or size), `mode-` (operation or model),
`prompt-`, `photo-` (real photographs), `rob-` (robustness) and `err-`
(error messages). A case folder
normally holds `batch-command.txt` (the exact command), `report.json`
(inputs, timings, pass or fail, error text), `before.png` / `after.png`
downscaled to at most 1024 px on the long side, and `plugin-log.txt` (the
relevant `roodini.log` lines), plus crops when the region is small. A run
folder may also hold a run-wide spec (`matrix-spec.json`) and a
`quality-ledger.md` with one visual score row per case. Keep large originals
out of the repository and the new evidence of one run small (a few tens of
MB at most).
Keep API keys, tokens, `keys.json`, `config.json` and personal paths out of
evidence files.

## Coding rules

- GIMP image work (`Gimp.Image`, layers, selections, undo groups) lives in
  `roodini/gimp_io.py` and the entry point `gimp-roodini.py`. The GTK
  modules (`dialogs.py`, `ui_picker.py`, `models_ui.py`, `progress_window.py`,
  `runner.py`) may import `Gtk`, `Gdk` and `GLib`; of GIMP they use only
  `GimpUi.init`, the transient parent and the progress window handle, and
  `runner.py` the status-bar progress. Everything else must import without
  GIMP or GTK so it can be unit-tested.
- GTK is called only from the main thread. Worker threads (the generation in
  `runner.py`, Check backend in the Settings dialog) hand every UI update to
  the main loop with `GLib.idle_add`. Every `GLib.timeout_add` source is
  removed when its window closes, and a timeout callback must not raise
  (GLib drops a source whose callback raises).
- No new pip dependencies. GIMP's bundled Python has only the standard
  library (plus PyGObject); the plug-in must run there as shipped.
- Keep the code valid for Python 3.10 (`target-version = "py310"`).
- Subprocesses are started with argument lists, never `shell=True`.
- Line endings are LF (`.gitattributes` enforces it); files are UTF-8 without
  a byte-order mark.
- Public functions and classes get type hints and a docstring.
- Keep the Apache-2.0 headers (`# SPDX-License-Identifier: Apache-2.0`)
- No emojis in code, docs or commit messages.

## Adding a model to the catalog

Models are listed in `models/catalog.json`; the Models tab, the supervisor and
`install.ps1 -Model` all read it. An entry needs:

| field | meaning |
| --- | --- |
| `id` | unique, no spaces or slashes |
| `name` | shown in the Models tab |
| `tier` | `fast`, `quality`, `edit` or `removal` |
| `capabilities` | subset of `fill`, `expand`, `txt2img`, `remove`, `edit`, `patch` |
| `arch` / `template` | model family and workflow template (`null` for companion files) |
| `page` | the model's official page (https) |
| `license` | `{"name": ..., "url": ...}` of the weights' license |
| `gated` | true when Hugging Face requires accepting a license and a token |
| `source_type` / `uploader` | `first-party`, or `community-quantization` plus who converted it |
| `min_vram_gb` | rough minimum GPU memory |
| `requires_nodes` | custom node packs: `repo` (https://github.com/owner/name), `folder`, `commit` (full 40-character SHA), `license` |
| `requires_models` | ids of companion entries |
| `files` | `role`, `url` (https), `dest` (`<models subfolder>/<file name>`), `size` in bytes, `sha256`, optional `gated` / `optional` |

Rules the loader enforces (see `catalog.parse_catalog`): https URLs only;
`dest` is a relative path of plain names (no `..`, no drive, no absolute
path); `sha256` is 64 lowercase hex characters; node repos are GitHub URLs
pinned to a full commit. The unit tests additionally require a `size` and a
`sha256` for every file, so every download is verified before it is used.
Take the sha256 from the Hugging Face file page (the LFS "SHA256" value) or,
for hosts that publish none, compute it from a download you made yourself and
say so in the commit message. Check the license allows redistribution of the
download link and local use, link the original author's page rather than a
mirror, and run `tests/check_catalog_urls.py` before sending the change.

## Commit messages

One summary line in the imperative mood, at most about 72 characters
("Add LaMa removal model", "Fix expand when the canvas is indexed"), a blank
line, then a body that explains what changed and why: root causes, a short
list of the touched areas, and where the evidence is. Wrap the body at about
72 columns. One logical change per commit.

## Pull requests

- Keep the unit tests green, and `ruff check` and `ruff format --check` for the files you touch.
- Add or update unit tests for every behaviour you change or fix.
- For changes that affect what happens inside GIMP, include evidence from a
  batch run (see above) or describe how you tested it by hand.
- Update `CHANGELOG.md` and, when user-visible, `README.md`. For PhotoCraft these are the two
  in `photocraft/`. Roodini shows the first sentence of the first three points of a version
  before and after an update, so each has to make sense alone.
- Security problems: see `SECURITY.md` instead of opening a public issue.
