# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Install Roodini for PhotoCraft for this user, so PhotoCraft opens with Roodini from its
usual icon (Linux) or from a "PhotoCraft with Roodini" shortcut (Windows).

    python -m roodini_photocraft.install [--get-photocraft] [--separate-icon] [--uninstall]

- copies Roodini to ~/.local/share/roodini-photocraft/app and writes the command
  ~/.local/bin/roodini-photocraft;
- installs PhotoCraft for this user if it is missing and you agree (the official Linux
  build from GitHub, its SHA-256 checked), no administrator rights needed;
- gives PhotoCraft's menu entry to Roodini: a copy of PhotoCraft's own entry in
  ~/.local/share/applications whose command is Roodini's launcher (it starts PhotoCraft).
  ``--separate-icon`` adds "PhotoCraft with Roodini" instead and leaves PhotoCraft's entry
  alone. ``--uninstall`` takes all of it back out.

On Windows: Roodini goes to %LOCALAPPDATA%\\Roodini for PhotoCraft, with "PhotoCraft with
Roodini" in the Start menu and on the desktop; PhotoCraft's own shortcut and file types stay
as they are.

Over a copy installed as OpenFill (0.48 and earlier), its shortcuts, menu entries, commands and
macOS apps are replaced only where they are provably the ones it made (Windows: the shortcut starts
its launcher, from its folder; Linux: the entry carries its marker line and runs its command; macOS:
the app's bundle id). Its folders stay as they were, for going back and for safety.

Nothing outside your home folder is changed, except an old shortcut in the Start menu for all users.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import plistlib
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import places

DESKTOP_ID = "ai.storyteller.photocraft.desktop"
SEPARATE_ID = "roodini-photocraft.desktop"
UNINSTALL_ID = "roodini-photocraft-uninstall.desktop"
MARKER = "X-Roodini-Launcher=true"
BACKUP = ".roodini-backup"
COMMAND = "roodini-photocraft"
UNINSTALL_COMMAND = "roodini-photocraft-uninstall"
# What OpenFill for PhotoCraft (0.48 and earlier) wrote: recognised, and replaced only where provably its own.
LEGACY_MARKERS = ("X-OpenFill-Launcher=true",)
LEGACY_BACKUPS = (".openfill-backup",)
LEGACY_SEPARATE_IDS = ("openfill-photocraft.desktop",)
LEGACY_UNINSTALL_IDS = ("openfill-photocraft-uninstall.desktop",)
LEGACY_COMMANDS = {"openfill-photocraft": COMMAND, "openfill-photocraft-uninstall": UNINSTALL_COMMAND}
# The second line of a command its installer wrote, then the module it starts.
COMMAND_HEADERS = (
    "# Roodini for PhotoCraft (written by its installer",
    "# Removes Roodini for PhotoCraft (written by its installer)",
    "# OpenFill for PhotoCraft (written by its installer",
    "# Removes OpenFill for PhotoCraft (written by its installer)",
)
ICON_DIR = Path("roodini_photocraft/static")
RELEASES = "https://api.github.com/repos/storytold/photocraft/releases/latest"
USER_AGENT = "Roodini"


def data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def share_dir() -> Path:
    return data_home() / places.XDG


def legacy_share_dirs() -> list[Path]:
    """Where OpenFill for PhotoCraft kept its copy on Linux (and the PhotoCraft it downloaded), beside share_dir()."""
    return [share_dir().parent / name for name in places.LEGACY_XDG]


def bin_dir() -> Path:
    return Path.home() / ".local" / "bin"


def source_root() -> Path:
    """The unpacked release folder (or the repo's photocraft/ folder with the core beside it)."""
    return Path(__file__).resolve().parent.parent


def _ours(text: str) -> bool:
    """A menu entry Roodini's installer wrote, or OpenFill's: it carries one of their marker lines exactly."""
    lines = set(text.splitlines())
    return any(marker in lines for marker in (MARKER, *LEGACY_MARKERS))


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


# copying Roodini ----------------------------------------------------------------------------


def copy_app(dest: Path) -> None:
    """Copy the companion, the Roodini core and the model lists to ``dest`` (replacing it).

    Refuses a folder the release scripts manage (it holds ``.versions``): replacing it would lose every kept version."""
    if (dest / ".versions").exists():
        raise RuntimeError(f"{dest} holds the versions the release scripts installed; update it with those instead.")
    src = source_root()
    core = next(
        (
            folder / "roodini"
            for folder in (src, src.parent / "gimp-roodini", src.parent / "gimp-openfill")
            if (folder / "roodini").is_dir()
        ),
        src.parent / "gimp-roodini" / "roodini",
    )
    models = src / "models" if (src / "models").is_dir() else src.parent / "models"
    staging = dest.with_name(dest.name + ".new")
    shutil.rmtree(staging, ignore_errors=True)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "tests", "e2e")
    shutil.copytree(src / "roodini_photocraft", staging / "roodini_photocraft", ignore=ignore)
    shutil.copytree(core, staging / "roodini", ignore=ignore)
    staging.joinpath("models").mkdir()
    for name in ("catalog.json", "comfy_setup.json"):
        shutil.copy2(models / name, staging / "models" / name)
    for name in ("README.md", "CHANGELOG.md", "LICENSE", "roodini-photocraft.sh"):
        for folder in (src, src.parent):
            if (folder / name).is_file():
                shutil.copy2(folder / name, staging / name)
                break
    old = dest.with_name(dest.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    try:
        if dest.exists():
            dest.rename(old)
        staging.rename(dest)
    except OSError:
        # Windows: a running program keeps the folder busy. Copy the new files over it instead.
        shutil.copytree(staging, dest, dirs_exist_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)


def _our_command(path: Path) -> bool:
    """A command in ~/.local/bin that Roodini's or OpenFill's installer wrote (never decided from a loose match)."""
    lines = _read(path).splitlines()
    if len(lines) < 3 or lines[0] != "#!/bin/sh" or not lines[1].startswith(COMMAND_HEADERS):
        return False
    runs = {f'exec "{bin_dir() / name}" "$@"' for name in (COMMAND, UNINSTALL_COMMAND)}
    return any(
        line in runs or (line.startswith("exec ") and line.split(" -m ", 1)[-1].split(" ", 1)[0].rstrip('"')
                         in ("roodini_photocraft", "roodini_photocraft.install", "openfill_photocraft",
                             "openfill_photocraft.install"))
        for line in lines[2:]
    )


def _foreign_command(path: Path) -> bool:
    """Something at ``path`` that is not a command Roodini's or OpenFill's installer wrote, so it is never written
    over or removed. A symbolic link is never theirs (they write plain files): writing through it would change the
    file of another program."""
    if path.is_symlink():
        return True
    return path.exists() and not _our_command(path)


def taken_commands() -> list[Path]:
    """Roodini's command names in ~/.local/bin that something else already has (another program's file or link)."""
    return [bin_dir() / name for name in (COMMAND, UNINSTALL_COMMAND) if _foreign_command(bin_dir() / name)]


def commands_taken_message(taken: list[Path]) -> str:
    return (f"{', '.join(map(str, taken))} already exist{'s' if len(taken) == 1 else ''} and "
            f"{'is' if len(taken) == 1 else 'are'} not Roodini's. Rename {'it' if len(taken) == 1 else 'them'}, "
            "then run this installer again.")


def write_command(app: Path, python: str) -> Path:
    """~/.local/bin/roodini-photocraft: starts the installed copy with this Python. Refuses (FileExistsError) where
    another program's file or link has the name: it is never written over."""
    taken = taken_commands()
    if taken:
        raise FileExistsError(commands_taken_message(taken))
    path = bin_dir() / COMMAND
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "#!/bin/sh\n"
        f"# Roodini for PhotoCraft (written by its installer; remove with: {UNINSTALL_COMMAND})\n"
        f'export PYTHONPATH="{app}${{PYTHONPATH:+:$PYTHONPATH}}"\n'
        f'exec "{python}" -m roodini_photocraft "$@"\n',
        encoding="utf-8",
    )
    path.chmod(0o755)
    uninstall = bin_dir() / UNINSTALL_COMMAND
    uninstall.write_text(
        "#!/bin/sh\n"
        "# Removes Roodini for PhotoCraft (written by its installer)\n"
        f'export PYTHONPATH="{app}${{PYTHONPATH:+:$PYTHONPATH}}"\n'
        f'exec "{python}" -m roodini_photocraft.install --uninstall "$@"\n',
        encoding="utf-8",
    )
    uninstall.chmod(0o755)
    return path


def forward_legacy_commands() -> list[Path]:
    """The commands OpenFill's installer wrote (openfill-photocraft, openfill-photocraft-uninstall) start Roodini's
    from now on, so a script or habit that types the old name keeps working. Only where the file is provably theirs."""
    changed = []
    for old, new in LEGACY_COMMANDS.items():
        path = bin_dir() / old
        if path.is_symlink() or not path.is_file() or not _our_command(path):
            continue  # a link is never written through: its file may be another program's
        path.write_text(
            "#!/bin/sh\n"
            f"# Roodini for PhotoCraft (written by its installer under OpenFill's old name; remove with: "
            f"{UNINSTALL_COMMAND})\n"
            f'exec "{bin_dir() / new}" "$@"\n',
            encoding="utf-8",
        )
        path.chmod(0o755)
        changed.append(path)
    return changed


# PhotoCraft ---------------------------------------------------------------------------------


def latest_release() -> dict:
    req = urllib.request.Request(RELEASES, headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def linux_asset(release: dict) -> tuple[str, str, str]:
    """(tarball name, its URL, SHA256SUMS URL) for this machine."""
    arch = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}.get(
        platform.machine().lower(), platform.machine().lower()
    )
    name = f"photocraft-{release['tag_name'].lstrip('v')}-linux-{arch}.tar.gz"
    assets = {a["name"]: a["browser_download_url"] for a in release.get("assets") or []}
    sums = next((url for n, url in assets.items() if n.startswith("SHA256SUMS")), "")
    if name not in assets or not sums:
        raise RuntimeError(f"PhotoCraft {release['tag_name']} has no Linux build for {arch}.")
    return name, assets[name], sums


def download(url: str, dest: Path, label: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if total and sys.stdout.isatty():
                print(f"\r  {label}: {done * 100 // total}%", end="", flush=True)
    if sys.stdout.isatty():
        print()


def install_photocraft() -> Path:
    """Download and unpack the latest PhotoCraft for Linux into the share folder; its binary."""
    release = latest_release()
    name, url, sums_url = linux_asset(release)
    target = share_dir() / name.removesuffix(".tar.gz")
    if (target / "bin" / "photocraft").is_file():
        return target / "bin" / "photocraft"
    share_dir().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=share_dir()) as tmp:
        tarball, sums = Path(tmp) / name, Path(tmp) / "SHA256SUMS"
        print(f"Downloading PhotoCraft {release['tag_name']} ...")
        download(sums_url, sums, "checksums")
        download(url, tarball, name)
        want = next((line.split()[0] for line in sums.read_text().splitlines() if line.strip().endswith(name)), "")
        got = hashlib.sha256(tarball.read_bytes()).hexdigest()
        if not want or want.lower() != got:
            raise RuntimeError(f"The PhotoCraft download did not match its published SHA-256 ({got}).")
        unpack = Path(tmp) / "unpack"
        with tarfile.open(tarball) as tf:
            tf.extractall(unpack, filter="data")
        top = next(unpack.iterdir())
        top.rename(target)
    return target / "bin" / "photocraft"


# the menu entry -----------------------------------------------------------------------------


def desktop_sources(photocraft: str | None) -> list[Path]:
    """Where PhotoCraft's own menu entry may be, best first."""
    dirs = [
        Path(d) / "applications" for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    ]
    dirs += [
        data_home() / "flatpak" / "exports" / "share" / "applications",
        Path("/var/lib/flatpak/exports/share/applications"),
    ]
    if photocraft:
        dirs.insert(0, Path(photocraft).resolve().parent.parent / "share" / "applications")
    return [d / DESKTOP_ID for d in dirs if (d / DESKTOP_ID).is_file()]


def entry_for(command: Path, original: str | None, separate: bool, icon: str) -> str:
    """A menu entry that starts ``command`` (Roodini's launcher) with the images it is given."""
    if original is None:
        original = (
            "[Desktop Entry]\nType=Application\nName=PhotoCraft\nGenericName=Image Editor\n"
            f"Icon={icon}\nTerminal=false\nCategories=Graphics;RasterGraphics;2DGraphics;\n"
            "MimeType=image/png;image/jpeg;image/webp;image/tiff;image/bmp;image/gif;"
            "image/vnd.adobe.photoshop;image/x-photoshop;\nExec=photocraft %F\n"
        )
    out = []
    section = ""
    for line in original.splitlines():
        if line.startswith("["):
            section = line
            if section != "[Desktop Entry]":
                break  # the entry's actions start PhotoCraft without Roodini: leave them out
        key = line.split("=", 1)[0]
        if key in ("TryExec", "DBusActivatable", "Actions", "X-Flatpak", "X-Flatpak-RenamedFrom"):
            continue
        if line in (MARKER, *LEGACY_MARKERS):
            continue
        if key == "Exec":
            line = f'Exec="{command}" %F'
        if separate and key == "Name":
            line = "Name=PhotoCraft with Roodini"
        if separate and key == "MimeType":
            continue  # the separate icon does not take over opening images
        if separate and (key == "Icon" or key.startswith("Icon[")):
            continue  # replace PhotoCraft's default and localized icons with one Roodini icon
        out.append(line)
    if separate:
        out.append(f"Icon={icon}")
    out.append(MARKER)
    return "\n".join(out) + "\n"


def copy_icons(photocraft: str | None) -> str:
    """The icon name the entry can use: PhotoCraft's, copied from a tarball when needed."""
    if not photocraft:
        return "image-x-generic"
    share = Path(photocraft).resolve().parent.parent / "share" / "icons"
    if share.is_dir() and not Path("/usr/share/icons/hicolor/256x256/apps/ai.storyteller.photocraft.png").is_file():
        for png in share.rglob("ai.storyteller.photocraft.*"):
            dest = data_home() / "icons" / png.relative_to(share)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(png, dest)
    return "ai.storyteller.photocraft"


def refresh_menus(folder: Path) -> None:
    for tool in (["update-desktop-database", str(folder)], ["kbuildsycoca6", "--noincremental"], ["kbuildsycoca5"]):
        if shutil.which(tool[0]):
            subprocess.run(tool, capture_output=True, timeout=60)


def plain_entry(binary: Path) -> Path:
    """PhotoCraft's own menu entry and ``photocraft`` command for a PhotoCraft Roodini
    downloaded (the tarball has no installer of its own)."""
    folder = data_home() / "applications"
    folder.mkdir(parents=True, exist_ok=True)
    sources = desktop_sources(str(binary))
    text = sources[0].read_text(encoding="utf-8", errors="replace") if sources else entry_for(binary, None, False, "x")
    lines = []
    for line in text.splitlines():
        key = line.split("=", 1)[0]
        if key == "Exec":
            line = f'Exec="{binary}" %F'
        elif key == "TryExec":
            line = f"TryExec={binary}"
        elif line in (MARKER, *LEGACY_MARKERS):
            continue
        lines.append(line)
    copy_icons(str(binary))
    entry = folder / DESKTOP_ID
    entry.write_text("\n".join(lines) + "\n", encoding="utf-8")
    link = bin_dir() / "photocraft"
    if not link.exists() and not link.is_symlink():
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(binary)
    return entry


def _backups(entry: Path) -> list[Path]:
    """Where the artist's own entry of this name is kept while Roodini's (or OpenFill's) replaces it, newest first."""
    return [entry.with_name(entry.name + suffix) for suffix in (BACKUP, *LEGACY_BACKUPS)]


def install_entry(command: Path, photocraft: str | None, separate: bool) -> Path:
    folder = data_home() / "applications"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (SEPARATE_ID if separate else DESKTOP_ID)
    if target.is_file() and not _ours(_read(target)):
        # A PhotoCraft entry of the user's own: put back on uninstall. One already kept stays the one put back.
        kept = any(backup.exists() for backup in _backups(target))
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        target.rename(target.with_name(f"{target.name}{BACKUP}-{stamp}") if kept else _backups(target)[0])
    sources = [p for p in desktop_sources(photocraft) if p != target]
    original = sources[0].read_text(encoding="utf-8", errors="replace") if sources else None
    icon = str(share_dir() / "app" / ICON_DIR / "joey.png") if separate else copy_icons(photocraft)
    target.write_text(entry_for(command, original, separate, icon), encoding="utf-8")
    refresh_menus(folder)
    return target


def _put_back(entry: Path) -> bool:
    """Bring back the artist's own entry this one replaced, if it was kept and nothing stands in its place now."""
    if entry.exists():
        return False
    for backup in _backups(entry):
        if backup.is_file():
            backup.rename(entry)
            return True
    return False


def _runs_command(text: str, names) -> bool:
    """The entry's Exec starts one of the commands ``names`` in ~/.local/bin (as its installer wrote it)."""
    wanted = {str(bin_dir() / name) for name in names}
    for line in text.splitlines():
        rest = line[5:] if line.startswith("Exec=") else ""
        if rest.startswith('"') and '"' in rest[1:]:
            command = rest[1:rest.index('"', 1)].replace("\\\\", "\\")
        else:
            command = rest.split(" ", 1)[0]
        if command and command in wanted:
            return True
    return False


def retire_legacy_entries() -> list[Path]:
    """Remove the separate and uninstall menu entries OpenFill's installer made: Roodini's replace them. Only an
    entry with OpenFill's marker line that runs OpenFill's command; an entry of the artist's own it had set aside
    comes back."""
    folder = data_home() / "applications"
    removed = []
    for name in (*LEGACY_SEPARATE_IDS, *LEGACY_UNINSTALL_IDS):
        entry = folder / name
        text = _read(entry) if entry.is_file() else ""
        if text and _ours(text) and _runs_command(text, LEGACY_COMMANDS):
            entry.unlink()
            removed.append(entry)
            _put_back(entry)
    if removed:
        refresh_menus(folder)
    return removed


# install / uninstall -------------------------------------------------------------------------


def ask(question: str) -> bool:
    if not sys.stdin.isatty():
        return False
    return input(f"{question} [Y/n] ").strip().lower() in ("", "y", "yes")


# Windows ------------------------------------------------------------------------------------

WINDOWS_NAME = "PhotoCraft with Roodini"
UNINSTALL_NAME = "Uninstall Roodini for PhotoCraft"
BOOT = "Roodini for PhotoCraft.pyw"
UNINSTALL_BOOT = "Uninstall Roodini for PhotoCraft.pyw"
# The shortcut names and starters OpenFill for PhotoCraft used.
LEGACY_WINDOWS_NAMES = ("PhotoCraft with OpenFill",)
LEGACY_UNINSTALL_NAMES = ("Uninstall OpenFill for PhotoCraft",)
LEGACY_BOOTS = {"OpenFill for PhotoCraft.pyw": "start", "Uninstall OpenFill for PhotoCraft.pyw": "uninstall"}
BOOTS = {BOOT: "start", UNINSTALL_BOOT: "uninstall", **LEGACY_BOOTS}
DESCRIPTION = "PhotoCraft with Roodini (generative fill on your own GPU)"
# The description (tooltip) OpenFill gave its shortcuts: with the name, the label an old shortcut is known by.
LEGACY_DESCRIPTIONS = ("PhotoCraft with OpenFill (generative fill on your own GPU)",)
SHORTCUT_BACKUPS = "shortcuts-before-roodini-"
UNINSTALL_TEXT = '''import os, re, sys
from pathlib import Path

app = Path(os.path.dirname(os.path.abspath(__file__)))
# This installer puts the packages beside this file; a versioned layout keeps one folder per version (versions.py).
kept = sorted((p for p in (app / ".versions").glob("*") if (p / "roodini_photocraft" / "install.py").is_file()),
              key=lambda p: tuple(int(n) for n in re.findall(r"\\d+", p.name)), reverse=True)
sys.path.insert(0, str(app if (app / "roodini_photocraft" / "install.py").is_file() or not kept else kept[0]))
from roodini_photocraft.install import uninstall_windows_dialog
raise SystemExit(uninstall_windows_dialog())
'''


def windows_home() -> Path:
    return places.windows_home()


def legacy_windows_homes() -> list[Path]:
    """The folders OpenFill for PhotoCraft used, beside windows_home(); never changed here."""
    return places.legacy_windows_homes(windows_home())


def windows_shortcut_paths() -> list[Path]:
    appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    desktop = Path(os.environ.get("USERPROFILE") or Path.home()) / "Desktop"
    return [
        appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{WINDOWS_NAME}.lnk",
        desktop / f"{WINDOWS_NAME}.lnk",
    ]


def common_shortcut_folders() -> list[Path]:
    """The Start menu and desktop for all users, where an older install may have put its shortcut."""
    folders = []
    if os.environ.get("PROGRAMDATA"):
        folders.append(Path(os.environ["PROGRAMDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    if os.environ.get("PUBLIC"):
        folders.append(Path(os.environ["PUBLIC"]) / "Desktop")
    return folders


def windows_uninstall_shortcut() -> Path:
    return windows_shortcut_paths()[0].with_name(f"{UNINSTALL_NAME}.lnk")


def uninstall_windows_dialog() -> int:
    import ctypes

    message = ctypes.windll.user32.MessageBoxW
    if (
        message(
            None,
            "Close Roodini first. Remove Roodini for PhotoCraft?\n\n"
            "PhotoCraft, your settings and ComfyUI models stay in place.",
            "Remove Roodini?",
            0x24,  # yes/no, question
        )
        != 6
    ):
        return 0
    try:
        uninstall_windows()
    except OSError as err:
        message(None, str(err), "Could not remove Roodini", 0x10)
        return 1
    message(None, "PhotoCraft, your settings and models are still there.", "Roodini removed", 0x40)
    return 0


def _ps_quote(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def make_shortcut(link: Path, target: str, arguments: str, workdir: Path, icon: str) -> None:
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + _ps_quote(link) + "); "
        f"$s.TargetPath = {_ps_quote(target)}; $s.Arguments = {_ps_quote(arguments)}; "
        f"$s.WorkingDirectory = {_ps_quote(workdir)}; $s.IconLocation = {_ps_quote(icon)}; "
        f"$s.Description = {_ps_quote(DESCRIPTION)}; $s.Save()"
    )
    link.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, capture_output=True)


def read_shortcut(link: Path) -> dict | None:
    """A Windows shortcut's target, arguments, working folder, icon and description (its tooltip), or None when it
    cannot be read."""
    script = (
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + _ps_quote(link) + "); "
        "[pscustomobject]@{target=$s.TargetPath; arguments=$s.Arguments; workdir=$s.WorkingDirectory; "
        "icon=$s.IconLocation; description=$s.Description} | ConvertTo-Json -Compress"
    )
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, timeout=60
        )
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        data = json.loads(done.stdout.decode("utf-8", "replace").strip() or "null") if not done.returncode else None
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _same(a, b) -> bool:
    return bool(str(a)) and bool(str(b)) and os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(
        os.path.normpath(str(b))
    )


def owned_shortcut(info: dict | None, homes: list[Path]) -> str | None:
    """"start" or "uninstall" when a shortcut is provably one Roodini's or OpenFill's installer made for a copy in
    one of ``homes``: it runs Python with exactly one quoted argument, a starter of theirs in that copy's app folder,
    and works in that folder. None for anything else (the artist's own shortcuts, PhotoCraft's)."""
    if not info:
        return None
    if Path(str(info.get("target") or "")).name.lower() not in ("python.exe", "pythonw.exe"):
        return None
    arguments = str(info.get("arguments") or "").strip()
    if len(arguments) < 3 or arguments[0] != '"' or arguments[-1] != '"' or '"' in arguments[1:-1]:
        return None
    starter = Path(arguments[1:-1])
    kind = BOOTS.get(starter.name)
    if kind is None:
        return None
    for home in homes:
        app = home / "app"
        if _same(starter.parent, app) and _same(info.get("workdir") or "", app):
            return kind
    return None


def _labelled(link: Path) -> str | None:
    """"start" or "uninstall" by a shortcut's label (its name, as the Start menu shows it): Roodini's names and the
    ones OpenFill used. None for any other name."""
    name = link.name[:-4] if link.name.lower().endswith(".lnk") else link.name
    if name in (WINDOWS_NAME, *LEGACY_WINDOWS_NAMES):
        return "start"
    if name in (UNINSTALL_NAME, *LEGACY_UNINSTALL_NAMES):
        return "uninstall"
    return None


def shortcut_kind(link: Path, homes: list[Path], info: dict | None = None) -> str | None:
    """"start" or "uninstall" when ``link`` is provably a shortcut Roodini's or OpenFill's installer made for the copy
    in one of ``homes``: its label is one of theirs, and its target, arguments and working folder (owned_shortcut)
    start that copy's starter of the same kind. None for anything else, a shortcut of a copy in another folder too."""
    kind = _labelled(link)
    if kind is None or not link.is_file():
        return None
    return kind if owned_shortcut(read_shortcut(link) if info is None else info, homes) == kind else None


def repointable(link: Path, homes: list[Path]) -> str | None:
    """shortcut_kind of an old shortcut that cannot be removed and is changed in place instead (the Start menu for all
    users): its description must also be one Roodini's or OpenFill's installer gave its shortcuts."""
    info = read_shortcut(link)
    if not info or str(info.get("description") or "") not in (DESCRIPTION, *LEGACY_DESCRIPTIONS):
        return None
    return shortcut_kind(link, homes, info)


def taken_shortcuts(home: Path) -> list[str]:
    """Roodini's shortcuts (Start menu, desktop, uninstall) whose names something else already has: a shortcut made
    for a copy of Roodini in another folder, or anyone's. Those are never replaced or removed for ``home``."""
    return [str(link) for link in (*windows_shortcut_paths(), windows_uninstall_shortcut())
            if (link.exists() or link.is_symlink()) and shortcut_kind(link, [home]) is None]


class ShortcutsTaken(OSError):
    """windows_shortcuts found Roodini's shortcut names taken (taken_shortcuts) and changed nothing."""

    def __init__(self, links: list[str]):
        super().__init__(
            "These shortcuts start another copy of Roodini or something else, so they were left as they are: "
            + "; ".join(links) + ". Remove that copy with its own Uninstall shortcut, or rename these shortcuts, "
            "then install again.")
        self.links = links


def _write_in_place(link: Path, raw: bytes) -> None:
    """Put ``raw`` back into ``link`` without making a new file (its folder may allow none)."""
    with link.open("r+b") as f:
        f.seek(0)
        f.write(raw)
        f.truncate()


def _windows_icon(app: Path) -> str:
    """The Joey icon for the shortcuts: the plain installer's copy, else app/joey.ico, copied from the newest kept
    version (a version folder may be removed later; the icon must outlive it)."""
    plain = app / ICON_DIR / "joey.ico"
    if plain.is_file():
        return f"{plain},0"
    icon = app / "joey.ico"
    if not icon.is_file():
        versions = sorted((app / ".versions").glob(f"*/{ICON_DIR.as_posix()}/joey.ico"), reverse=True)
        if versions:
            shutil.copy2(versions[0], icon)
    return f"{icon},0"


def write_uninstall_boot(app: Path) -> Path:
    """The starter of "Uninstall Roodini for PhotoCraft": for the plain installer and the release scripts alike."""
    path = app / UNINSTALL_BOOT
    path.write_text(UNINSTALL_TEXT, encoding="utf-8")
    return path


def retire_legacy_shortcuts(homes: list[Path], replacement: dict[str, tuple], keep: Path,
                            others: str = "left: not one OpenFill made") -> list[dict]:
    """The shortcuts OpenFill made, under any of its names, in this user's and all users' Start menu and desktop.
    Each one that is provably its own for a copy in ``homes`` (shortcut_kind: label and target) is copied to ``keep``
    and removed; where it cannot be removed (the all-users Start menu), it is pointed at Roodini instead
    (``replacement[kind]``: make_shortcut's arguments), only when its description is OpenFill's too (repointable),
    and checked after; a change that does not check out is put back. Anything else is left alone (``others``).
    Returns what was done with each, for the receipt."""
    folders = []
    for folder in [p.parent for p in windows_shortcut_paths()] + common_shortcut_folders():
        if not any(_same(folder, seen) for seen in folders):
            folders.append(folder)
    done = []
    for folder in folders:
        for name in (*LEGACY_WINDOWS_NAMES, *LEGACY_UNINSTALL_NAMES):
            link = folder / f"{name}.lnk"
            if not link.is_file():
                continue
            kind = shortcut_kind(link, homes)
            if kind is None:
                done.append({"link": str(link), "action": others})
                continue
            keep.mkdir(parents=True, exist_ok=True)
            backup = keep / f"{len(list(keep.iterdir()))}-{link.name}"
            shutil.copy2(link, backup)
            if backup.read_bytes() != link.read_bytes():
                done.append({"link": str(link), "action": "left: its backup did not match"})
                continue
            try:
                link.unlink()
                action = "removed"
            except OSError:
                action = "left: could not be removed or changed"
                if kind in replacement and repointable(link, homes) == kind:
                    try:
                        make_shortcut(link, *replacement[kind])
                    except (OSError, subprocess.SubprocessError):
                        pass
                    if shortcut_kind(link, [Path(replacement[kind][2]).parent]) == kind:
                        action = "pointed at Roodini (could not be removed)"
                    elif link.read_bytes() != backup.read_bytes():
                        _write_in_place(link, backup.read_bytes())
                        action = "left: changing it did not check out, so it was put back as it was"
            done.append({"link": str(link), "action": action, "backup": str(backup)})
    return done


def windows_shortcuts(home: Path, python: str) -> dict:
    """Shortcuts for the copy in ``home``: "PhotoCraft with Roodini" in the Start menu and on the desktop, and
    "Uninstall Roodini for PhotoCraft", made with ``python`` (pythonw.exe beside it when there is one) and checked.
    Then the shortcuts OpenFill made for this copy or the one before the rename are retired (retire_legacy_shortcuts),
    their copies kept in ``home/backups/shortcuts-before-roodini-<time>``. For the plain installer and the release
    scripts (which write the receipt from what this returns).

    A shortcut of the same name that is not this copy's (another copy of Roodini, in another folder, or anyone's) is
    never replaced: ShortcutsTaken is raised before anything is made."""
    taken = taken_shortcuts(home)
    if taken:
        raise ShortcutsTaken(taken)
    app = home / "app"
    pythonw = Path(python).with_name("pythonw.exe")
    target = str(pythonw if pythonw.is_file() else python)
    icon = _windows_icon(app)
    if not (app / UNINSTALL_BOOT).is_file():
        write_uninstall_boot(app)
    start = (target, f'"{app / BOOT}"', app, icon)
    remove = (target, f'"{app / UNINSTALL_BOOT}"', app, icon)
    links = windows_shortcut_paths()
    for link in links:
        make_shortcut(link, *start)
    make_shortcut(windows_uninstall_shortcut(), *remove)
    made = [*links, windows_uninstall_shortcut()]
    missing = [str(link) for link in made if not link.is_file()]
    if missing:
        raise OSError(f"Could not make the shortcuts {missing}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    keep = home / "backups" / f"{SHORTCUT_BACKUPS}{stamp}"
    retired = retire_legacy_shortcuts([home, *places.legacy_windows_homes(home)], {"start": start, "uninstall": remove},
                                      keep)
    return {"shortcuts": [str(link) for link in links], "uninstall": str(windows_uninstall_shortcut()),
            "shortcut_icon": icon, "python": target, "retired": retired}


def install_windows(python: str) -> int:
    sys.path.insert(0, str(source_root()))
    from roodini_photocraft.__main__ import find_photocraft

    found = find_photocraft(None)
    if not found:
        print("PhotoCraft is not installed. Get it from https://github.com/storytold/photocraft/releases")
        print("(the .msi), install it, then run this again.")
        return 1
    taken = taken_shortcuts(windows_home())
    if taken:
        print(ShortcutsTaken(taken))
        return 1
    app = windows_home() / "app"
    copy_app(app)
    # The embedded Python of ComfyUI's portable build ignores PYTHONPATH: the starter adds its
    # own folder to the path.
    (app / BOOT).write_text(
        "import os, sys\n"
        "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n"
        "from roodini_photocraft.__main__ import main\n"
        "raise SystemExit(main(sys.argv[1:]))\n",
        encoding="utf-8",
    )
    write_uninstall_boot(app)
    made = windows_shortcuts(windows_home(), python)
    for link in made["shortcuts"]:
        print(f"shortcut: {link}")
    for old in made["retired"]:
        print(f"{old['link']}: {old['action']}")
    print(f"Roodini installed in {app}")
    print(f"Open '{WINDOWS_NAME}' from the Start menu or the desktop.")
    print(f"To remove it: open {UNINSTALL_NAME} in the Start menu.")
    return 0


def uninstall_windows() -> int:
    home = windows_home()
    app = home / "app"
    # Only this copy's shortcuts: one of the same name may start a copy of Roodini in another folder.
    links = [*windows_shortcut_paths(), windows_uninstall_shortcut()]
    mine = [link for link in links if shortcut_kind(link, [home])]
    if app.exists():
        shutil.rmtree(app)
    for link in links:
        if link in mine:
            link.unlink()
            print(f"removed {link}")
        elif link.exists():
            print(f"{link}: left: it does not start this copy of Roodini")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    # Under the old names, only a shortcut this copy took over (pointed at Roodini where it could not be removed).
    # One that still starts the copy installed as OpenFill stays with that copy.
    for old in retire_legacy_shortcuts([home], {}, home / "backups" / f"{SHORTCUT_BACKUPS}{stamp}",
                                       others="left: it does not start this copy of Roodini"):
        print(f"{old['link']}: {old['action']}")
    print(f"Roodini for PhotoCraft is removed. Your settings stay in {places.windows_profile()};")
    print("models stay in your ComfyUI folder.")
    for old in legacy_windows_homes():
        if old.is_dir():
            print(f"The copy installed as OpenFill stays in {old}.")
    return 0


# macOS --------------------------------------------------------------------------------------

MAC_BUNDLE_ID = "com.roodini.photocraft"
LEGACY_MAC_BUNDLE_IDS = ("com.openfill.photocraft",)
MAC_NAME = "PhotoCraft with Roodini"
LEGACY_MAC_APPS = ("PhotoCraft with OpenFill.app", "Uninstall OpenFill for PhotoCraft.app")


def mac_app() -> Path:
    return Path.home() / "Applications" / f"{MAC_NAME}.app"


def mac_uninstall_app() -> Path:
    return mac_app().with_name("Uninstall Roodini for PhotoCraft.app")


def legacy_mac_apps() -> list[Path]:
    return [mac_app().with_name(name) for name in LEGACY_MAC_APPS]


def mac_home() -> Path:
    return places.mac_support()


def owns_mac_app(bundle: Path) -> bool:
    """An app Roodini's or OpenFill's installer made: its bundle id is theirs exactly."""
    ids = {bundle_id + suffix for bundle_id in (MAC_BUNDLE_ID, *LEGACY_MAC_BUNDLE_IDS) for suffix in ("", ".uninstall")}
    try:
        info = plistlib.loads((bundle / "Contents/Info.plist").read_bytes())
        return info.get("CFBundleIdentifier") in ids
    except (OSError, ValueError, plistlib.InvalidFileException):
        return False


def mac_python_command(python: str) -> str:
    # Finder may start a script bundle under Rosetta even with an ARM Python venv.
    machine = platform.machine()
    if sys.platform == "darwin" and machine in ("arm64", "x86_64"):
        return shlex.join(["/usr/bin/arch", "-" + machine, python])
    return shlex.quote(python)


def native_mac_launcher(executable: Path) -> bool:
    """An owned native app keeps its signature and macOS Local Network permission on upgrade."""
    try:
        with executable.open("rb") as file:
            magic = file.read(4)
    except (FileNotFoundError, IsADirectoryError, PermissionError):
        return False
    # 64-bit Mach-O (thin and universal binaries, either byte order).
    return magic.hex() in {"feedfacf", "cffaedfe", "cafebabe", "bebafeca", "cafebabf", "bfbafeca"}


def _mac_executable(bundle: Path) -> Path:
    try:
        name = plistlib.loads((bundle / "Contents/Info.plist").read_bytes()).get("CFBundleExecutable") or ""
    except (OSError, ValueError, plistlib.InvalidFileException):
        name = ""
    return bundle / "Contents" / "MacOS" / (name or "-")


def retire_legacy_mac_apps() -> list[str]:
    """Remove the script apps OpenFill's installer made (by their bundle id); Roodini's replace them. A native,
    signed one stays: its signature and Local Network permission cannot move to the new app."""
    done = []
    for bundle in legacy_mac_apps():
        if not bundle.exists() or not owns_mac_app(bundle):
            continue
        if native_mac_launcher(_mac_executable(bundle)):
            done.append(f"{bundle} stays: it is a signed app. Remove it yourself once {mac_app().name} works.")
            continue
        shutil.rmtree(bundle)
        done.append(f"removed {bundle}")
    return done


def install_mac(python: str) -> int:
    from roodini_photocraft.__main__ import find_photocraft

    if not find_photocraft(None):
        print("Install PhotoCraft in Applications, then run this installer again.")
        return 1
    bundle = mac_app()
    if bundle.exists() and not owns_mac_app(bundle):
        print(f"{bundle} already exists and is not a Roodini launcher. Rename it first.")
        return 1
    uninstaller = mac_uninstall_app()
    if uninstaller.exists() and not owns_mac_app(uninstaller):
        print(f"{uninstaller} already exists and is not a Roodini launcher. Rename it first.")
        return 1
    app = mac_home() / "app"
    copy_app(app)
    contents = bundle / "Contents"
    executable = contents / "MacOS" / "roodini-photocraft"
    # An owned native app here (under the name its Info.plist gives, or the names the installers use) stays as it is.
    native = any(native_mac_launcher(path) for path in (_mac_executable(bundle), executable,
                                                         contents / "MacOS" / "openfill-photocraft"))
    if not native:
        executable.parent.mkdir(parents=True, exist_ok=True)
        executable.write_text(
            "#!/bin/sh\n"
            f"export PYTHONPATH={shlex.quote(str(app))}\n"
            f'exec {mac_python_command(python)} -m roodini_photocraft "$@"\n',
            encoding="utf-8",
        )
        executable.chmod(0o755)
        icon = contents / "Resources" / "joey.icns"
        icon.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(app / ICON_DIR / icon.name, icon)
        (contents / "Info.plist").write_bytes(
            plistlib.dumps(
                {
                    "CFBundleIdentifier": MAC_BUNDLE_ID,
                    "CFBundleName": MAC_NAME,
                    "CFBundleExecutable": executable.name,
                    "CFBundleIconFile": icon.name,
                    "CFBundlePackageType": "APPL",
                    "CFBundleVersion": "1",
                    "NSHighResolutionCapable": True,
                    "NSLocalNetworkUsageDescription": "Find and connect to your ComfyUI servers on the local network.",
                }
            )
        )
    uninstall_contents = uninstaller / "Contents"
    uninstall_executable = uninstall_contents / "MacOS" / "roodini-uninstall"
    uninstall_executable.parent.mkdir(parents=True, exist_ok=True)
    uninstall_executable.write_text(
        "#!/bin/sh\n"
        f"export PYTHONPATH={shlex.quote(str(app))}\n"
        f"exec {mac_python_command(python)} -m roodini_photocraft.install --uninstall-dialog\n",
        encoding="utf-8",
    )
    uninstall_executable.chmod(0o755)
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    info.pop("CFBundleIconFile", None)  # the uninstaller has a separate Resources directory
    info.update(
        CFBundleIdentifier=MAC_BUNDLE_ID + ".uninstall",
        CFBundleName="Uninstall Roodini for PhotoCraft",
        CFBundleExecutable=uninstall_executable.name,
    )
    (uninstall_contents / "Info.plist").write_bytes(plistlib.dumps(info))
    for line in retire_legacy_mac_apps():
        print(line)
    print(f"Open {bundle}. To remove Roodini, open {uninstaller}.")
    return 0


def uninstall_mac() -> int:
    app = mac_home() / "app"
    if app.exists():
        shutil.rmtree(app)
    for bundle in (mac_app(), mac_uninstall_app(), *legacy_mac_apps()):
        if not owns_mac_app(bundle):
            continue
        if bundle in legacy_mac_apps() and native_mac_launcher(_mac_executable(bundle)):
            # Kept by the install as the fallback (retire_legacy_mac_apps): its signature cannot be made again.
            print(f"{bundle} stays: it is a signed app.")
            continue
        shutil.rmtree(bundle)
    print("Roodini is removed. PhotoCraft, settings and ComfyUI models stay in place.")
    return 0


def install(get_photocraft: bool, separate: bool, python: str) -> int:
    if sys.platform == "win32":
        return install_windows(python)
    if sys.platform == "darwin":
        return install_mac(python)
    if sys.platform != "linux":
        print("This installer supports Windows, Linux and macOS.")
        return 2
    taken = taken_commands()
    if taken:
        print(commands_taken_message(taken))
        return 1
    sys.path.insert(0, str(source_root()))
    from roodini_photocraft.__main__ import find_photocraft

    found = find_photocraft(None)
    photocraft = found[0] if found and found[0] != "flatpak" else None
    if not found:
        print("PhotoCraft is not installed.")
        if get_photocraft or ask("Download PhotoCraft (about 85 MB) and install it for you, no admin rights needed?"):
            photocraft = str(install_photocraft())
            plain_entry(Path(photocraft))  # PhotoCraft's own entry: put back if Roodini is removed
            print(f"PhotoCraft installed: {photocraft}")
        else:
            print("Install PhotoCraft (https://github.com/storytold/photocraft/releases), then run this again.")
            return 1
    app = share_dir() / "app"
    copy_app(app)
    command = write_command(app, python)
    entry = install_entry(command, photocraft, separate)
    install_uninstall_entry()
    for old in retire_legacy_entries():
        print(f"removed {old} (Roodini's entry replaces it)")
    for old in forward_legacy_commands():
        print(f"{old} now starts Roodini")
    print(f"Roodini installed in {app}")
    print(f"Menu entry: {entry}")
    if separate:
        print("Open 'PhotoCraft with Roodini' from your app menu.")
    else:
        print("Open PhotoCraft as usual (app menu, or an image from the file manager): Roodini comes with it.")
    print("To remove Roodini: open Uninstall Roodini for PhotoCraft in your app menu.")
    return 0


def install_uninstall_entry() -> Path:
    path = data_home() / "applications" / UNINSTALL_ID
    if path.exists() and not _ours(_read(path)):
        raise FileExistsError(f"{path} is not a Roodini launcher")
    path.parent.mkdir(parents=True, exist_ok=True)
    command = str(bin_dir() / UNINSTALL_COMMAND)
    command = (
        command.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$").replace("%", "%%")
    )
    path.write_text(
        "[Desktop Entry]\nType=Application\nName=Uninstall Roodini for PhotoCraft\n"
        f'Exec="{command}" --uninstall-dialog\nTerminal=false\nIcon=edit-delete\n'
        f"Categories=Utility;\n{MARKER}\n",
        encoding="utf-8",
    )
    refresh_menus(path.parent)
    return path


def uninstall_dialog() -> int:
    if sys.platform == "win32":
        return uninstall_windows_dialog()
    prompt = "Close Roodini first. Remove Roodini for PhotoCraft? PhotoCraft, settings and models stay in place."
    if sys.platform == "darwin":
        confirmed = subprocess.run(
            [
                "osascript",
                "-e",
                'display dialog "' + prompt + '" buttons {"Cancel", "Remove"} default button "Cancel"',
            ],
            capture_output=True,
        )
        if confirmed.returncode:
            return 0
        try:
            uninstall_mac()
        except OSError:
            subprocess.run(
                [
                    "osascript",
                    "-e",
                    'display dialog "Could not remove Roodini. Close it and try again." buttons {"OK"}',
                ],
                check=False,
            )
            return 1
        subprocess.run(
            [
                "osascript",
                "-e",
                'display dialog "Roodini removed. PhotoCraft, settings and models are still there." buttons {"OK"}',
            ],
            check=False,
        )
        return 0
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    try:
        if not messagebox.askyesno("Remove Roodini?", prompt, parent=root):
            return 0
        uninstall()
        messagebox.showinfo("Roodini removed", "PhotoCraft, settings and models are still there.", parent=root)
        return 0
    except OSError as err:
        messagebox.showerror("Could not remove Roodini", str(err), parent=root)
        return 1
    finally:
        root.destroy()


def uninstall(with_photocraft: bool = False) -> int:
    app = share_dir() / "app"
    if app.exists():
        shutil.rmtree(app)
    folder = data_home() / "applications"
    legacy = (*LEGACY_SEPARATE_IDS, *LEGACY_UNINSTALL_IDS)
    for name in (DESKTOP_ID, SEPARATE_ID, UNINSTALL_ID, *legacy):
        entry = folder / name
        text = _read(entry) if entry.is_file() else ""
        # An entry carries the installers' marker line; one of OpenFill's names must also run OpenFill's command, as
        # retire_legacy_entries checks it on the upgrade. Anything else is the artist's or another program's.
        if text and _ours(text) and (name not in legacy or _runs_command(text, LEGACY_COMMANDS)):
            entry.unlink()
            print(f"removed {entry}")
        if _put_back(entry):
            print(f"put back {entry}")
    for name in (COMMAND, UNINSTALL_COMMAND, *LEGACY_COMMANDS):
        path = bin_dir() / name
        if not path.is_symlink() and path.is_file() and _our_command(path):
            path.unlink()
    shares = [share_dir(), *legacy_share_dirs()]
    downloaded = sorted(p for share in shares for p in share.glob("photocraft-*") if p.is_dir())
    if with_photocraft:
        for folder_ in downloaded:
            shutil.rmtree(folder_, ignore_errors=True)
            print(f"removed {folder_} (the PhotoCraft Roodini installed)")
        link = bin_dir() / "photocraft"
        if link.is_symlink() and any(Path(os.readlink(link)).is_relative_to(share) for share in shares):
            link.unlink()
        entry = folder / DESKTOP_ID
        if entry.is_file() and any(f'"{share}{os.sep}' in _read(entry) for share in shares):
            entry.unlink()
    elif downloaded:
        print(f"PhotoCraft stays installed ({downloaded[-1]}); remove it too with --uninstall --with-photocraft.")
    try:
        share_dir().rmdir()
    except OSError:
        pass
    for old in legacy_share_dirs():
        if (old / "app").is_dir():
            print(f"The copy installed as OpenFill stays in {old / 'app'}.")
    refresh_menus(folder)
    print(f"Roodini for PhotoCraft is removed. Your settings stay in ~/.config/{places.XDG};")
    print("models stay in your ComfyUI folder.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="install", description=__doc__.split("\n\n")[0])
    parser.add_argument("--get-photocraft", action="store_true", help="download PhotoCraft without asking")
    parser.add_argument("--separate-icon", action="store_true", help="add a separate menu entry instead")
    parser.add_argument("--uninstall", action="store_true", help="remove Roodini for PhotoCraft")
    parser.add_argument(
        "--with-photocraft", action="store_true", help="with --uninstall: the PhotoCraft it downloaded too"
    )
    parser.add_argument("--uninstall-dialog", action="store_true", help="confirm removal in a window")
    args = parser.parse_args(argv)
    if args.uninstall_dialog:
        return uninstall_dialog()
    if args.uninstall:
        if sys.platform == "darwin":
            return uninstall_mac()
        return uninstall_windows() if sys.platform == "win32" else uninstall(args.with_photocraft)
    return install(args.get_photocraft, args.separate_icon, sys.executable)


if __name__ == "__main__":
    raise SystemExit(main())
