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
as they are. The window that opens first there (first_window.py) uses the same functions.

Over a copy installed as OpenFill (0.48 and earlier), its shortcuts, menu entries, commands and
macOS apps are replaced only where they are provably the ones it made (Windows: the shortcut starts
its launcher, from its folder; Linux: the entry carries its marker line and runs its command; macOS:
the app's bundle id). Its folders stay as they were, for going back and for safety.

Nothing outside your home folder is changed, except an old shortcut in the Start menu for all users.
"""

from __future__ import annotations

import argparse
import filecmp
import json
import os
import platform
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import webbrowser
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from . import own_engine, places, shell_links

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
SETUP_BOOT = "Roodini setup.pyw"  # opens the window before PhotoCraft (first_window.py), here and in the download
KEPT_WITHOUT = (SETUP_BOOT, "roodini-photocraft.sh", "NOTICE")  # what a version that is kept beside others does not need
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # beside a program without one, each command would open its own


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


def installed_version(app: Path) -> str:
    """The version of the copy in ``app``, "" when there is none."""
    match = re.search(r"""__version__[^=\n]*=\s*["']([^"'\n]+)["']""", _read(app / "roodini_photocraft" / "__init__.py"))
    return match[1] if match else ""


def _core_source(src: Path) -> Path:
    """The Roodini core beside the package in a release, in gimp-roodini/ in the repository."""
    return next(
        (
            folder / "roodini"
            for folder in (src, src.parent / "gimp-roodini", src.parent / "gimp-openfill")
            if (folder / "roodini").is_dir()
        ),
        src.parent / "gimp-roodini" / "roodini",
    )


def _model_lists(src: Path) -> list[Path]:
    models = src / "models" if (src / "models").is_dir() else src.parent / "models"
    return [models / name for name in ("catalog.json", "comfy_setup.json")]


def _beside(src: Path) -> list[Path]:
    """What lies beside the packages in a copy, as far as this download has it."""
    names = ("README.md", "CHANGELOG.md", "LICENSE", "NOTICE", "roodini-photocraft.sh", SETUP_BOOT, "pins.json")
    found = (next((folder / name for folder in (src, src.parent) if (folder / name).is_file()), None) for name in names)
    return [file for file in found if file is not None]


def complete(app: Path) -> bool:
    """The copy in ``app`` has its icons and every file of this one, with the same contents: it was not cut off, no virus
    scanner took a file away, and none was lost in a power cut, after which a file can have its name and its size and nothing
    but zeros in it."""
    src = source_root()
    if _read(app / BOOT) != BOOT_TEXT or _read(app / UNINSTALL_BOOT) != UNINSTALL_TEXT:
        return False
    if _same(src, app):
        return True
    return _read(app / LAID_DOWN) == LAID_DOWN_TEXT and _all_there(app)


def _all_there(app: Path, leave_out: Iterable[str] = ()) -> bool:
    """Every file of this version is in ``app``, with the same contents."""
    src = source_root()
    pairs = [(file, app / "models" / file.name) for file in _model_lists(src)]
    pairs += [(file, app / file.name) for file in _beside(src) if file.name not in leave_out]
    for source, folder in ((src / "roodini_photocraft", app / "roodini_photocraft"), (_core_source(src), app / "roodini")):
        pairs += [(file, folder / file.relative_to(source)) for file in source.rglob("*")
                  if file.is_file() and file.suffix != ".pyc" and not {"__pycache__", "tests", "e2e"} & set(file.relative_to(source).parts)]
    try:
        return all(filecmp.cmp(file, there, shallow=False) for file, there in pairs)  # it reads each pair only once
    except OSError:
        return False


def _gather(staging: Path, leave_out: Iterable[str] = ()) -> Path:
    """Everything this version is made of, in the new folder ``staging``; of the files beside the packages not ``leave_out``.
    OSError on a full drive, for example, and then nothing of it is left."""
    src = source_root()
    shutil.rmtree(staging, ignore_errors=True)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "tests", "e2e")
    try:
        shutil.copytree(src / "roodini_photocraft", staging / "roodini_photocraft", ignore=ignore)
        shutil.copytree(_core_source(src), staging / "roodini", ignore=ignore)
        staging.joinpath("models").mkdir()
        for file in _model_lists(src):
            shutil.copy2(file, staging / "models" / file.name)
        for file in _beside(src):
            if file.name not in leave_out:
                shutil.copy2(file, staging / file.name)
    except OSError:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return staging


def copy_version(dest: Path) -> None:
    """This version in the folder ``dest`` of its own, beside the others that are kept (versions.py). Its starter lies above
    them, so nothing in it opens a window of its own. A folder of this version that is whole is used as it is."""
    if dest.is_dir() and _all_there(dest, leave_out=KEPT_WITHOUT):
        return
    staging = _gather(dest.with_name(f".staging-{dest.name}"), KEPT_WITHOUT)
    _all_to_disk(staging)
    if dest.exists():
        own_engine.remove_tree(dest)
    staging.rename(dest)


def copy_app(dest: Path) -> None:
    """Copy the companion, the Roodini core and the model lists to ``dest`` (replacing it). The task worker that runs from
    there goes home first.

    Refuses a folder the release scripts manage (it holds ``.versions``): replacing it would lose every kept version."""
    if (dest / ".versions").exists():
        raise RuntimeError(f"{dest} holds the versions the release scripts installed; update it with those instead.")
    if _same(source_root(), dest):
        return  # started from the installed copy itself: there is nothing to copy
    swap(_gather(dest.with_name(dest.name + ".new")), dest)


def swap(staging: Path, dest: Path) -> None:
    """The folder ``staging`` takes the place of ``dest``, in any case: file by file where Windows does not move the folder."""
    old = dest.with_name(dest.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    own_engine.send_worker_home(dest)
    try:
        if dest.exists():
            _rename_soon(dest, old)
        _rename_soon(staging, dest)
    except OSError:
        # Windows: a running program keeps the folder busy. Copy the new files over it instead.
        try:
            _copy_over(staging, dest)
        except OSError:
            if old.is_dir():  # the version that was installed is whole: it comes back
                shutil.rmtree(dest, ignore_errors=True)
                _rename(old, dest)
            raise
        shutil.rmtree(staging, ignore_errors=True)
    finally:
        own_engine.let_worker_in(dest)
    shutil.rmtree(old, ignore_errors=True)


def trade(fresh: Path, dest: Path, aside: Path, patience: float = 10.0) -> None:
    """The folder ``fresh`` takes the place of ``dest``, which goes to ``aside``: two renames, one right after the other, so whenever
    a computer goes off ``dest`` is one of the two and never something in between. Windows moves no folder that somebody works in or
    that a virus scanner looks at. When that does not end, OSError, and all is as it was: file by file there could be a mixture of
    two versions, and that starts no more."""
    end = time.monotonic() + (patience if sys.platform == "win32" else 0.0)
    own_engine.send_worker_home(dest)
    try:
        while True:
            try:
                if dest.exists():
                    dest.rename(aside)
                try:
                    fresh.rename(dest)
                    return
                except OSError:
                    if not dest.exists() and aside.exists():
                        aside.rename(dest)
                    raise
            except OSError:
                if time.monotonic() >= end:
                    if not dest.exists() and aside.exists():
                        shutil.copytree(aside, dest)
                    raise
            time.sleep(0.25)
    finally:
        own_engine.let_worker_in(dest)


def installed_app() -> Path:
    """Where this installer puts the program for this user."""
    home = windows_home() if sys.platform == "win32" else mac_home() if sys.platform == "darwin" else share_dir()
    return home / "app"


def put_in_place(aside: Path) -> Path:
    """This version in the place of the installed one, which loaded it itself (updates.py) and goes to ``aside``, whole: the program
    alone. What starts it, the icons and the menu entries, names this folder and the Python that runs this, and both stay. So it
    is left as it is, and an icon that the person took away does not come back. A version that needs something else there has to
    write it here. OSError when it cannot be done, and then nothing has changed."""
    app = installed_app()
    staging = _gather(app.with_name(app.name + ".new"))
    try:
        if sys.platform == "win32":
            (staging / BOOT).write_text(BOOT_TEXT, encoding="utf-8")
            write_uninstall_boot(staging)
            (staging / LAID_DOWN).write_text(LAID_DOWN_TEXT, encoding="utf-8")
        _all_to_disk(staging)
        trade(staging, app, aside)
    except OSError:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return app


def _all_to_disk(folder: Path) -> None:
    """The person may switch the computer off as soon as PhotoCraft is closed."""
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(_to_disk, [file for file in folder.rglob("*") if file.is_file()]))


def forget_updates(home: Path) -> None:
    """Somebody has installed a version by hand: the one that an update kept for going back is not the one before it."""
    shutil.rmtree(home / UPDATE, ignore_errors=True)


def _rename_soon(path: Path, to: Path) -> None:
    """A virus scanner may still look at one of the files for a moment, and Windows moves no folder then."""
    for left in (0.5, 1.0, 1.5, 2.0, 2.5, 2.5, 0.0):  # the AI engine of 0.54 or older works in there for two seconds more
        try:
            path.rename(to)
            return
        except PermissionError:
            if not left or sys.platform != "win32":
                raise
        time.sleep(left)


def _rename(path: Path, to: Path) -> bool:
    try:
        path.rename(to)
        return True
    except OSError:
        return False


def _copy_over(new: Path, dest: Path) -> None:
    """Every file of ``new`` over the one in ``dest``. The one that names the version comes last, so a copy that was cut
    off still says the old version and is made again."""
    names_it = new / "roodini_photocraft" / "__init__.py"
    last = names_it.with_name("__init__.py.new")
    if names_it.is_file():
        names_it.rename(last)
    shutil.copytree(new, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns(last.name))
    if last.is_file():
        shutil.copy2(last, dest / names_it.relative_to(new))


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


def own_python_lines(app: Path, python: str) -> str:
    """For a launcher that runs the Python install.sh brought (beside ``app``): it keeps to its own packages, and on
    Linux it is told where this system keeps its certificates. "" for any other Python."""
    if not _inside(python, app.parent / "runtime"):
        return ""
    lines = "unset PYTHONHOME\nexport PYTHONNOUSERSITE=1\n"
    if sys.platform != "darwin":
        lines += ("for certs in /etc/ssl/certs/ca-certificates.crt /etc/pki/tls/certs/ca-bundle.crt; do\n"
                  '  if [ -z "$SSL_CERT_FILE" ] && [ -r "$certs" ]; then export SSL_CERT_FILE="$certs"; fi\ndone\n')
    return lines


def run_lines(python: str, module: str, args: str) -> str:
    """The end of a launcher: ``module`` with this Python and these arguments, as the shell reads them.

    ``python -m`` alone looks for every module in the current folder first. KDE and Xfce start a program in the folder of the
    picture that is opened with it, and a json.py that lies there would run. (-P leaves that folder out, but only from Python
    3.11 on.) The last line is never reached: other versions' installers know their own files by it (``_our_command``)."""
    start = ("import sys; sys.path[:] = [p for p in sys.path if p]; import runpy; "
             f'runpy.run_module("{module}", run_name="__main__", alter_sys=True)')
    return f"exec {python} -c '{start}' {args}\nexec {python} -m {module} {args}\n"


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
        f"{own_python_lines(app, python)}"
        f'export PYTHONPATH="{app}${{PYTHONPATH:+:$PYTHONPATH}}"\n'
        + run_lines(f'"{python}"', "roodini_photocraft", '"$@"'),
        encoding="utf-8",
    )
    path.chmod(0o755)
    uninstall = bin_dir() / UNINSTALL_COMMAND
    uninstall.write_text(
        "#!/bin/sh\n"
        "# Removes Roodini for PhotoCraft (written by its installer)\n"
        f"{own_python_lines(app, python)}"
        f'export PYTHONPATH="{app}${{PYTHONPATH:+:$PYTHONPATH}}"\n'
        + run_lines(f'"{python}"', "roodini_photocraft.install", '--uninstall "$@"'),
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


def install_photocraft(release=None) -> Path:
    """Download and unpack the newest PhotoCraft for Linux into the share folder; its binary."""
    from . import photocraft_files

    release = release or photocraft_files.newest()
    target = share_dir() / release.file.removesuffix(".tar.gz")
    if (target / "bin" / "photocraft").is_file():
        return target / "bin" / "photocraft"
    share_dir().mkdir(parents=True, exist_ok=True)
    print(f"Downloading PhotoCraft {photocraft_files.words(release.version)} ...")
    archive = photocraft_files.fetch(release, share_dir(), _show_progress(release.file), waiting=_say_why())
    with tempfile.TemporaryDirectory(dir=share_dir()) as tmp:
        unpack = Path(tmp) / "unpack"
        with tarfile.open(archive) as tf:
            # Its SHA-256 is the one its makers list. Python 3.11.2, which Debian 12 has, knows no filters yet.
            tf.extractall(unpack, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        top = next(unpack.iterdir())
        top.rename(target)
    archive.unlink()
    return target / "bin" / "photocraft"


def _say_why() -> Callable[..., None]:
    """The download goes on by itself. In a terminal nobody would know that it waits, and what for: each reason is told once."""
    from . import photocraft_files

    reasons, told = photocraft_files.downloads.WAITS_FOR, ""

    def waiting(why: str = "", **_more) -> None:
        nonlocal told
        if why and why != told:
            print(f"\n  {reasons.get(why, 'It waits')}. It goes on by itself. Ctrl+C ends it; what is here is kept.", flush=True)
        told = why

    return waiting


def _show_progress(label: str):
    """A percentage in the terminal, for a download."""

    def say(done: int, total: int) -> None:
        if total and sys.stdout.isatty():
            print(f"\r  {label}: {done * 100 // total}%", end="\n" if done >= total else "", flush=True)

    return say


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


def _print_any_name() -> None:
    """Text that goes into a file or another program may be in an encoding without the letters of somebody's folder
    ("Łucja"). That must not end an installation half way."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def ask(question: str) -> bool:
    if not sys.stdin.isatty():
        return False
    return input(f"{question} [Y/n] ").strip().lower() in ("", "y", "yes")


def _sure(question: str) -> bool:
    """For something that cannot be undone: only a typed yes counts."""
    if sys.stdin is None or not sys.stdin.isatty():
        return False
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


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
LAID_DOWN = "installed.txt"  # the last file lay_down writes: the icons are made too
LAID_DOWN_TEXT = "Roodini for PhotoCraft is in its place, with its icons.\n"
# The embedded Python of ComfyUI's portable build ignores PYTHONPATH: the starter adds its own folder to the path. There is
# no terminal behind it, so when a module cannot be loaded, the setup's window says what Windows refuses or what is damaged.
BOOT_TEXT = '''import os, sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
try:
    from roodini_photocraft.__main__ import main
except (ImportError, SyntaxError, ValueError):  # a file is gone, cut off, or full of zeros after a power cut
    setup = os.path.join(here, "Roodini setup.pyw")
    if "--from-setup" in sys.argv or not os.path.isfile(setup):
        raise  # that window started this, and sees how it ended
    import runpy

    sys.argv = [setup, "--trouble"]
    runpy.run_path(setup, run_name="__main__")
    raise SystemExit(1)
raise SystemExit(main(sys.argv[1:]))
'''
UNINSTALL_TEXT = '''import os, re, sys
from pathlib import Path

app = Path(os.path.dirname(os.path.abspath(__file__)))
# This installer puts the packages beside this file; a versioned layout keeps one folder per version (versions.py).
kept = sorted((p for p in (app / ".versions").glob("*") if (p / "roodini_photocraft" / "install.py").is_file()),
              key=lambda p: tuple(int(n) for n in re.findall(r"\\d+", p.name)), reverse=True)
sys.path.insert(0, str(app if (app / "roodini_photocraft" / "install.py").is_file() or not kept else kept[0]))
try:
    from roodini_photocraft.install import uninstall_windows_dialog
except (ImportError, SyntaxError, ValueError):  # no terminal is behind it either
    import ctypes

    ctypes.windll.user32.MessageBoxW(None, "A part of Roodini is damaged. Please download Roodini again and open the new "
                                     "file. After that it can be removed.", "Could not remove Roodini", 0x10)
    raise SystemExit(1)
raise SystemExit(uninstall_windows_dialog())
'''


def windows_home() -> Path:
    return places.windows_home()


def legacy_windows_homes() -> list[Path]:
    """The folders OpenFill for PhotoCraft used, beside windows_home(); never changed here."""
    return places.legacy_windows_homes(windows_home())


def desktop_folder() -> Path:
    """The desktop this person sees. OneDrive and companies move it; the folder in ``%USERPROFILE%`` is then not shown
    anywhere. An environment that names another home folder (a test) keeps the desktop in there."""
    plain = plain_desktop()
    if _same(shell_links.known_folder(shell_links.PROFILE) or "", plain.parent):
        return shell_links.known_folder(shell_links.DESKTOP) or plain
    return plain


def plain_desktop() -> Path:
    """Where Roodini up to 0.52 and OpenFill put their icon, whether it is the desktop or not."""
    return Path(os.environ.get("USERPROFILE") or Path.home()) / "Desktop"


def windows_shortcut_paths() -> list[Path]:
    appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    return [
        appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{WINDOWS_NAME}.lnk",
        desktop_folder() / f"{WINDOWS_NAME}.lnk",
    ]


def former_shortcut() -> Path | None:
    """The icon an earlier version put into a folder that is not the desktop, None where it is the desktop."""
    link = plain_desktop() / f"{WINDOWS_NAME}.lnk"
    return None if any(_same(link, shown) for shown in windows_shortcut_paths()) else link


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
    """What the shortcut "Uninstall Roodini for PhotoCraft" opens."""
    import ctypes

    _print_any_name()

    def message(owner, text, title, flags):  # in front: one opened behind the folder's window, and nothing more seemed to happen
        return ctypes.windll.user32.MessageBoxW(owner, text, title, flags | 0x50000)

    try:
        return _ask_and_uninstall(message)
    except Exception as err:  # noqa: BLE001 - no terminal is behind it: whatever goes wrong is said here
        message(None, str(err) or repr(err), "Could not remove Roodini", 0x10)
        return 1


def _ask_and_uninstall(message: Callable[..., int]) -> int:
    if own_engine.photocraft_is_open():
        message(None, "PhotoCraft is open with Roodini. Please close it first, then open this again.", "Remove Roodini?",
                0x30)
        return 1
    photocraft_goes = _unpacked_photocraft() is not None
    stays = "PhotoCraft, your settings and your photos stay." if not photocraft_goes else (
        "The copy of PhotoCraft that Roodini unpacked goes with it.\n\nYour settings and your photos stay.")
    if message(None, f"Remove Roodini for PhotoCraft?\n\n{stays}", "Remove Roodini?", 0x24) != 6:  # yes/no, question
        return 0
    held = own_engine.stop_setup()
    if held is None:
        message(None, own_engine.AT_WORK, "Remove Roodini?", 0x30)
        return 1
    try:
        return _uninstall_all(message, photocraft_goes)
    finally:
        own_engine.let_setup_in(held)


def _uninstall_all(message: Callable[..., int], photocraft_goes: bool) -> int:
    """The person said yes: ask about the AI engine, remove everything, and say what is still there."""
    engine, app = own_engine.folder(), windows_home() / "app"
    # "No" is the button that Enter presses.
    goes = engine is not None and message(None, own_engine.question(engine, app), "Remove Roodini?", 0x124) == 6
    kept = own_engine.remove(engine, app) if goes else None  # first: while it is at work, everything stays
    uninstall_windows()
    said = [f"{'Your' if photocraft_goes else 'PhotoCraft, your'} settings and your photos are still there."]
    if kept:
        said.append(f"What may be yours in the AI engine's folder is now in {kept}.")
    elif kept is None and (stayed := engine or own_engine.usual_folder()):
        said.append(f"The AI engine and its parts are still in {stayed}.")
    message(None, "\n\n".join(said), "Roodini removed", 0x40)
    remove_own_python()
    return 0


def _ps_quote(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def make_shortcut(link: Path, target: str, arguments: str, workdir: Path, icon: str) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        return shell_links.write(link, target, arguments, workdir, icon, DESCRIPTION)
    except (AttributeError, OSError):
        pass  # the same by PowerShell; it cannot do it in a folder like "Łukasz"
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + _ps_quote(link) + "); "
        f"$s.TargetPath = {_ps_quote(target)}; $s.Arguments = {_ps_quote(arguments)}; "
        f"$s.WorkingDirectory = {_ps_quote(workdir)}; $s.IconLocation = {_ps_quote(icon)}; "
        f"$s.Description = {_ps_quote(DESCRIPTION)}; $s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, capture_output=True, creationflags=NO_WINDOW)


def read_shortcut(link: Path) -> dict | None:
    """A Windows shortcut's target, arguments, working folder, icon and description (its tooltip), or None when it
    cannot be read."""
    try:
        return shell_links.read(link)
    except (AttributeError, OSError):
        pass
    script = (
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + _ps_quote(link) + "); "
        "[pscustomobject]@{target=$s.TargetPath; arguments=$s.Arguments; workdir=$s.WorkingDirectory; "
        "icon=$s.IconLocation; description=$s.Description} | ConvertTo-Json -Compress"
    )
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, timeout=60,
            creationflags=NO_WINDOW,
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
            if (link.exists() or link.is_symlink()) and not _never_finished(link) and shortcut_kind(link, [home]) is None]


def _never_finished(link: Path) -> bool:
    """A shortcut without anything in it, or with nothing but zeros: the program was ended, or the computer went off, while
    it was written. It opens nothing, so it is nobody's, and a new one may take its place."""
    try:
        return not link.is_symlink() and link.is_file() and not link.read_bytes().strip(b"\0")
    except OSError:
        return False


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
    for folder in [p.parent for p in windows_shortcut_paths()] + [plain_desktop()] + common_shortcut_folders():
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


def _blocking(home: Path, shared_desktop: bool) -> list[str]:
    """The taken names that stop an installation (``taken_shortcuts``). ``shared_desktop``: not the one on the desktop.
    OneDrive shows one desktop on all computers of a person, so an icon there can belong to the Roodini on another one. And
    Windows' protection against ransomware, or a company, may let nobody write there: the Start menu has the icon too."""
    desktop = str(windows_shortcut_paths()[-1])
    return [link for link in taken_shortcuts(home) if not (shared_desktop and link == desktop)]


def _to_disk(file: Path) -> None:
    """Windows keeps what was written in memory for some seconds. The note that all is done must not outlive the rest of it
    when the power goes."""
    try:
        with file.open("r+b") as f:
            os.fsync(f.fileno())
    except OSError:
        pass


def windows_shortcuts(home: Path, python: str, *, shared_desktop: bool = False) -> dict:
    """Shortcuts for the copy in ``home``: "PhotoCraft with Roodini" in the Start menu and on the desktop, and
    "Uninstall Roodini for PhotoCraft", made with ``python`` (pythonw.exe beside it when there is one) and checked.
    Then the shortcuts OpenFill made for this copy or the one before the rename are retired (retire_legacy_shortcuts),
    their copies kept in ``home/backups/shortcuts-before-roodini-<time>``. For the plain installer and the release
    scripts (which write the receipt from what this returns).

    A shortcut of the same name that is not this copy's (another copy of Roodini, in another folder, or anyone's) is
    never replaced: ShortcutsTaken is raised before anything is made (``shared_desktop``: see ``_blocking``)."""
    taken = _blocking(home, shared_desktop)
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
    left, desktop = taken_shortcuts(home), windows_shortcut_paths()[-1]
    links = [link for link in windows_shortcut_paths() if str(link) not in left]
    for link in list(links):
        try:
            make_shortcut(link, *start)
        except (OSError, subprocess.SubprocessError) as err:
            if link != desktop or not shared_desktop:
                raise
            print(f"{link}: {err}")
            links.remove(link)
    make_shortcut(windows_uninstall_shortcut(), *remove)
    unseen = former_shortcut()
    if unseen is not None and shortcut_kind(unseen, [home]):
        try:
            unseen.unlink(missing_ok=True)
        except OSError as err:
            print(f"{unseen}: {err}")
    made = [*links, windows_uninstall_shortcut()]
    missing = [str(link) for link in made if not link.is_file()]
    if missing:
        raise OSError(f"Could not make the shortcuts {missing}")
    for link in made:
        _to_disk(link)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    keep = home / "backups" / f"{SHORTCUT_BACKUPS}{stamp}"
    retired = retire_legacy_shortcuts([home, *places.legacy_windows_homes(home)], {"start": start, "uninstall": remove},
                                      keep)
    return {"shortcuts": [str(link) for link in links], "uninstall": str(windows_uninstall_shortcut()),
            "shortcut_icon": icon, "python": target, "retired": retired}


def lay_down(python: str, *, shared_desktop: bool = False) -> dict:
    """Put this version of Roodini for PhotoCraft in its place: the program, what starts and removes it, and its
    shortcuts, all run by ``python``. Returns what ``windows_shortcuts`` says. OSError when it cannot be done;
    ShortcutsTaken comes before anything is copied."""
    taken = _blocking(windows_home(), shared_desktop)
    if taken:
        raise ShortcutsTaken(taken)
    app = windows_home() / "app"
    app.parent.mkdir(parents=True, exist_ok=True)
    with own_engine.no_update_meanwhile():
        (app / LAID_DOWN).unlink(missing_ok=True)
        copy_app(app)
        forget_updates(app.parent)
        (app / BOOT).write_text(BOOT_TEXT, encoding="utf-8")
        write_uninstall_boot(app)
        made = windows_shortcuts(windows_home(), python, shared_desktop=shared_desktop)
        (app / LAID_DOWN).write_text(LAID_DOWN_TEXT, encoding="utf-8")
    return made


def install_windows(python: str) -> int:
    sys.path.insert(0, str(source_root()))
    from roodini_photocraft.__main__ import find_photocraft

    found = find_photocraft(None)
    if not found:
        print("PhotoCraft is not installed. Get it from https://github.com/storytold/photocraft/releases")
        print("(the .msi), install it, then run this again.")
        return 1
    try:
        made = lay_down(python)
    except ShortcutsTaken as err:
        print(err)
        return 1
    app = windows_home() / "app"
    for link in made["shortcuts"]:
        print(f"shortcut: {link}")
    for old in made["retired"]:
        print(f"{old['link']}: {old['action']}")
    print(f"Roodini installed in {app}")
    print(f"Open '{WINDOWS_NAME}' from the Start menu or the desktop.")
    print(f"To remove it: open {UNINSTALL_NAME} in the Start menu.")
    return 0


# Beside app/ in Roodini's program folder: its own Python, the unzipped download, what was half loaded or half copied.
UPDATE = "update"  # what updates.py loads, and the version before this one
UPDATED = "updated.json"  # beside it: what updates have done to this installation
OWN_FOLDERS = ("runtime", "runtime.new", "runtime.old", "setup", "setup.new", "downloads", "app.new", "app.old", UPDATE)
OWN_FILES = ("starter.lock", "runtime-error.txt", UPDATED)
GONE = ".gone-"  # in the name of a folder that a hidden command removes (remove_after)


def uninstall_windows() -> int:
    """Remove this copy with everything it brought, but the AI engine, which is asked for first (own_engine.remove). The
    Python this runs with goes last (``remove_own_python``)."""
    home = windows_home()
    app = home / "app"
    if _inside(Path.cwd(), home):
        os.chdir(home.parent)  # its shortcut starts it in app/, and Windows removes no folder somebody works in
    # Only this copy's shortcuts: one of the same name may start a copy of Roodini in another folder.
    unseen = former_shortcut()
    links = [*windows_shortcut_paths(), windows_uninstall_shortcut(), *([unseen] if unseen else [])]
    mine = [link for link in links if shortcut_kind(link, [home]) or _never_finished(link)]
    own_engine.send_worker_home(app)
    own_engine.forget_unfinished_setup(app)
    if app.exists():
        try:
            with own_engine.no_update_meanwhile():
                own_engine.remove_tree(app)
        except OSError:
            if any(app.iterdir()):
                raise
            # The empty folder is held by the small program with which a virtual environment starts its Python: the shortcut
            # started that one in there too. It ends together with this.
            remove_after([app], home)
    own_engine.let_worker_in(app)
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
    _remove_own_files(home)
    print(f"Roodini for PhotoCraft is removed. Your settings stay in {places.windows_profile()};")
    print("models stay in your ComfyUI folder.")
    for old in legacy_windows_homes():
        if old.is_dir():
            print(f"The copy installed as OpenFill stays in {old}.")
    return 0


def _inside(path: str | Path, folder: str | Path) -> bool:
    try:
        return Path(os.path.realpath(path)).is_relative_to(os.path.realpath(folder))
    except (OSError, ValueError):
        return False


def _unpacked_photocraft() -> Path | None:
    """The PhotoCraft Roodini unpacked where no installer was allowed. Not one that is open, nor one that keeps the
    person's settings in there. Asked also of a damaged Roodini, so nothing of the core is loaded for it."""
    folder = windows_home() / places.PHOTOCRAFT
    if not folder.is_dir() or (folder / places.PHOTOCRAFT_DATA).is_dir() or own_engine.runs(folder / places.PHOTOCRAFT_EXE):
        return None
    return folder


def _remove_own_files(home: Path) -> None:
    ours = [*(home / name for name in OWN_FOLDERS), *home.glob(f"*{GONE}*")]
    photocraft = _unpacked_photocraft()
    if photocraft is not None:
        ours.append(photocraft)
    for folder in ours:
        if folder.is_dir() and not _inside(sys.base_prefix, folder):
            shutil.rmtree(folder, ignore_errors=True)
    for name in OWN_FILES:
        try:
            (home / name).unlink(missing_ok=True)
        except OSError:
            pass
    try:
        home.rmdir()  # when nothing is left in it
    except OSError:
        pass


def remove_own_python() -> None:
    """The last step of removing Roodini: its own Python, which runs this."""
    runtime = windows_home() / "runtime"
    if runtime.is_dir() and _inside(sys.base_prefix, runtime):
        remove_after([runtime], windows_home())


def remove_after(folders: Iterable[Path], empty: Path | None = None) -> None:
    """Remove ``folders`` once this program has ended, because it runs from them; then ``empty`` when nothing is left in
    it. A hidden command waits for that. The folders get another name at once, so a new start never meets half of one."""
    folders = list(folders)
    # What an earlier command had no time for goes with them: the computer was switched off then.
    gone = [left for place in dict.fromkeys(folder.parent for folder in folders) for left in place.glob(f"*{GONE}*")]
    for folder in folders:
        if folder.exists():
            name = folder.with_name(f"{folder.name}{GONE}{os.getpid()}")
            gone.append(name if _rename(folder, name) else folder)
    # The names go through variables: a folder may be called "100% & more".
    names = {f"ROODINI_GONE{number}": str(name) for number, name in enumerate(gone)}
    steps = [f'for /l %i in (1,1,60) do if exist "%{key}%" (rmdir /s /q "%{key}%" 2>nul & if exist "%{key}%" '
             "ping -n 2 127.0.0.1 >nul)" for key in names]
    if empty is not None:
        names["ROODINI_EMPTY"] = str(empty)
        steps.append('rmdir "%ROODINI_EMPTY%" 2>nul')
    if steps:
        system = os.environ.get("SYSTEMROOT") or r"C:\Windows"
        subprocess.Popen(f'"{system}\\System32\\cmd.exe" /d /v:off /c "{" & ".join(f"({step})" for step in steps)}"',
                         env={**os.environ, **names}, cwd=system, creationflags=NO_WINDOW, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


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
        from roodini_photocraft import photocraft_files

        print("Roodini works in PhotoCraft, a free photo editor. It is not on this Mac yet.")
        print(f"Get it from its own page, {photocraft_files.PAGE}, drag it into Applications, and run this again.")
        if sys.stdin is not None and sys.stdin.isatty():
            webbrowser.open(photocraft_files.PAGE)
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
    with own_engine.no_update_meanwhile():
        copy_app(app)
        forget_updates(app.parent)
    contents = bundle / "Contents"
    executable = contents / "MacOS" / "roodini-photocraft"
    # An owned native app here (under the name its Info.plist gives, or the names the installers use) stays as it is.
    native = any(native_mac_launcher(path) for path in (_mac_executable(bundle), executable,
                                                         contents / "MacOS" / "openfill-photocraft"))
    if not native:
        executable.parent.mkdir(parents=True, exist_ok=True)
        executable.write_text(
            "#!/bin/sh\n"
            f"{own_python_lines(app, python)}"
            f"export PYTHONPATH={shlex.quote(str(app))}\n"
            + run_lines(mac_python_command(python), "roodini_photocraft", '"$@"'),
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
        f"{own_python_lines(app, python)}"
        f"export PYTHONPATH={shlex.quote(str(app))}\n"
        + run_lines(mac_python_command(python), "roodini_photocraft.install", "--uninstall-dialog"),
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
    own_engine.send_worker_home(app)
    own_engine.forget_unfinished_setup(app)
    if app.exists():
        with own_engine.no_update_meanwhile():
            shutil.rmtree(app)
    own_engine.let_worker_in(app)
    for bundle in (mac_app(), mac_uninstall_app(), *legacy_mac_apps()):
        if not owns_mac_app(bundle):
            continue
        if bundle in legacy_mac_apps() and native_mac_launcher(_mac_executable(bundle)):
            # Kept by the install as the fallback (retire_legacy_mac_apps): its signature cannot be made again.
            print(f"{bundle} stays: it is a signed app.")
            continue
        shutil.rmtree(bundle)
    print("Roodini is removed. PhotoCraft, settings and ComfyUI models stay in place.")
    _remove_unix_python(mac_home())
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
        from roodini_photocraft import photocraft_files

        print("PhotoCraft is not installed.")
        try:
            release = photocraft_files.newest()
            size = f", {own_engine.gigabytes(release.size)}," if release.size else ""
            wanted = get_photocraft or ask(f"Download PhotoCraft {photocraft_files.words(release.version)}{size} and "
                                           "install it for you, no admin rights needed?")
            photocraft = str(install_photocraft(release)) if wanted else None
        except (OSError, photocraft_files.DownloadError) as err:
            print(f"PhotoCraft could not be downloaded: {err}")
            photocraft = None
        if photocraft is None:
            print("Install PhotoCraft (https://github.com/storytold/photocraft/releases), then run this again.")
            return 1
        plain_entry(Path(photocraft))  # PhotoCraft's own entry: put back if Roodini is removed
        print(f"PhotoCraft installed: {photocraft}")
    app = share_dir() / "app"
    with own_engine.no_update_meanwhile():
        copy_app(app)
        forget_updates(app.parent)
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


def _remove_unix_python(home: Path) -> None:
    """The Python install.sh brought, as the last step: this may run with it, and could load nothing more from it."""
    for name in ("runtime", "runtime.new", "downloads", UPDATE):
        shutil.rmtree(home / name, ignore_errors=True)
    (home / UPDATED).unlink(missing_ok=True)


def uninstall(with_photocraft: bool = False) -> int:
    app = share_dir() / "app"
    own_engine.send_worker_home(app)
    own_engine.forget_unfinished_setup(app)
    if app.exists():
        with own_engine.no_update_meanwhile():
            shutil.rmtree(app)
    own_engine.let_worker_in(app)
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
    for old in legacy_share_dirs():
        if (old / "app").is_dir():
            print(f"The copy installed as OpenFill stays in {old / 'app'}.")
    refresh_menus(folder)
    print(f"Roodini for PhotoCraft is removed. Your settings stay in ~/.config/{places.XDG};")
    print("models stay in your ComfyUI folder.")
    _remove_unix_python(share_dir())
    try:
        share_dir().rmdir()
    except OSError:
        pass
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
    _print_any_name()
    if args.uninstall_dialog:
        return uninstall_dialog()
    if own_engine.photocraft_is_open():  # it loads some of its parts only when they are needed, and must find its own
        print("PhotoCraft is open with Roodini. Please close it first, then run this again.")
        return 1
    if args.uninstall:
        if sys.platform == "darwin":
            return uninstall_mac()
        if sys.platform == "win32":
            held = own_engine.stop_setup()
            if held is None:
                print(own_engine.AT_WORK)
                return 1
            try:
                engine, app = own_engine.folder(), windows_home() / "app"
                if engine is not None and _sure(own_engine.question(engine, app)):
                    kept = own_engine.remove(engine, app)
                    print(f"The AI engine and its parts are still in {engine}: a part of Roodini is damaged." if kept is None else
                          "The AI engine is deleted." + (f" What may be yours is now in {kept}." if kept else ""))
                code = uninstall_windows()
                remove_own_python()
                return code
            finally:
                own_engine.let_setup_in(held)
        return uninstall(args.with_photocraft)
    return install(args.get_photocraft, args.separate_icon, sys.executable)


if __name__ == "__main__":
    raise SystemExit(main())
