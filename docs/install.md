# Installing Roodini

The short steps are in the [README](../README.md#install). This page has the rest: Linux and macOS, installing by hand, the install script options, uninstalling, and what to do when something goes wrong.

## What you need

- **Local models** run in ComfyUI. On Windows, Roodini can [download it for you](#what-download-comfyui-does-windows). On Linux and macOS, set it up once. If you already have ComfyUI, point Roodini at it.
- **Graphics memory** depends on the model. Allow 8 GB or more for SDXL and FLUX. LaMa (Remove) and the SD 1.5 models run on less. Without a supported card, ComfyUI can use the processor, which takes minutes per fill. See [AMD graphics cards](#amd-graphics-cards) for Radeon setup.
- **Disk space** for local models varies from about 0.2 GB for LaMa to 27 GB for the full FLUX.1 Fill model. Check the [model list](models.md#models-and-their-licenses) before downloading.
- **For PhotoCraft:** The upstream companion supports PhotoCraft 0.12 to 0.16 on Windows 10/11, Linux, and Apple Silicon Macs. It needs Python 3.10 or newer with Pillow. You can use ComfyUI’s Python. Tk is optional, and the Windows installer adds Pillow if it is missing from the selected python.org installation. See [PhotoCraft on macOS](#photocraft-on-macos).
- **For GIMP:** GIMP 3.2 or newer on Windows, Linux or macOS. Roodini uses GIMP's own Python and needs no extra packages.

Use **Manage models** in the PhotoCraft panel to get models and see what fits your graphics card. In GIMP, open **Filters > Roodini > Generative Fill Settings > Models**.

For [cloud services in PhotoCraft](../photocraft/README.md#choose-a-cloud-model) or [models that require a Hugging Face login](models.md#models-that-need-a-hugging-face-login), save your key in Roodini's settings. On Linux, make sure `secret-tool` is installed and a keyring such as GNOME Keyring or KWallet is running.

## Roodini for PhotoCraft

Download the `roodini-photocraft-*.zip` package from [Releases](https://github.com/Omegadarling/Roodini/releases/latest). Older releases still use OpenFill in the archive, installer and launcher names. For a quick start and model setup, see [Roodini for PhotoCraft](../photocraft/README.md).

### Windows

1. Install PhotoCraft (the `.msi` from its [releases page](https://github.com/storytold/photocraft/releases)).
2. If you already have ComfyUI, you can use its Python without installing another one; see [using ComfyUI's Python](#use-comfyuis-python). Otherwise, install Python from [python.org](https://www.python.org/downloads/windows/).
3. Unzip the release asset and double-click **Install Roodini for PhotoCraft.cmd**. It adds **PhotoCraft with Roodini** to the Start menu and the desktop.
4. Open **PhotoCraft with Roodini**. Open an image to see the Roodini toolbar on the canvas.
5. If the **Set up Roodini** card opens, choose **Download the AI engine** or **I already have ComfyUI**. Pick a suggested model or select a computer under **Settings › Computer**. See the [first steps](../photocraft/README.md#before-you-start).

If the selected Python has no Tk, the Roodini panel opens in a tab in your default browser. PhotoCraft stays in its own window. No browser is installed or chosen for you. See [using ComfyUI's Python](#use-comfyuis-python).

### Linux

1. Use your existing ComfyUI Python as described below. If you prefer a separate Python and native panel, on Fedora run `sudo dnf install python3-pillow python3-tkinter`.
2. Unzip the release asset and run `sh install.sh` in the unzipped folder. No PhotoCraft yet? The installer offers to download the official Linux build (SHA-256 checked, no admin rights).
3. Open PhotoCraft the usual way: from the app menu, or by opening an image in the file manager. Roodini comes with it.
4. The first time, the panel asks for what's missing. ComfyUI: choose its folder, or follow ComfyUI's [manual install](https://github.com/comfyanonymous/ComfyUI#manual-install-windows-linux) first (AMD card: [AMD on Linux](#amd-on-linux)). Models: **Open model manager**.

The installer gives PhotoCraft's menu entry to Roodini (a copy in `~/.local/share/applications` that starts PhotoCraft through Roodini). If you'd rather keep them apart, run `sh install.sh --separate-icon` and use "PhotoCraft with Roodini" instead.


## Use ComfyUI's Python

The browser fallback and explicit Python interpreter selection were introduced in OpenFill for PhotoCraft 0.2.4.

You do not need a second Python installation. Roodini can run in ComfyUI's Python environment on Windows, macOS and Linux. It needs Python 3.10 or newer and Pillow, which ComfyUI normally already has. Selecting this interpreter does not change ComfyUI's packages.

Open a terminal in the unzipped Roodini folder. Set the path to the Python you already use for ComfyUI, then run the installer.

Windows portable ComfyUI, in **Command Prompt**:

```bat
set "ROODINI_PYTHON=C:\ComfyUI_windows_portable\python_embeded\python.exe"
"Install Roodini for PhotoCraft.cmd"
```

macOS or Linux, for example:

```sh
ROODINI_PYTHON="$HOME/ComfyUI/.venv/bin/python" sh install.sh
```

Change the example path to match your installation. A virtual environment may be named `venv` instead of `.venv`; Windows virtual environments use `Scripts\python.exe`. Paths with spaces work. The launcher remembers the chosen Python. If you move or remove that environment, rerun the installer with its new path.

With Tk available, Roodini shows its separate panel. Without Tk, it opens the same controls in a normal tab in your default browser on all three platforms. The page runs locally. Keep PhotoCraft open while using it. To try this without installing launchers on macOS or Linux, set the same variable and run `sh roodini-photocraft.sh`.

### After updating PhotoCraft

The launcher looks for PhotoCraft each time it starts, rather than storing a version number. An update in the usual installed location should be found automatically. Roodini keeps its ComfyUI folder setting and models separate from the PhotoCraft installation. Explicit `--photocraft` or `PHOTOCRAFT_BIN` paths take priority. Portable copies, moved apps or old symlinks may still point to an older version, so keep one intended copy in the standard location or update that explicit path. A future PhotoCraft API change may still need a Roodini update.

## Roodini for GIMP 3

### Upgrading from OpenFill

Close GIMP before running the installer. By default, the installer moves a verified copy of the old OpenFill plug-in to `<GIMP profile>/roodini-backups`. If the folder is a link or the installer cannot verify its contents, it leaves the folder in place and warns you. To keep both plug-ins, use `-KeepOpenFill` with `install.ps1` or `--keep-openfill` with `install.sh`.

If your old settings are in `<GIMP profile>/openfill`, the installer leaves them in place. Roodini copies them on first use. Check that your ComfyUI folder and models are available before removing any old files. Removing Roodini with `-RemoveConfig` or `--remove-config` removes only its own settings under `<GIMP profile>/roodini`.

For scripts, use the `python-fu-roodini-*` procedures. Roodini also registers the earlier `python-fu-openfill-*` names when the original plug-in is absent. When both plug-ins are installed, OpenFill handles the earlier names.

### Windows

1. Install [GIMP 3.2](https://www.gimp.org/downloads/). Open it once, then close it.
2. Unzip the GIMP archive, such as `roodini-2.0.0-beta.7.zip`, and double-click `Install Roodini.cmd`, or drag the `gimp-roodini` folder into `%APPDATA%\GIMP\3.2\plug-ins`.
3. Restart GIMP and run `Filters > Roodini > Generative Fill...`. If ComfyUI isn't found, **Download ComfyUI** sets it up for you, or **I already have ComfyUI** lets you pick an existing install.
4. When the model manager opens, get LaMa (0.2 GB) and DreamShaper 8 Inpainting (2 GB).

### Manual install on Windows

`Install Roodini.cmd` is a thin wrapper around `install.ps1`, which you can read. It copies the plug-in, looks for an existing ComfyUI (portable build, ComfyUI Desktop, Stability Matrix, Pinokio), and has `-Uninstall`, `-Link` and headless model downloads. From a clone, close GIMP and run:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

ComfyUI by hand: download the portable build from the [ComfyUI releases](https://github.com/Comfy-Org/ComfyUI/releases), extract it (Windows 10 and 11 can open `.7z` with `tar -xf`), and point Roodini at the folder that holds `python_embeded` in `Filters > Roodini > Generative Fill Settings`. Any other ComfyUI checkout with a `venv` works too. The Models tab adds the [comfyui-inpaint-nodes](https://github.com/Acly/comfyui-inpaint-nodes) at the commit pinned in `models/catalog.json`, together with OpenCV, which fills and Generative Expand need to continue the picture into the new area. If OpenCV is still missing when you run a fill, Roodini says so and installs it in the background. To add it yourself:

```powershell
python_embeded\python.exe -s -m pip install opencv-python-headless
```

To make the release zips yourself: `python tools/make_release_zip.py` (GIMP) and `python tools/make_photocraft_zip.py` (PhotoCraft).

### macOS

Tested end to end on a MacBook Air M3 (16 GB, macOS 14.7) with GIMP 3.2.6. The Download ComfyUI button is Windows-only, so ComfyUI is set up once in Terminal.

1. Install GIMP 3.2 from [gimp.org](https://www.gimp.org/downloads/) (or `brew install --cask gimp`), open it once and quit it.
2. Install ComfyUI in `~/ComfyUI` with a `venv`. It needs Python 3.10 or newer; the `/usr/bin/python3` that comes with macOS is too old, so use one from [python.org](https://www.python.org/downloads/macos/) or `brew install python@3.13`:

   ```sh
   git clone https://github.com/comfyanonymous/ComfyUI.git ~/ComfyUI
   cd ~/ComfyUI
   python3.13 -m venv venv
   venv/bin/pip install torch torchvision torchaudio
   venv/bin/pip install -r requirements.txt opencv-python-headless
   ```

   Without OpenCV (`opencv-python-headless`) Generative Expand paints the new border from a flat colour. If you leave it out, Roodini installs it into this venv the first time a fill needs it, and tells you.
3. Run `sh install.sh` in the unzipped release or a clone. It finds `~/ComfyUI` by itself (otherwise add `--comfy-dir <folder>`).
4. Restart GIMP and run `Filters > Roodini > Generative Fill...`; get LaMa and DreamShaper 8 Inpainting when the model manager opens.

On the M3, a 512 px fill with DreamShaper 8 takes 50 to 90 s once warm, Remove object with LaMa about 5 s, and the first request of a session another 20 to 70 s while ComfyUI loads. A selection larger than about 700 px is filled in tiles, which takes several minutes per tile pass on a Mac; fill large areas in a few smaller pieces. Intel Macs are untested. A fresh [2.0.0-beta.6 check](evidence/macos-gimp-2026-10-26/) on October 26 used a smaller 512 × 384 scene at 25 steps: Fill 38.6 s including startup, LaMa Remove 1.9 s, Expand right by 64 pixels 25.5 s, and Create as a layer 24.6 s. These runs use different settings from the earlier timings.

GIMP's own Python can only be started by GIMP on macOS, so Roodini runs its background helper (the supervisor that starts and stops ComfyUI and does the downloads) with ComfyUI's Python. Roodini's windows show up in the Dock as "Python"; that is how GIMP runs Python plug-ins on macOS.

### PhotoCraft on macOS

Upstream tested its PhotoCraft companion on a MacBook Air M3 with 16 GB RAM, macOS 14.7, and PhotoCraft 0.16.0. Download and unzip the [PhotoCraft release](https://github.com/Omegadarling/Roodini/releases/latest).

1. Get the macOS DMG from [PhotoCraft releases](https://github.com/storytold/photocraft/releases) and copy PhotoCraft to `/Applications` or `~/Applications`.
2. Install Python 3.10 or newer from [python.org](https://www.python.org/downloads/macos/), which includes Tk. Run `python3 -m pip install Pillow`. You can instead use your existing ComfyUI Python with Pillow; Tk is optional. See [using ComfyUI's Python](#use-comfyuis-python).
3. Set up ComfyUI as described [above](#macos), or use your existing checkout and models. No second model download is needed when GIMP already uses that ComfyUI.
4. Open Terminal in the unzipped `roodini-photocraft-*` folder and run `sh install.sh`.
5. Open `~/Applications/PhotoCraft with Roodini.app`. Choose your ComfyUI folder under **Settings › Computer** if needed.
6. Open an image and try [your first removal](../photocraft/README.md#your-first-removal).

The panel floats independently on macOS. Its automatic following of PhotoCraft when moving or minimizing is Windows-only. Install does not replace PhotoCraft or change file associations. To remove Roodini, close its PhotoCraft session and open `~/Applications/Uninstall Roodini for PhotoCraft.app`, or run `sh install.sh --uninstall` from the source/archive folder. Settings, PhotoCraft and ComfyUI models stay in place.

At eight steps with a 512 × 384 image, the M3 checks took 20.1 s for Fill, 4.0 s for LaMa Remove, 14.1 s for a 32-pixel Expand on every edge, and 12.1 s for Create. These are small functional checks; eight-step Expand showed edge artifacts. Larger images and more steps take longer. Undo, cancellation, Finder launch, native settings/model lists, engine start/stop, and uninstall/reinstall were also checked. See [the evidence and remaining checks](evidence/macos-photocraft-2026-10-26/). Other Apple chips and Intel Macs have not been tested.

### Linux and Flatpak

Start GIMP once so the profile exists, then:

```sh
sh install.sh --comfy-dir ~/ComfyUI
```

`install.sh` finds the GIMP 3 profile on Linux and in the Flatpak (`~/.config/GIMP/3.2`). Point `--comfy-dir` at a ComfyUI checkout with a `venv` (it also finds one in `~/ComfyUI`). Tested on Fedora with the GIMP 3.2.6 Flatpak: Generative Fill starts ComfyUI from inside the sandbox and stops it when GIMP closes. The graphics card is read from the NVIDIA driver's own library, or for an AMD card from `/sys/class/drm`, so the Recommended for this PC list is right even inside the Flatpak, which has no `nvidia-smi`. A venv made with `uv venv` has no pip; Roodini adds it with `ensurepip` when it needs to. The Download ComfyUI button is Windows-only.

## Use a ComfyUI you already have

For a normal portable or manual installation:

1. Find the folder you use to start ComfyUI. A portable installation contains both `python_embeded` and `ComfyUI`. A manual installation contains `main.py` and a `venv` or `.venv` folder.
2. In PhotoCraft, open Roodini and press **Choose folder**. After setup, use the gear icon, **Engine**, **Browse**, then save. In GIMP, use **I already have ComfyUI** on the setup screen or change the ComfyUI folder in Generative Fill Settings.
3. Select that folder. Keep its Python environment and models in place.
4. Open **Models**. Supported files appear there. Roodini recognises SD 1.5 inpainting, SDXL and FLUX.1 Fill files; not every model that ComfyUI runs is supported.
5. Pick an installed model and try a small selection. A model may need extra files or nodes, which Models will show.

Choosing a folder saves its location. Later, generation and model installation can add Roodini's node pack, other required nodes or Python packages to that engine. For an engine managed by another app, use the guidance below first. Models stored only through `extra_model_paths.yaml` are not all discovered by Roodini's local scanner yet.

### Krita AI Diffusion (Acly)

Do not choose Krita's managed server folder as Roodini's engine. Its Python and model layout differs, and Roodini may install nodes or Python packages that affect Krita. Use **Download ComfyUI** or a separate manual/portable ComfyUI for Roodini. Sharing Krita's checkpoints without copying is still under testing and is not included in this checkout.

### ComfyUI Desktop

**Choose folder does not support the older Electron Desktop layout.** Its data folder has `.venv` and models, while `main.py` lives in the application resources. Selecting either half does not give Roodini the right Python, model paths and launch options together. Earlier automatic discovery of Desktop's data folder was not sufficient to establish support.

A newer Desktop installation that has `main.py` and `.venv` together inside its actual ComfyUI checkout passes the normal folder check. That is layout detection, not an end-to-end Desktop compatibility test, and Desktop-managed shared model paths are not automatically imported. For now use a separate portable or manual ComfyUI for Roodini.

## What Download ComfyUI does (Windows)

Roodini checks your graphics card, free disk space and port 8188 first. It downloads the official Windows portable build into `%LOCALAPPDATA%\Roodini\ComfyUI`. The main [NVIDIA build](models.md#comfyui-backend) is about 2 GB to download and 4.7 GB unpacked. Allow room for both during setup.

Roodini checks the archive against its published SHA-256, unpacks it with Windows' own `tar.exe`, adds the inpaint nodes and OpenCV, and remembers the folder. You do not need Git. Roodini for PhotoCraft and Roodini for GIMP use the same folder.

With an AMD Radeon RX 7000 or newer it fetches ComfyUI's version for AMD cards instead, from the same release and checked the same way (see [AMD graphics cards](#amd-graphics-cards)). For an older Radeon it points to ComfyUI's AMD instructions, after which you choose "I already have ComfyUI". Without a card it can use, it says so and offers the download only as "very slow" (the processor does the work).

The download includes ComfyUI and its own Python with the packages needed to run it. You do not need to install the ComfyUI Desktop app separately. It does not include image models. Open the model manager afterwards and choose what to download: LaMa is about 0.2 GB and DreamShaper 8 Inpainting about 2 GB. Larger models and their extra files are listed in [Models](models.md#models-and-their-licenses).

### Long Windows paths

Keep ComfyUI near the drive root, for example `C:\AI\ComfyUI`. Deeply nested folders can cause a missing-file error during startup, including a Transformers file with `audio_spectrogram_transformer` in its name. This can happen before the graphics card does any work.

Roodini checks the projected dependency path before downloading or starting ComfyUI. If it is too long, use a shorter location and choose it in Roodini. For an existing portable installation, close its engine first and move the whole portable folder, including Python and models, to the shorter location. For an installation managed by another app, keep its files in place; a short Windows directory junction can provide another path to the same folder. Do not move only the models or change graphics drivers to address this error.

## AMD graphics cards

AMD support originated in OpenFill for PhotoCraft 0.2.2 and OpenFill for GIMP 2.0.0-beta.6. A user [tested PhotoCraft 0.2.2 on an RX 7800 XT](https://github.com/beckettharriman/openfill/issues/3): Create, Fill, Remove and Expand worked with DreamShaper and LaMa after shortening the engine path. Other AMD cards and models still need testing. If you try it, please tell me how it went on [Issues](https://github.com/Omegadarling/Roodini/issues), good or bad.

ComfyUI runs on AMD cards through ROCm, AMD's version of CUDA. LaMa, MAT, the SD 1.5 and SDXL models and the Fooocus inpaint patch are plain PyTorch, so they should work the same as on NVIDIA. The GGUF versions of FLUX.1 Fill and Qwen Image Edit go through ComfyUI-GGUF, which has an open report of noise-only images on an RX 7900 with ROCm ([issue 300](https://github.com/city96/ComfyUI-GGUF/issues/300)). On an AMD card the model manager says so next to them and leaves them out of Recommended for this PC. Roodini reads the card's name and graphics memory without AMD's tools (from DXGI or the driver's registry key on Windows, `/sys/class/drm` on Linux), so Recommended for this PC fits AMD cards too.

ComfyUI sets what it needs for AMD cards itself (attention, MIOpen), so Roodini adds no options. If pictures come out black, add `--fp32-vae` in Extra ComfyUI options (GIMP: Generative Fill Settings > Connection and troubleshooting; PhotoCraft: gear icon, Engine).

### AMD on Windows

ComfyUI makes a Windows version for AMD cards, `ComfyUI_windows_portable_amd.7z` (PyTorch 2.9.1 with ROCm 7.2.1). It runs on the Radeon RX 7000 and RX 9000 series, Radeon PRO W7000 and AI PRO R9000, and the Ryzen AI 300 and Ryzen AI Max chips (Radeon 880M, 890M, 8050S, 8060S). With one of those, **Download ComfyUI** gets it instead of the NVIDIA version: about 1.6 GB (about 6 GB unpacked), from the same ComfyUI release, checked against its SHA-256. Keep the AMD graphics driver up to date.

Older Radeons (RX 6000 and earlier, and the Radeon 780M and 760M) are not covered by it. For those, ComfyUI's [instructions for AMD on Windows](https://github.com/comfyanonymous/ComfyUI#amd-gpus-windows-rocm-100) use AMD's newer PyTorch packages, which also run RDNA 2 (RX 6000) cards. They need Windows 11 and 64-bit Python 3.13. In October 2026 they come down to:

```powershell
git clone https://github.com/comfyanonymous/ComfyUI.git
cd ComfyUI
py -3.13 -m venv venv
venv\Scripts\pip install --index-url https://stable.repo.amd.com/rocm/whl-next/ "torch[device-all]==2.13.0+rocm10.0.0" "torchvision[device-all]==0.28.0+rocm10.0.0" "torchaudio==2.11.0.2+rocm10.0.0"
venv\Scripts\pip install -r requirements.txt opencv-python-headless
```

Then press **Choose folder** (PhotoCraft) or **I already have ComfyUI** (GIMP) and pick that `ComfyUI` folder. DirectML and ZLUDA are not supported: ComfyUI itself warns that DirectML "barely works", and ZLUDA is a separate, unofficial fork.

### AMD on Linux

Install ComfyUI with PyTorch for ROCm, as [ComfyUI's instructions](https://github.com/comfyanonymous/ComfyUI#amd-gpus-linux) say:

```sh
git clone https://github.com/comfyanonymous/ComfyUI.git ~/ComfyUI
cd ~/ComfyUI
python3 -m venv venv
venv/bin/pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/rocm7.2
venv/bin/pip install -r requirements.txt opencv-python-headless
```

Your user needs to be in the `render` and `video` groups (`sudo usermod -aG render,video $USER`, then log out and in). Then choose `~/ComfyUI` in the panel (PhotoCraft) or run `sh install.sh --comfy-dir ~/ComfyUI` (GIMP).

ROCm officially supports the RX 7700 and up and the RX 9000 series on Linux. The RX 6700 and 6600 (and other RDNA 2 cards except the 6800 and 6900) need `HSA_OVERRIDE_GFX_VERSION=10.3.0`, and the Radeon 780M and 760M `11.0.0`, as ComfyUI's README says. Roodini sets that by itself when it starts ComfyUI for one of those cards (unless you set it already) and writes it in its log.

## Install script options (GIMP)

| `install.ps1` | `install.sh` | Does |
|---|---|---|
| `-Link` | `--link` | Links the plug-in to your checkout instead of copying it, for development. |
| `-ProfileDir <dir>` | `--profile-dir <dir>` | Installs into a specific GIMP profile. `GIMP3_DIRECTORY` works too. |
| `-ComfyDir <dir>` | `--comfy-dir <dir>` | Uses this ComfyUI instead of looking for one. |
| `-DetectComfy` | | Lists the ComfyUI installs found on this PC. |
| `-KeepOpenFill` | `--keep-openfill` | Leaves the old OpenFill plug-in installed alongside Roodini. |
| `-Uninstall` | `--uninstall` | Removes the plug-in. Keeps your settings and never touches models. |
| `-RemoveConfig` | `--remove-config` | With uninstall, also deletes the Roodini settings folder for this GIMP profile. |
| `-ListModels`, `-Model <id>` | | Lists or downloads a model without opening GIMP, with resume and checksum. |

The plug-in installs as `gimp-roodini/` and keeps settings in `<GIMP profile>/roodini/config.json`.

For a gated download with `install.ps1 -Model <id>`, first [save your Hugging Face key in GIMP](models.md#models-that-need-a-hugging-face-login). Run the script under the same Windows account. It reads the key from Roodini's key store for that profile and ignores `HF_TOKEN`.

## Uninstall

If you want to remove the [saved Hugging Face key](security.md#the-hugging-face-token), use **Forget** before uninstalling. On Windows, removing the GIMP settings folder also deletes that profile's encrypted key file. On macOS and Linux, removing the folder leaves the key in your system keyring.

- **PhotoCraft on Windows:** run `Install Roodini for PhotoCraft.cmd --uninstall` from a command prompt in the unzipped folder.
- **PhotoCraft on Linux:** `roodini-photocraft-uninstall`.
- **GIMP on Windows:** `powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall` in the unzipped folder (add `-RemoveConfig` to delete the settings too).
- **GIMP on macOS and Linux:** `sh install.sh --uninstall` (add `--remove-config` to delete the settings too).

PhotoCraft and GIMP stay installed. Your models stay in your ComfyUI folder, and ComfyUI stays where it is.

## If something goes wrong

For a GIMP bug report, turn on **Verbose log** in Settings and repeat the steps that caused the problem. Check the relevant log lines for personal paths and prompts before including them in an [issue](https://github.com/Omegadarling/Roodini/issues). Keep keys, tokens, `config.json` and `keys.json` out of the report.

- **PhotoCraft was opened another way:** open it with "PhotoCraft with Roodini" (or the menu entry the installer set up on Linux). A PhotoCraft opened another way has no control channel; Roodini notices and asks you to close it and open it again.
- **Where things are kept:** `%APPDATA%\Roodini for PhotoCraft` on Windows and `~/.config/roodini-photocraft` on Linux for the PhotoCraft version, `<GIMP profile>/roodini` for the GIMP plug-in. See [Upgrading from OpenFill](#upgrading-from-openfill) for earlier GIMP settings.

### One-click uninstall (PhotoCraft 0.2.3)

Close Roodini, open **Uninstall Roodini for PhotoCraft**, then confirm. On Windows it is in the Start menu; on Linux it is in the app menu; on macOS it is in `~/Applications`. PhotoCraft, settings and models stay in place. The command-line uninstall steps above still work for older installations. The Mac command-line uninstall and reinstall passed on the M3; the confirmation dialog still needs a hands-on check.
