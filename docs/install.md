# Installing Roodini

The short steps are in the guides: [PhotoCraft](../photocraft/README.md#help-install) and [GIMP](#roodini-for-gimp-3). This page has the rest: Linux and macOS, AMD cards, a ComfyUI of your own, the install script options, updating and uninstalling.

## What you need

- **Local models** run in ComfyUI. On Windows, Roodini can [download it for you](#what-download-comfyui-does-windows). On Linux and macOS, set it up once. If you already have ComfyUI, point Roodini at it.
- **Graphics memory** depends on the model. Allow 8 GB or more for SDXL and FLUX. LaMa (Remove) and the SD 1.5 models run on less. Without a supported card, ComfyUI can use the processor, which takes minutes per fill. See [AMD graphics cards](#amd-graphics-cards) for Radeon setup.
- **Disk space** for local models varies from about 0.2 GB for LaMa to 27 GB for the full FLUX.1 Fill model. Check the [model list](models.md#models-and-their-licenses) before downloading.
- **For PhotoCraft:** 64-bit Windows 10 (version 1803 or newer) or 11, Linux, or a Mac with Apple silicon. This version was checked with PhotoCraft 0.24.6, and with 0.25.0 on Windows ([on which computers](#what-was-tried)). The brush in **Remove** and a plain color behind a thing need PhotoCraft 0.24 or newer. On Windows you need nothing else: Roodini gets PhotoCraft and brings its own Python along. Elsewhere it uses the system's Python 3.10 or newer if that has Tk and Pillow 10.3 or newer, and can bring one along if not. Without Tk, Roodini opens as a [page in your browser](#use-comfyuis-python).
- **For GIMP:** GIMP 3.2 or newer on Windows, Linux or macOS. Roodini uses GIMP's own Python and needs no extra packages.

In PhotoCraft, **Settings › Manage models** on Roodini’s toolbar gets models and shows how large each one is. In GIMP, open **Filters > Roodini > Generative Fill Settings > Models**.

For [cloud services in PhotoCraft](../photocraft/README.md#help-cloud) or [models that require a Hugging Face login](models.md#models-that-need-a-hugging-face-login), save your key in Roodini's settings. On Linux, make sure `secret-tool` is installed and a keyring such as GNOME Keyring or KWallet is running.

### What was tried

Version 0.57.0 went through all automatic tests on Windows 11, Linux and macOS. 0.56.1 and 0.55.1 were updated to it on all three, and a broken later version was taken back by itself. It was tried by hand on Windows 11 with PhotoCraft 0.25.0, and opened with every tool and card on Linux and on a Mac. Simulated beginners used unfinished versions of it on Windows 11.

What follows was tried with earlier versions, in December 2026, with PhotoCraft 0.24.6 unless another is named. The third point was tried with version 0.54.0, the first with 0.56, the second with 0.56.1, the others with 0.55:

- **Windows 11 with PhotoCraft 0.25.0:** Select with its slider, a box, Make exact and Paint; Remove, Edit, Generate and Expand, with Keep, Discard, Bring back and Undo. The AI ran on another computer.
- **Updating by itself,** on Windows 11 with PhotoCraft 0.25.0, on a Mac with Apple silicon, and on Ubuntu 24.04 with PhotoCraft 0.23.1 on a virtual screen: **Update now**, going back, an update when PhotoCraft closes, and a broken new version, after which the old one came back by itself. 0.55.1 and 0.56.0 were updated to 0.56.1, and 0.56.1 to versions made up for this. The files lay on the computer itself, not on GitHub. Finding a version on the real GitHub and downloading it was tried with earlier versions.
- **Windows 11 with NVIDIA cards:** everything else, from the setup on an empty computer to the update from 0.51.2 with the download and the uninstaller.
- **A Mac with Apple silicon:** installing, opening every tool and card, removing a small thing without AI, uninstalling. Not with AI models there.
- **Linux,** Ubuntu 24.04 on an ARM processor with PhotoCraft 0.23.1, on a virtual screen: installing, opening every tool and card, selecting by words, removing and editing with a ComfyUI on the same computer, uninstalling. Without the brush in Remove and the plain color behind a thing, which that PhotoCraft does not have. Not on a desktop such as GNOME or KDE.
- **Not tried:** Windows 10, Windows on ARM, AMD and Intel cards, a tablet pen.

In GIMP, Roodini was last tried in October 2026.

## Roodini for PhotoCraft

What to do after installing is in the [guide](../photocraft/README.md).

### Windows

1. [Download Roodini for Windows](https://github.com/Omegadarling/Roodini/releases/latest/download/Roodini-for-PhotoCraft-Windows.zip), 40 MB.
2. Open the downloaded file, then the folder in it, and double-click **Install Roodini for PhotoCraft**. If Windows asks whether to run it, click **Run**.

That is all. A window opens, says what this computer can do and how much there is to download, and asks one question. After **Set it up**, Roodini gets everything else: PhotoCraft, the AI engine and its models. PhotoCraft opens by itself after a few minutes, with a sample picture for your first removal, while the rest is still loading.

From then on, open **PhotoCraft with Roodini** in the Start menu or on the desktop. PhotoCraft's own icon opens it without Roodini.

**Windows says it blocked the file, and there is no Run button?** Right-click the downloaded file, choose **Properties**, tick **Unblock**, click **OK**, and open it again.

**You have ComfyUI already, or want the AI to run on another computer?** Choose **Other ways** in that window.

#### The small print

- **Before you press Set it up, nothing is downloaded.** If you close the window then, nothing stays on your computer. If you close it later, everything that was loaded stays, and the setup goes on from there the next time you open **PhotoCraft with Roodini** or the downloaded file.
- **No administrator is needed.** PhotoCraft comes from [its makers](https://github.com/storytold/photocraft/releases), with their own installer, for your user only. Roodini opens that file only if it carries their signature. On a computer that allows no installers, Roodini unpacks PhotoCraft's portable version instead. A PhotoCraft older than 0.24.0 is brought up to date; if it was installed for everyone, Windows asks for permission once. If you cannot give it, answer **No** a second time: Roodini then unpacks the portable version for you alone. Only if your Windows lacks Microsoft's Visual C++ runtime, which the AI engine needs, does Windows ask for permission once.
- **Nothing starts with Windows.** While parts are still missing and you close PhotoCraft, a small window goes on loading them. Close it, and the setup rests until you open PhotoCraft with Roodini again.
- **Your photos stay on your computer.** Roodini asks GitHub, Hugging Face, python.org and pypi.org for files, and Microsoft for one that Windows may lack, or whether your network wants a sign-in. Once a day it asks GitHub whether there is a newer Roodini; you can turn that off. It tells them nothing about you.
- **Every file is checked before it is used,** against a SHA-256 that comes with Roodini, or for PhotoCraft the one its makers list. A new version of Roodini is checked against the SHA-256 that stands beside it on GitHub. Two are checked in another way: Microsoft's file by Microsoft's signature, and the ComfyUI add-on for inpainting by its commit.

| Folder | What is in it |
|---|---|
| `%LOCALAPPDATA%\Roodini for PhotoCraft\app` | Roodini |
| `%LOCALAPPDATA%\Roodini for PhotoCraft\runtime` | Its own Python 3.13 with Tk and Pillow: the plain files from [python.org](https://www.python.org/downloads/windows/) and [pypi.org](https://pypi.org/project/pillow/). Nothing is registered, and no other program sees it |
| `%LOCALAPPDATA%\Roodini for PhotoCraft\PhotoCraft` | PhotoCraft's portable version, only where its installer cannot be used |
| `%LOCALAPPDATA%\Roodini for PhotoCraft\downloads`, `setup` | Files on their way. Both are gone when all is done |
| `%LOCALAPPDATA%\Roodini for PhotoCraft\update`, `updated.json` | A new version on its way, and after an update the one you had before, for going back. The small file notes how the last update went |
| `%LOCALAPPDATA%\Roodini\ComfyUI` | The AI engine and its models, unless you chose another place |
| `%APPDATA%\Roodini for PhotoCraft` | Your settings and Roodini's logs |

**To update,** open **Settings › Updates** on Roodini's toolbar and click **Update now**. If that button is not there yet, click **Look for a new version** first. [What it does](../photocraft/README.md#help-updates). Versions up to 0.54 have no such button: do the same two steps with the new download. It asks once and keeps your settings, computers, models and the AI engine. If PhotoCraft is open, it asks you to close it first.

#### If something is in the way

- **Windows blocks a part of Roodini:** that is Smart App Control, which stops programs without a signature. Pillow and parts of the AI engine have none yet. Roodini cannot run here while it is on. The window has a link to what Microsoft says about it.
- **Windows did not let Roodini start:** usually a rule of your company. Ask the person who looks after the computer. A Python with Tk that is installed for everyone may be allowed: Roodini looks for one by itself.
- **Another program is holding Roodini's new files:** your virus scanner is still looking at them. Open the file again in a few minutes.
- **This network wants you to sign in, or there is no way to GitHub:** the window says which, tries again by itself, and goes on where it stopped. Some networks in companies, schools and hotels block such files. Another one usually helps, for example your phone's.
- **PhotoCraft could not be installed:** get it from [its own page](https://getartcraft.com/apps/photocraft). As soon as it is there, the window goes on. **Details** has the reason that Windows gave.
- **PhotoCraft closes right after it starts:** press **Start PhotoCraft alone**. If that does not work either, its graphics driver is the usual reason.
- **You opened the file inside the zip and it asks you to unzip:** right-click the zip file, choose **Extract All**, and open the file there.

#### The small download, for every system

[Releases](https://github.com/Omegadarling/Roodini/releases/latest) also have `roodini-photocraft-*.zip` with the same program, but without Python in it. Unzip it before you open **Install Roodini for PhotoCraft.cmd**. On Windows it gets the same Python from python.org and pypi.org once you press a key. If it cannot, it looks for a Python 3.10 or newer that is on the computer, and adds Pillow to it for your user. Older releases still have OpenFill in their names.

With an argument, for example `--uninstall`, or with a Python named in [`ROODINI_PYTHON`](#use-comfyuis-python), the installer runs in the black window instead. It then needs a PhotoCraft that is already installed.

### Linux

Download `roodini-photocraft-*.zip` from [Releases](https://github.com/Omegadarling/Roodini/releases/latest) and unzip it.

1. Roodini needs Python 3.10 or newer with Tk, and Pillow 10.3 or newer. The system's own are best, because their letters look best. On Fedora: `sudo dnf install python3-pillow python3-tkinter`. On Debian 13, Ubuntu 25.04 and newer ones: `sudo apt install python3-pil python3-tk`. Older ones, such as Ubuntu 24.04 and Debian 12, have a Pillow that is too old: skip this step there. What is missing the installer adds for your user where the system allows that. Otherwise it offers to bring a Python of its own along (40 MB, no admin rights, only for Roodini).
2. [Set up ComfyUI](#set-up-comfyui-yourself-linux-macos), if you don’t have it.
3. Run `sh install.sh` in the unzipped folder. No PhotoCraft yet? The installer offers to download the official Linux build (SHA-256 checked, no admin rights).
4. Open PhotoCraft the usual way: from the app menu, or by opening an image in the file manager. Roodini comes with it. Its card **Set up Roodini** finds `~/ComfyUI` and gets the models once you say so. If ComfyUI is in another folder, choose **Other ways** there, then **I already have ComfyUI**, and pick it.

The installer gives PhotoCraft's menu entry to Roodini (a copy in `~/.local/share/applications` that starts PhotoCraft through Roodini). To keep them apart, run `sh install.sh --separate-icon` and use **PhotoCraft with Roodini**.

**To update,** open **Settings › Updates** on Roodini's toolbar and click **Update now**. If that button is not there yet, click **Look for a new version** first. [What it does](../photocraft/README.md#help-updates). Versions up to 0.54 have no such button: close PhotoCraft, unzip the new download and run `sh install.sh` in it, with `--separate-icon` if you used that before. Your settings, computers and models stay.

On Linux the toolbar does not follow PhotoCraft’s window, and **Ctrl+Alt+O** works only after a click on Roodini. While PhotoCraft runs, open pictures from outside your home folder with its **File › Open**: the file manager gives them a second PhotoCraft without Roodini.

### macOS

Follow [PhotoCraft on macOS](#photocraft-on-macos). You [set up ComfyUI](#set-up-comfyui-yourself-linux-macos) in step 3 there.

## Set up ComfyUI yourself (Linux, macOS)

Roodini downloads ComfyUI only on Windows. Elsewhere it takes a few commands, once. **Set it up by hand** in Roodini's setup opens this section.

It needs Python 3.10 or newer; the `/usr/bin/python3` of macOS is too old. On Debian and Ubuntu, `sudo apt install python3-venv git` first. If a Mac asks to install the command line tools at the first command, say yes, wait until they are installed and start again.

```sh
git clone https://github.com/comfyanonymous/ComfyUI.git ~/ComfyUI
cd ~/ComfyUI
python3 -m venv venv
venv/bin/pip install torch torchvision torchaudio
venv/bin/pip install -r requirements.txt opencv-python-headless
```

With an AMD card on Linux, use [these steps](#amd-on-linux) instead. Roodini finds `~/ComfyUI` by itself, and starts and stops it for you. For another folder, choose **I already have ComfyUI** and pick it.

## Use ComfyUI's Python

Roodini can also run with a Python of your choice, for example the one that ComfyUI brings along. With the portable ComfyUI on Windows **you get a page in your browser instead of the toolbar over your picture**, because its Python has no Tk. The [guide](../photocraft/README.md) describes the toolbar, so there Roodini's own Python is the better choice. On Linux and macOS you get the toolbar if the Python that made the `venv` has Tk.

Choosing this Python does not change ComfyUI's packages.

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

The browser page runs on this computer only. Keep PhotoCraft open while you use it. Its controls have [other names](photocraft-design.md#the-browser-page) than the toolbar’s. To try this without installing launchers on macOS or Linux, set the same variable and run `sh roodini-photocraft.sh`. Started like that, Roodini neither looks for new versions nor updates itself.

### After updating PhotoCraft

The launcher looks for PhotoCraft each time it starts, rather than storing a version number. An update in the usual installed location should be found automatically. Roodini keeps its ComfyUI folder setting and models separate from the PhotoCraft installation. Explicit `--photocraft` or `PHOTOCRAFT_BIN` paths take priority. Portable copies, moved apps or old symlinks may still point to an older version, so keep one intended copy in the standard location or update that explicit path. A future PhotoCraft API change may still need a Roodini update.

## Roodini for GIMP 3

The plug-in for GIMP does not update itself. For a newer one, close GIMP, download the project page's ZIP again and run the installer as the first time. Your settings and models stay.

### Upgrading from OpenFill

Close GIMP before running the installer. By default, the installer moves a verified copy of the old OpenFill plug-in to `<GIMP profile>/roodini-backups`. If the folder is a link or the installer cannot verify its contents, it leaves the folder in place and warns you. To keep both plug-ins, use `-KeepOpenFill` with `install.ps1` or `--keep-openfill` with `install.sh`.

If your old settings are in `<GIMP profile>/openfill`, the installer leaves them in place. Roodini copies them on first use. Check that your ComfyUI folder and models are available before removing any old files. Removing Roodini with `-RemoveConfig` or `--remove-config` removes only its own settings under `<GIMP profile>/roodini`.

For scripts, use the `python-fu-roodini-*` procedures. Roodini also registers the earlier `python-fu-openfill-*` names when the original plug-in is absent. When both plug-ins are installed, OpenFill handles the earlier names.

### Windows

1. Install [GIMP 3.2](https://www.gimp.org/downloads/). Open it once, then close it.
2. On the [project page](https://github.com/Omegadarling/Roodini), choose **Code**, then **Download ZIP**. Unzip it and double-click `Install Roodini for GIMP.cmd`.
3. Restart GIMP and run `Filters > Roodini > Generative Fill...`. If ComfyUI isn't found, **Download ComfyUI** sets it up for you, or **I already have ComfyUI** lets you pick an existing install.
4. When the model manager opens, get LaMa (0.2 GB) and DreamShaper 8 Inpainting (2 GB).

### Manual install on Windows

`Install Roodini for GIMP.cmd` is a thin wrapper around `install.ps1`, which you can read. It copies the plug-in, looks for an existing ComfyUI (portable build, ComfyUI Desktop, Stability Matrix, Pinokio), and has `-Uninstall`, `-Link` and headless model downloads. From a clone, close GIMP and run:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

ComfyUI by hand: download the portable build from the [ComfyUI releases](https://github.com/Comfy-Org/ComfyUI/releases), extract it (Windows 11 can open `.7z` with `tar -xf`; on Windows 10 use [7-Zip](https://www.7-zip.org/)), and point Roodini at the folder that holds `python_embeded` in `Filters > Roodini > Generative Fill Settings`. Any other ComfyUI checkout with a `venv` works too. The Models tab adds the [comfyui-inpaint-nodes](https://github.com/Acly/comfyui-inpaint-nodes) at the commit pinned in `models/catalog.json`, together with OpenCV, which fills and Generative Expand need to continue the picture into the new area. If OpenCV is still missing when you run a fill, Roodini says so and installs it in the background. To add it yourself:

```powershell
python_embeded\python.exe -s -m pip install opencv-python-headless
```

To make the release zips yourself: `python tools/make_release_zip.py` (GIMP) and `python tools/make_photocraft_zip.py` (PhotoCraft, the small one). The Windows download needs the two files of Roodini's own Python, exactly as [photocraft/pins.json](../photocraft/pins.json) names them. Put them into a folder, or let `--download` fetch what is missing there:

```sh
python tests/check_pins.py    # do their publishers still list the same files?
python tools/make_photocraft_zip.py --windows --runtime ../roodini-runtime --download
```

A release has both zips, and those files once more by themselves: the starter gets them there when python.org or pypi.org cannot be reached. The tool prints their names. Roodini's update needs three things more: the tag `photocraft-v<version>`, the file `SHA256SUMS.txt`, and that GitHub shows the release as the latest one. A Roodini that you change and give to others asks the project named in `RELEASES` in `photocraft/roodini_photocraft/updates.py`: put your own there, or it replaces itself with ours.

### macOS

Tested end to end in October 2026 on a MacBook Air M3 (16 GB, macOS 14.7) with GIMP 3.2.6. The Download ComfyUI button is Windows-only, so ComfyUI is set up once in Terminal.

1. Install GIMP 3.2 from [gimp.org](https://www.gimp.org/downloads/) (or `brew install --cask gimp`), open it once and quit it.
2. [Set up ComfyUI](#set-up-comfyui-yourself-linux-macos) in `~/ComfyUI`. The `/usr/bin/python3` that comes with macOS is too old, so use one from [python.org](https://www.python.org/downloads/macos/) or `brew install python@3.13`:

   ```sh
   git clone https://github.com/comfyanonymous/ComfyUI.git ~/ComfyUI
   cd ~/ComfyUI
   python3.13 -m venv venv
   venv/bin/pip install torch torchvision torchaudio
   venv/bin/pip install -r requirements.txt opencv-python-headless
   ```

   Without OpenCV (`opencv-python-headless`) Generative Expand paints the new border from a flat color. If you leave it out, Roodini installs it into this venv the first time a fill needs it, and tells you.
3. On the [project page](https://github.com/Omegadarling/Roodini), choose **Code**, then **Download ZIP**. Unzip it and run `sh install.sh` in that folder. It finds `~/ComfyUI` by itself (otherwise add `--comfy-dir <folder>`).
4. Restart GIMP and run `Filters > Roodini > Generative Fill...`; get LaMa and DreamShaper 8 Inpainting when the model manager opens.

On the M3, a 512 px fill with DreamShaper 8 takes 50 to 90 s once warm, Remove object with LaMa about 5 s, and the first request of a session another 20 to 70 s while ComfyUI loads. A selection larger than about 700 px is filled in tiles, which takes several minutes per tile pass on a Mac; fill large areas in a few smaller pieces. Intel Macs are untested. A fresh [2.0.0-beta.6 check](evidence/macos-gimp-2026-10-26/) on October 26 used a smaller 512 × 384 scene at 25 steps: Fill 38.6 s including startup, LaMa Remove 1.9 s, Expand right by 64 pixels 25.5 s, and Create as a layer 24.6 s. These runs use different settings from the earlier timings.

GIMP's own Python can only be started by GIMP on macOS, so Roodini runs its background helper (the supervisor that starts and stops ComfyUI and does the downloads) with ComfyUI's Python. Roodini's windows show up in the Dock as "Python"; that is how GIMP runs Python plug-ins on macOS.

### PhotoCraft on macOS

Version 0.55 was tried on a Mac [without AI models](#what-was-tried). The last one checked with them there was 0.42. Download `roodini-photocraft-*.zip` from [Releases](https://github.com/Omegadarling/Roodini/releases/latest) and unzip it.

1. Get the macOS DMG from [PhotoCraft releases](https://github.com/storytold/photocraft/releases) and copy PhotoCraft to `/Applications` or `~/Applications`.
2. If your Mac has no Python with Tk, the installer in step 4 offers to bring one of its own along (40 MB, no administrator, only for Roodini). You can also install Python 3.10 or newer from [python.org](https://www.python.org/downloads/macos/) first. Then open the new Python folder in Applications and double-click **Install Certificates.command**, or Roodini may not be able to download models; the installer adds Pillow to it. Or use [ComfyUI's Python](#use-comfyuis-python).
3. [Set up ComfyUI](#set-up-comfyui-yourself-linux-macos), or use the one you have, with its models.
4. Open Terminal in the unzipped `roodini-photocraft-*` folder and run `sh install.sh`.
5. Open `~/Applications/PhotoCraft with Roodini.app`. Its card **Set up Roodini** finds `~/ComfyUI` and gets the models once you say so. If ComfyUI is in another folder, choose **Other ways** there, then **I already have ComfyUI**, and pick it.
6. Open an image and try [your first removal](../photocraft/README.md#help-first-removal).

**To update,** open **Settings › Updates** on Roodini's toolbar and click **Update now**. If that button is not there yet, click **Look for a new version** first. [What it does](../photocraft/README.md#help-updates). Versions up to 0.54 have no such button: close PhotoCraft, unzip the new download and run `sh install.sh` in it. Your settings, computers and models stay.

On macOS the toolbar does not follow PhotoCraft when you move or minimize it, and Select’s arrow works in the small preview, not on the picture. Install does not replace PhotoCraft or change file associations. To remove Roodini, close its PhotoCraft session and open `~/Applications/Uninstall Roodini for PhotoCraft.app`, or run `sh install.sh --uninstall` from the source/archive folder. Settings, PhotoCraft and ComfyUI models stay in place.

At eight steps with a 512 × 384 image, the M3 checks took 20.1 s for Fill, 4.0 s for LaMa Remove, 14.1 s for a 32-pixel Expand on every edge, and 12.1 s for Create. These are small functional checks; eight-step Expand showed edge artifacts. Larger images and more steps take longer. Undo, cancellation, Finder launch, native settings/model lists, engine start/stop, and uninstall/reinstall were also checked. See [the evidence and remaining checks](evidence/macos-photocraft-2026-10-26/). On an Intel Mac, Roodini says that it cannot run the AI there; another computer or a paid service can do that work.

### Linux and Flatpak

Start GIMP once so the profile exists. On the [project page](https://github.com/Omegadarling/Roodini), choose **Code**, then **Download ZIP**. Unzip it, and in that folder run:

```sh
sh install.sh --comfy-dir ~/ComfyUI
```

`install.sh` finds the GIMP 3 profile on Linux and in the Flatpak (`~/.config/GIMP/3.2`). Point `--comfy-dir` at a ComfyUI checkout with a `venv` (it also finds one in `~/ComfyUI`). Tested in October 2026 on Fedora with the GIMP 3.2.6 Flatpak: Generative Fill starts ComfyUI from inside the sandbox and stops it when GIMP closes. The graphics card is read from the NVIDIA driver's own library, or for an AMD card from `/sys/class/drm`, so the Recommended for this PC list is right even inside the Flatpak, which has no `nvidia-smi`. A venv made with `uv venv` has no pip; Roodini adds it with `ensurepip` when it needs to. The Download ComfyUI button is Windows-only.

## Use a ComfyUI you already have

For a normal portable or manual installation:

1. Find the folder you use to start ComfyUI. Select needs ComfyUI 0.45 or newer, so update an older one first. A portable installation contains both `python_embeded` and `ComfyUI`: pick the **outer** folder, not the `ComfyUI` folder inside it. A manual installation contains `main.py` and a `venv` or `.venv` folder.
2. In PhotoCraft's setup, choose **Other ways**, then **I already have ComfyUI**, and pick that folder. Roodini names the one it finds, in your home folder or Downloads, for example, or one that Stability Matrix or Pinokio manages. It uses none that you did not choose. To change it later, open **Settings › Computer › AI engine settings**, click **Browse** and then **Save settings**. In GIMP, use **I already have ComfyUI** on the setup screen or change the ComfyUI folder in Generative Fill Settings.
3. Keep its Python environment and models in place.
4. Open **Manage models** (PhotoCraft) or **Models** (GIMP). Supported files appear there. Roodini recognizes SD 1.5 inpainting, SDXL and FLUX.1 Fill files; not every model that ComfyUI runs is supported. For FLUX 3, Qwen Image 2.1, FIBO and other newer models in PhotoCraft, start ComfyUI yourself and [connect to it](../photocraft/README.md#help-computers) instead of picking its folder.
5. Pick an installed model and try a small selection. A model may need extra files or nodes, which Models will show.

Choosing a folder saves its location. Later, generation and model installation can add Roodini's node pack, other required nodes or Python packages to that engine. When you uninstall a model, only the model itself goes, and the helper files that Roodini downloaded for it. For an engine managed by another app, use the guidance below first. Models stored only through `extra_model_paths.yaml` are not all discovered by Roodini's local scanner yet. While ComfyUI has such a file, helper files with common names, such as `clip_l`, stay when you uninstall a model: one of those models may need them.

### Krita AI Diffusion (Acly)

Do not choose Krita's managed server folder as Roodini's engine. Its Python and model layout differs, and Roodini may install nodes or Python packages that affect Krita. Use **Download ComfyUI** or a separate manual/portable ComfyUI for Roodini. Sharing Krita's checkpoints without copying is still under testing and is not included in this checkout.

### ComfyUI Desktop

On macOS and Linux, Roodini's setup leads to **Comfy Desktop**, the newer app of ComfyUI's makers, and looks for it by itself. That was not tried on a real computer yet. If Roodini does not find it, [set ComfyUI up yourself](#set-up-comfyui-yourself-linux-macos).

**Roodini does not support the older Electron Desktop layout.** Its data folder has `.venv` and models, while `main.py` lives in the application resources. Selecting either half does not give Roodini the right Python, model paths and launch options together. Earlier automatic discovery of Desktop's data folder was not sufficient to establish support.

A newer Desktop installation that has `main.py` and `.venv` together inside its actual ComfyUI checkout passes the normal folder check. That is layout detection, not an end-to-end Desktop compatibility test, and Desktop-managed shared model paths are not automatically imported. For now use a separate portable or manual ComfyUI for Roodini.

## What Download ComfyUI does (Windows)

In GIMP this is the button **Download ComfyUI**. In PhotoCraft it is a part of the setup and begins after **Set it up**; there ComfyUI is called the AI engine. Roodini checks your graphics card, free disk space and port 8188 first. It downloads the official Windows portable build into `%LOCALAPPDATA%\Roodini\ComfyUI`. The main [NVIDIA build](models.md#comfyui-backend) is about 2 GB to download and 4.7 GB unpacked. GIMP offers the download only when 12 GB are free.

Roodini checks the archive against its published SHA-256, unpacks it with Windows' own `tar.exe`, adds the inpaint nodes and OpenCV, and remembers the folder. You do not need Git. Roodini for PhotoCraft and Roodini for GIMP use the same folder.

PhotoCraft's setup also says how much room everything needs, takes `C:\Roodini\ComfyUI` instead if your user name has letters that a part of the engine cannot read, and lets you choose another folder with **Change the place**. On a computer without a graphics card for this, it gets only the small parts, which the processor can do.

With an AMD Radeon RX 7000 or newer it fetches ComfyUI's version for AMD cards instead, from the same release and checked the same way (see [AMD graphics cards](#amd-graphics-cards)). For an older Radeon, GIMP points to [ComfyUI's AMD instructions](#amd-on-windows), after which you choose "I already have ComfyUI". PhotoCraft's setup gets only the small parts there, unless you set up such a ComfyUI first. With an Intel Arc card it fetches ComfyUI's version for Intel cards, about 1.5 GB. Without a card it can use, GIMP says so and offers the download only as "very slow" (the processor does the work).

The download includes ComfyUI and its own Python with the packages needed to run it. You do not need to install the ComfyUI Desktop app separately. It does not include image models. PhotoCraft's setup gets those as well. In GIMP, open the model manager afterwards and choose what to download: LaMa is about 0.2 GB and DreamShaper 8 Inpainting about 2 GB. Larger models and their extra files are listed in [Models](models.md#models-and-their-licenses).

### Long Windows paths

Keep ComfyUI near the drive root, for example `C:\AI\ComfyUI`. Deeply nested folders can cause a missing-file error during startup, including a Transformers file with `audio_spectrogram_transformer` in its name. This can happen before the graphics card does any work.

Roodini checks the projected dependency path before downloading or starting ComfyUI. If it is too long, use a shorter location and choose it in Roodini. For an existing portable installation, close its engine first and move the whole portable folder, including Python and models, to the shorter location. For an installation managed by another app, keep its files in place; a short Windows directory junction can provide another path to the same folder. Do not move only the models or change graphics drivers to address this error.

## AMD graphics cards

AMD support originated in OpenFill for PhotoCraft 0.2.2 and OpenFill for GIMP 2.0.0-beta.6. A user [tested PhotoCraft 0.2.2 on an RX 7800 XT](https://github.com/beckettharriman/openfill/issues/3): Create, Fill, Remove and Expand worked with DreamShaper and LaMa after shortening the engine path. Other AMD cards and models still need testing. If you try it, please tell me how it went on [Issues](https://github.com/Omegadarling/Roodini/issues), good or bad.

ComfyUI runs on AMD cards through ROCm, AMD's version of CUDA. LaMa, MAT, the SD 1.5 and SDXL models and the Fooocus inpaint patch are plain PyTorch, so they should work the same as on NVIDIA. The GGUF versions of FLUX.1 Fill and Qwen Image Edit go through ComfyUI-GGUF, which has an open report of noise-only images on an RX 7900 with ROCm ([issue 300](https://github.com/city96/ComfyUI-GGUF/issues/300)). On an AMD card the model manager says so next to them and leaves them out of Recommended for this PC. Roodini reads the card's name and graphics memory without AMD's tools (from DXGI or the driver's registry key on Windows, `/sys/class/drm` on Linux), so Recommended for this PC fits AMD cards too.

ComfyUI sets what it needs for AMD cards itself (attention, MIOpen), so Roodini adds no options. If pictures come out black, add `--fp32-vae` in Extra ComfyUI options (GIMP: Generative Fill Settings > Connection and troubleshooting; PhotoCraft: **Settings › Computer › AI engine settings**).

### AMD on Windows

ComfyUI makes a Windows version for AMD cards, `ComfyUI_windows_portable_amd.7z` (PyTorch 2.9.1 with ROCm 7.2.1). It runs on the Radeon RX 7000 and RX 9000 series, Radeon PRO W7000 and AI PRO R9000, and the Ryzen AI 300 and Ryzen AI Max chips (Radeon 880M, 890M, 8050S, 8060S). With one of those, **Download ComfyUI** gets it instead of the NVIDIA version: about 1.6 GB (about 6 GB unpacked), from the same ComfyUI release, checked against its SHA-256. Keep the AMD graphics driver up to date.

Older Radeons (RX 6000 and earlier, and the Radeon 780M and 760M) are not covered by it. For those, ComfyUI's [instructions for AMD on Windows](https://github.com/Comfy-Org/ComfyUI/blob/master/docs/installation.md#amd-gpus-windows-rocm-100) use AMD's newer PyTorch packages, which also run RDNA 2 (RX 6000) cards. They need Windows 11 and 64-bit Python 3.13. In October 2026 they come down to:

```powershell
git clone https://github.com/comfyanonymous/ComfyUI.git
cd ComfyUI
py -3.13 -m venv venv
venv\Scripts\pip install --index-url https://stable.repo.amd.com/rocm/whl-next/ "torch[device-all]==2.13.0+rocm10.0.0" "torchvision[device-all]==0.28.0+rocm10.0.0" "torchaudio==2.11.0.2+rocm10.0.0"
venv\Scripts\pip install -r requirements.txt opencv-python-headless
```

Then choose **I already have ComfyUI** and pick that `ComfyUI` folder. DirectML and ZLUDA are not supported: ComfyUI itself warns that DirectML "barely works", and ZLUDA is a separate, unofficial fork.

### AMD on Linux

Install ComfyUI with PyTorch for ROCm, as [ComfyUI's instructions](https://github.com/Comfy-Org/ComfyUI/blob/master/docs/installation.md#amd-gpus-linux) say:

```sh
git clone https://github.com/comfyanonymous/ComfyUI.git ~/ComfyUI
cd ~/ComfyUI
python3 -m venv venv
venv/bin/pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/rocm7.2
venv/bin/pip install -r requirements.txt opencv-python-headless
```

Your user needs to be in the `render` and `video` groups (`sudo usermod -aG render,video $USER`, then log out and in). Roodini for PhotoCraft finds `~/ComfyUI` by itself. For GIMP, run `sh install.sh --comfy-dir ~/ComfyUI`.

ROCm officially supports the RX 7700 and up and the RX 9000 series on Linux. The RX 6700 and 6600 (and other RDNA 2 cards except the 6800 and 6900) need `HSA_OVERRIDE_GFX_VERSION=10.3.0`, and the Radeon 780M and 760M `11.0.0`, as [ComfyUI's instructions](https://github.com/Comfy-Org/ComfyUI/blob/master/docs/installation.md#for-amd-cards-not-officially-supported-by-rocm) say. Roodini sets that by itself when it starts ComfyUI for one of those cards (unless you set it already) and writes it in its log.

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

- **PhotoCraft:** close it, open **Uninstall Roodini for PhotoCraft** and confirm. It is in the Start menu on Windows, in the app menu on Linux and in `~/Applications` on a Mac. From a terminal: `"Install Roodini for PhotoCraft.cmd" --uninstall` in the unzipped folder (Windows, in Command Prompt), `roodini-photocraft-uninstall` (Linux), `sh install.sh --uninstall` (Mac). Roodini's own Python goes with it.
- **GIMP on Windows:** `powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall` in the unzipped folder (add `-RemoveConfig` to delete the settings too).
- **GIMP on macOS and Linux:** `sh install.sh --uninstall` (add `--remove-config` to delete the settings too).

PhotoCraft and GIMP stay installed, and so do your settings and photos. Only a PhotoCraft that Roodini had to unpack itself, on a computer without installers, goes with it.

On Windows, the uninstaller asks once whether to delete the AI engine and its parts too, and says how much room that makes. If you say yes, whatever in the engine's folder is not Roodini's is moved out of it first: models from elsewhere, workflows and pictures into a folder `kept` beside it, add-ons of yours into `kept-add-ons`. If you say no, everything stays in `%LOCALAPPDATA%\Roodini\ComfyUI`, or where you put it. A ComfyUI of your own is never touched. Say no if you still use Roodini in GIMP, which shares that engine.

## If something goes wrong

For a GIMP bug report, turn on **Verbose log** in Settings and repeat the steps that caused the problem. Check the relevant log lines for personal paths and prompts before including them in an [issue](https://github.com/Omegadarling/Roodini/issues). Keep keys, tokens, `config.json` and `keys.json` out of the report.

- **PhotoCraft:** see [If something goes wrong](../photocraft/README.md#help-trouble) in the guide.
- **Where things are kept:** `%APPDATA%\Roodini for PhotoCraft` on Windows, `~/.config/roodini-photocraft` on Linux and `~/Library/Application Support/Roodini for PhotoCraft` on a Mac for the PhotoCraft version, `<GIMP profile>/roodini` for the GIMP plug-in. See [Upgrading from OpenFill](#upgrading-from-openfill) for earlier GIMP settings.
