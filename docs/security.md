# Security notes

This page covers Roodini for GIMP. Of Roodini for PhotoCraft it has only [the download for Windows](#what-the-download-for-windows-fetches-and-starts) and [updates](#updates-of-roodini-for-photocraft). For the rest, see [What goes where](photocraft-design.md#what-goes-where) and [Cloud services](../photocraft/README.md#help-cloud).

Roodini for GIMP is a plug-in that starts a local ComfyUI server, downloads
model weights and installs ComfyUI custom node packs. This page describes what
it trusts, what it checks, where it keeps data and how to report a problem.

## Threat model

Trusted: the user, their GIMP profile folder, the ComfyUI install they point
the plug-in at, the shipped `models/catalog.json`, and the Python interpreters
of GIMP and ComfyUI. Anything that can already write to those can run code as
the user, so the plug-in does not try to defend against it.

Not trusted, and checked:

- **The network.** Model files and custom node repositories come from Hugging
  Face, Civitai and GitHub over https. A file of the shipped catalog is only
  accepted when its size and SHA-256 match; a custom node is only installed at
  the commit the catalog pins. Live hub models (see "Live model search") follow
  the hash policy below.
- **Task and state files written while the plug-in is not looking.** The
  plug-in and its supervisor talk through JSON files in the profile
  (`tasks/*.json`, `server-state.json`, `tasks-status.json`). The supervisor
  re-validates every task against the catalog and `config.json` instead of
  acting on what the task says, and treats pids from state files with
  suspicion (see below).
- **The ComfyUI server's responses.** WebSocket frames are size-limited and
  preview images are parsed defensively; a misbehaving server can fail a
  generation but should not exhaust memory.

Out of scope: a malicious model checkpoint or custom node pack that the
catalog itself lists (pinning protects against later changes upstream, not
against a bad pick), ComfyUI's own security, and other users on a shared
machine who can read your home folder.

## What is validated

| Input | Check | Code |
| --- | --- | --- |
| Catalog file URLs | https only | `catalog.parse_catalog` |
| Catalog `dest` paths | relative, plain names only: no `..`, no drive letter, no absolute or UNC path; must end in a plain file name; checked when the catalog is parsed and again when a task is run. A folder inside the models folder may be the person's own link to another drive: a download goes through it and replaces nothing there, and a removal deletes there only what Roodini has loaded itself, and an unfinished download (`.part`) | `downloads.safe_relative_path`, `supervisor.TaskWorker._catalog_files`, `uninstall_plan.plan` |
| Catalog sha256 | 64 lowercase hex characters; every shipped file has one (unit test) | `catalog.parse_catalog`, `tests/test_catalog.py` |
| Custom node source | `https://github.com/<owner>/<name>`, folder is a plain name, commit is a full 40-character SHA | `downloads.validate_node_spec` |
| Download task | `model_id` must be a catalog entry; each file's URL and destination must belong to it; size, sha256, `gated` and `optional` are taken from the catalog, never from the task; the models folder must be the one of the configured ComfyUI | `supervisor.TaskWorker.checked_download_files` |
| Task of the setup (`"plan": true`) | names only a part. Which parts are wanted and where they go says `setup.json`; address, size and SHA-256 come from the shipped lists; a part that is not wanted is thrown out | `supervisor.TaskWorker._wanted`, `supervisor.TaskWorker._files_of_part` |
| Node install task | the custom_nodes folder and the Python interpreter must be the configured ComfyUI's; repo, folder and commit must match a catalog entry exactly | `supervisor.TaskWorker.checked_node_install` |
| Remove task | only files of the named catalog entry in the configured models folder, each with its unfinished download (`.part`): the model itself, when it has the listed size, and of its text encoders, VAE and preview decoders those that Roodini has loaded itself and nobody has changed since (`loaded-files.json`). In the engine Roodini has put in place, those of the setup's parts go without a note too when only Roodini gives them their name. A text encoder, VAE or preview decoder that another model of the list has as well stays while that model is here; a model that runs only with the one that goes is named in the question. While a diffusion model that is not on the list, or that Roodini in GIMP has found on the internet, lies in `unet/` or `diffusion_models/`, or a checkpoint without text encoders of its own (such as Stable Diffusion 3.5) in `checkpoints/`, also behind a link, every text encoder, VAE and preview decoder with a commonly known name stays: nobody knows what that model needs. The same while ComfyUI also finds models in other folders, with an `extra_model_paths.yaml` beside its `main.py` or `--extra-model-paths-config` in Roodini's extra options. A model counts as here, too, while its download waits, and when its folder leads to a drive that is not connected. If the folder of the model that is to go cannot be reached, or that of a helper file which Roodini has loaded for it and nothing else needs, nothing is deleted, and the list says so. Behind a link inside the models folder go only noted files and unfinished downloads; a models folder that is a link itself is named in the question. The app works this out for the question on the screen, the worker once more when the task runs: it deletes only what both name, nothing when one of these is not the one the question was about, and all of these or none. The setup's **Take it off** asks no question. It is offered only for what Roodini has loaded itself, and in its own engine also for a part's model that is not noted: an older version may have loaded it. The worker reads such a file first, and deletes nothing when one has not the listed SHA-256. **Check everything** deletes a damaged file only when Roodini has loaded it itself; any other one is renamed. When the whole engine is taken off, every model file that is not Roodini's is moved to the folder `kept` beside it: also one under the name of a part's file that is not the noted one, or has not the listed size, and a text encoder, VAE or preview decoder with a commonly known name that is not noted. A part's file that is not noted and has the listed size is read first, and moved to `kept` as well unless it has the listed SHA-256 | `uninstall_plan.plan`, `uninstall_plan.brought`, `uninstall_plan.with_the_engine`, `uninstall_plan.not_the_listed`, `supervisor.TaskWorker._remove`, `setup_run.Setup._put_away` |
| Live (hub) entries | source is huggingface or civitai; the URL must be an https file URL on those hosts (Hugging Face URLs pinned to a commit); the main file is a .safetensors or .gguf with a known size, in its own folder `checkpoints/<id>/` or `unet/<id>/` so two models never share a file; companions and custom nodes must be copied verbatim from the shipped list; a malformed record is dropped, not fatal | `catalog._live_checks`, `catalog.parse_live_entries` |
| Existing files | no download of a model or of the setup deletes or overwrites a file that is already at its destination and does not match; it stops and tells you to move it (only an optional file of the listed size, and another decoder for the live preview, are left as they are, and the download goes on). Removing a model leaves text encoders, a VAE and a preview decoder alone that were there before (see Remove task) | `downloads.download_file`, `uninstall_plan.plan` |
| Downloaded data | an answer that is a web page never touches the file; the rest is written to `<file>.part`; Content-Length and the catalog size must agree before writing; a body longer than the catalog size is cut off and deleted; a resumed range must start at the expected byte; free disk space checked first; SHA-256 verified before the atomic rename onto the final name; a hash mismatch deletes the `.part` file | `downloads.download_file` |
| Custom node install | new installs use the GitHub zip of the pinned commit: its comment must equal the commit, unsafe member paths and symbolic links are refused. An existing git clone is checked out at the pin and `git rev-parse HEAD` must equal it before pip runs | `downloads.install_node_from_zip`, `downloads.install_custom_node` |
| ComfyUI setup manifest | the archive URL must be on the official ComfyUI GitHub releases, the name and folder plain names, the SHA-256 64 hex digits, pip packages pinned with `==`, nodes pinned like catalog nodes; the setup task's install folder must be absolute | `comfy_setup.parse_manifest`, `supervisor.TaskWorker._setup_comfy` |
| Pids in state files | the task worker is told by a lock (`tasks.lock`) that the system frees when it ends, not by a pid (only on a drive whose file system knows no locks, its pid stands in that file); a pid only counts as a live supervisor when it is alive and its process image name (when it can be read) is a Python interpreter; the watched GIMP pid counts as gone when its image name changes (pid reuse), and other GIMPs registered for the same profile keep the backend alive | `supervisor.pid_is_python`, `supervisor.run_backend` |
| WebSocket frames | at most 256 MB per frame; the client id is URL-encoded | `websocket.WebSocket`, `websocket.ws_url` |

The plug-in never kills a process by a pid read from a file. The supervisor
only terminates the ComfyUI child it started itself (a Windows Job Object with
kill-on-close ties that child to the supervisor). Filters > Roodini > Stop AI
Backend writes a stop request into `server-state.json`
(`server.ServerManager.request_stop`); the supervisor acts on it.

Every subprocess is started with an argument list, never through a shell:
the supervisor and ComfyUI (`server.py`, `supervisor.py`), pip for node installs and
Windows' `tar.exe` for unpacking ComfyUI (`downloads.py`, `comfy_setup.py`; git only for resetting an existing clone), and the file manager for "Open models folder"
(`app.py`). Both installers quote every path; `install.ps1 -Model` validates
the catalog destinations, URLs and node pins the same way and downloads the pinned GitHub zip of each node with
curl as separate arguments.

## The Hugging Face token

In GIMP, open **Filters > Roodini > Generative Fill Settings > Models**.
Beside a [model that requires a login](models.md#models-that-need-a-hugging-face-login),
choose **More actions > Hugging Face login...**. Paste a read token into
the masked field and press **Save**. The panel shows at most the last four
characters of a saved key.

| System | Where Roodini keeps the key |
| --- | --- |
| Windows | `keys.json` in this profile's Roodini folder, encrypted with DPAPI for your Windows account |
| macOS | Your login Keychain, under the service name `Roodini` |
| Linux | Your system keyring, via Secret Service and `secret-tool` |

On macOS and Linux, Roodini profiles using the same system keyring share
the Hugging Face entry. If the key store is unavailable, Roodini explains
why it cannot save the key. It has no plain-text fallback.

**Upgrading.** On first use, Roodini looks for an older `hf_token` in its
own `config.json`. It saves the token in the key store and reads it back
before clearing that field. If the move fails, the token can remain in
the file. The original OpenFill profile and any backups stay untouched.

**Downloads.** The supervisor reads the key from the store when needed.
The plug-in sends it in an `Authorization: Bearer` header only over HTTPS
to `huggingface.co`, `hf.co` or their subdomains. It drops the header on
redirects. The key stays out of task files and the model cache. Both the
plug-in and supervisor redact tokens from their logs.

**Command-line tools.** For gated files, `install.ps1 -Model` reads the
saved key and passes the header to curl on standard input. For the
[catalog check](../CONTRIBUTING.md#quick-checks-before-every-commit), use
`--keys-from <settings folder>`. Neither tool reads `HF_TOKEN`.

**Removing a key.** Press **Forget** in the login panel and confirm. This
removes Roodini's saved entry. If the key was exposed,
[revoke it on Hugging Face](https://huggingface.co/settings/tokens).

## What is stored where

Roodini keeps the following files in `<GIMP profile>/roodini/`, for example
`%APPDATA%\GIMP\3.2\roodini` on Windows or `~/.config/GIMP/3.2/roodini` on
Linux.

| File | Contents |
| --- | --- |
| `config.json` | Settings and prompt history. Older copies may contain a token. |
| `keys.json` | Windows only. Encrypted keys for this profile. |
| `roodini.log` (+ `.1`, `.2`) | plug-in and supervisor log, rotated at 2 MB; prompts and file paths appear here, tokens do not |
| `comfyui.log` | ComfyUI's output |
| `server-state.json` | supervisor and ComfyUI pids, URL, status |
| `tasks/`, `tasks-status.json`, `tasks-worker.json`, `tasks.lock` | download and install queue, progress, and how each part ended |
| `setup.json`, `setup-host.lock` | which parts the setup was asked for, and which window shows it |
| `engine-test.log`, `server-exit.json` | what ComfyUI wrote when it was tested, and how it ended the last time |
| `models-cache.json` | model file names the server listed last |
| `hub-cache.json` | answers of the Hugging Face and Civitai searches, kept up to 24 hours (stale answers up to 7 days when offline); no token, no personal data; unreadable or odd records are ignored one by one |
| `hub-selected.json` | the live hub models you chose to download, re-validated by the live rules on every load; a malformed record is skipped, never fatal |
| `loaded-files.json` | the model files that Roodini has loaded itself, each with its full path, size and time; they decide which helper files go with a model. Without the notes more files stay |
| `tmp/` | debug dumps (only with debug enabled): the crop, mask and results sent to and received from the backend, and the prompt |

Model files go to the configured ComfyUI folder (`<ComfyUI>/models/...`) and
custom node packs to `<ComfyUI>/custom_nodes/`. Uninstalling the plug-in
(`install.ps1 -Uninstall`, `sh install.sh --uninstall`) keeps the settings
folder unless `-RemoveConfig` / `--remove-config` is given, and never touches
models.

## What "Download ComfyUI" fetches

The notice that appears when ComfyUI is missing downloads exactly these things, all listed in `models/comfy_setup.json` and none chosen by the task that asks for them:

| What | From | How it is pinned and checked |
| --- | --- | --- |
| ComfyUI Windows portable build (NVIDIA, about 2 GB; the build for older NVIDIA cards, for AMD cards or, in PhotoCraft, for Intel Arc cards, about 1.5 to 1.9 GB, from the same release) | `https://github.com/Comfy-Org/ComfyUI/releases/download/<version>/...` (the URL must start with that prefix, or the old `comfyanonymous/ComfyUI` one, which GitHub redirects; the manifest is rejected otherwise) | Exact release version, size and SHA-256 (the digest GitHub publishes for the release asset) in the manifest. Size and hash are checked before the file is renamed from `.part`; a mismatch deletes it. |
| Unpacking | Windows' own `System32\tar.exe` (bsdtar), run with an argument list, never through a shell and never the `tar` on PATH. Only where it was built without LZMA (Windows 10): `7zr.exe` from `https://github.com/ip7z/7zip/releases/download/<version>/` | The archive is verified first; `7zr.exe` is pinned by size and SHA-256. Unpacked straight into its place, which counts as no engine until every file is there and it has started once. |
| Inpaint nodes | `https://github.com/Acly/comfyui-inpaint-nodes/archive/<commit>.zip` (no git needed) | Full 40-character commit; the zip's comment must equal that commit; entries with absolute paths, `..`, drive letters or symbolic links are refused; a `.roodini-commit` marker records the pin. An existing git clone is reset to the pin with `git rev-parse HEAD` verified. |
| OpenCV | the wheel of `opencv-python-headless` from `https://files.pythonhosted.org/packages/...`, installed with ComfyUI's own Python and `--no-index --no-deps`. Into a ComfyUI of your own pip installs it from PyPI | Size and SHA-256 in the manifest. It may fail and is then tried again later. For a ComfyUI of your own: the exact version (`==`), and pip's own TLS and PyPI metadata apply. |

The setup task runs in the task worker, writes only below the install folder you chose (default `%LOCALAPPDATA%\Roodini\ComfyUI`) and the plug-in's `config.json` (the `comfy_dir` setting, plus `--cpu` when you chose the processor-only route), and must be given an absolute folder. Before any of it, a pre-flight check reads the graphics card (`nvidia-smi`, then the adapter list from DXGI or the display driver's registry key, then the Windows adapter list through PowerShell), the free space on the target drive, and whether port 8188 answers; none of that leaves the PC. Existing ComfyUI installs are found by looking in fixed folders and in the config files of ComfyUI Desktop and Stability Matrix; nothing is sent anywhere.
Where Windows hides the graphics card from ComfyUI, its test sets `GpuPreference=2;` for ComfyUI's own `python.exe` under `HKCU\Software\Microsoft\DirectX\UserGpuPreferences`.

## What the download for Windows fetches and starts

| What | From | How it is pinned and checked |
| --- | --- | --- |
| Roodini's own Python and Pillow | Inside `Roodini-for-PhotoCraft-Windows.zip`. For the small download from `https://www.python.org/ftp/python/...` and `https://files.pythonhosted.org/packages/...`, else from Roodini's own release | SHA-256 in the starter and in `photocraft/pins.json`, checked before anything is unpacked. It lies in `%LOCALAPPDATA%\Roodini for PhotoCraft\runtime`, reads only its own folder (`python313._pth`) and is registered nowhere. |
| PhotoCraft, when it is missing or older than 0.24.0, and only after **Set it up** | `https://github.com/storytold/photocraft/releases/download/<tag>/...` | The SHA-256 from that release's `SHA256SUMS.txt`. Before anything of it runs, a valid signature of "Learning Machines Inc" is required. Windows Installer then runs without questions, for this user only. An older PhotoCraft that was installed for everyone is updated only after a screen that says so and Windows' own question. |
| Microsoft's Visual C++ runtime, only where the AI engine's test finds it missing, and only after **Get it, 18 MB** | `https://download.visualstudio.microsoft.com/download/pr/...` (one fixed address) | Its size, and a valid signature of "Microsoft Corporation", before it is started. Windows then asks for permission. The file is deleted afterwards. |

PhotoCraft is looked for with Windows Installer's own list, in the registry and in fixed folders; nothing of that is sent anywhere.

## Updates of Roodini for PhotoCraft

Roodini for PhotoCraft can replace itself with a newer version (`photocraft/roodini_photocraft/updates.py`). The plug-in for GIMP does not.

- **Looking.** Once a day, or every hour until GitHub answers, unless **Look for new versions once a day** is off, it asks `https://github.com/Omegadarling/Roodini/releases/latest` where that leads, and reads that release's `SHA256SUMS.txt` and changelog. If the repository gets a new name, it follows GitHub's forward to that. Where the question does not get through on Windows, Windows is asked for its proxy and for a missing root certificate, as for the downloads. The question holds no more than `User-Agent: Roodini`. A copy that the installer did not put in its place, such as a checkout, never asks.
- **Loading.** The release's `roodini-photocraft-<version>.zip` is downloaded after **Update now**, or by itself where the person chose that. GitHub is asked once more before that, if the last answer is older than ten minutes: the release may have been withdrawn. Its SHA-256 has to be the one in `SHA256SUMS.txt`. Entries with absolute paths, `..`, drive letters or symbolic links are refused. The checksum and the file come from the same release over https, so this protects against damage on the way, not against somebody who can publish in Roodini's own repository.
- **Trying.** The Python that Roodini runs on loads all of the new version once. If that does not work, or takes longer than three minutes, nothing is changed.
- **Replacing.** After Roodini has ended, a small program of the new version compares its own files with the zip's list once more and moves the installed version aside and the new one in its place. Whole folders change places, never single files, so there is no mixture of two versions. If another program holds one of the folders, nothing is changed. The new version is then loaded in its place, and if that fails, the old one moves back. All this happens only in Roodini's own program folder, needs no administrator, and leaves settings, keys and models alone. Roodini's own Python and Pillow (the folder `runtime`) stay as they are, too: only a newer download that is opened by hand renews them. The version before stays in `update/previous` for going back.
- **First start.** If the new version ends with an error while it starts for the first time, the one before comes back and opens. If it ends without a word, because it crashes, it is opened once more, and if it does that again, the one before comes back too. After an update that was installed while PhotoCraft closed, that happens at your third start. The new one is then not installed again without being asked for.

## Network exposure

ComfyUI is started listening on the host of the configured URL, by default
`127.0.0.1`, so it is reachable only from this machine. ComfyUI has no
authentication: if you change the URL to a LAN address or `0.0.0.0`, anyone on
that network can queue work and read your generated images. The supervisor
logs a warning when the listen address is not a loopback address. The
plug-in's own HTTP and WebSocket clients connect to the configured URL, plus the
model hosts listed under "Live model search" and the download hosts.

The ComfyUI that Roodini put in place itself gets one of the next ten ports when
another program has its usual one. Before Roodini starts it, it asks Windows on
which ports that ComfyUI's `python.exe` listens already, and uses the one that
runs instead of starting a second.

## Telemetry

None. Roodini collects no usage data, sends no analytics or crash reports,
and has no accounts. The only outbound requests are the ones listed under
"Live model search", the downloads you start yourself and, for PhotoCraft,
[what its setup loads](#what-the-download-for-windows-fetches-and-starts),
[the daily question for a newer Roodini](#updates-of-roodini-for-photocraft)
and, if you turn them on, [cloud services](../photocraft/README.md#help-cloud).

Two more belong to a download that does not get through. When a web page
answers in place of the file, or a certificate is refused, Roodini opens
`http://www.msftconnecttest.com/connecttest.txt`, the page Windows itself uses
to find out whether a network wants a sign-in first. And when a host cannot be
reached or its certificate is refused, Windows is asked (with a hidden
PowerShell) which proxy it would use for that host, and to open its start page
once. Neither says anything about you or about the download.

## Live model search

Every time the Models tab opens, the plug-in asks `huggingface.co` and
`civitai.com` for current models (read-only API calls, user agent
`gimp-roodini`, never your token) and caches the answers in
`hub-cache.json`. Responses are capped at 16 MB and a malformed answer only
drops that item. Set `hub_search` to false in `config.json` to turn the search
off, or `hub_civitai` to false to skip Civitai (no dialog option yet).

Hash policy for live models:

- A Civitai file is only offered with a published SHA-256.
- A Hugging Face file is only offered when the repository reports a commit; the
  URL is pinned to that commit, never to `main`. Its SHA-256 comes from the
  Hub's file listing.
- When a Hugging Face file has no published SHA-256, it is still listed, marked
  "unverified checksum", and the plug-in asks before downloading it. The bytes
  are then accepted as they arrive (trust on first use) and the computed SHA-256
  is recorded in `hub-selected.json`, so later downloads and repairs are verified.
- A download that is redirected from https to http is refused.

## Reporting a vulnerability

See [SECURITY.md](../SECURITY.md). Please do not open a public issue for a
security problem.
