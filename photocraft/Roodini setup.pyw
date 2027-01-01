# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Opens the setup's window (roodini_photocraft/first_window.py), from the download and from the installed copy.

There is no black window behind it, so whatever goes wrong before the window is up is said by a message of Windows."""

import glob
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))


def one_moment(words):
    """A small window at once, over the folder. The rest takes seconds to load, more of them where a virus scanner reads every new file,
    and the starter's black window has gone by then. first_window takes it away."""
    if "--still" in words:  # nobody waits for that one
        return
    try:
        from roodini_photocraft import in_front, starting

        in_front.taskbar_button()
        starting.show(*starting.MOMENT, above=True)
    except Exception:  # whatever is wrong, the start itself says it
        traceback.print_exc()


def say(text):
    small = sys.modules.get("roodini_photocraft.starting")
    if small is not None:
        small.close()
    try:
        print(text)
    except (OSError, ValueError):  # a terminal that has not the letters of somebody's folder
        pass
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, "Roodini", 0x30 | 0x10000)


def make_python_anew():
    """The damage may be in Roodini's own Python: without its mark the starter makes it anew, the next time it is opened."""
    for mark in glob.glob(os.path.join(glob.escape(sys.base_prefix), "roodini-runtime-*.txt")):
        try:
            os.remove(mark)
        except OSError:
            pass


def main():
    if sys.platform != "win32":
        say("This opens the setup for Windows. On a Mac or on Linux, open a terminal in this folder and run: sh install.sh")
        return 1
    if sys.version_info < (3, 10):  # noqa: UP036 - this computer's own Python may be older, and a double-click starts it
        say("Please open Install Roodini for PhotoCraft. It brings the Python that Roodini needs.")
        return 1
    # The core lies beside the package in the download and in the installed copy, in gimp-roodini/ in the repository.
    for folder in (os.path.join(os.path.dirname(HERE), "gimp-roodini"), HERE):
        if os.path.isdir(folder):
            sys.path.insert(0, folder)
    one_moment(sys.argv[1:])
    try:
        from roodini_photocraft.first_window import start
    except ValueError as err:  # a file full of zeros, after a power cut; newer Pythons call that a SyntaxError
        raise ImportError(str(err)) from err
    return start(sys.argv[1:])


if __name__ == "__main__":
    try:
        code = main()
    except (ImportError, SyntaxError):  # a file is gone or cut off
        traceback.print_exc()
        make_python_anew()
        say("A part of Roodini is damaged. Please download Roodini again and open the new file.\n\n" + traceback.format_exc(-1))
        code = 1
    except Exception as err:
        traceback.print_exc()
        say(f"Roodini's window did not open. Please open it again. If it stays like this, restart the computer.\n\n{err!r}")
        code = 1
    raise SystemExit(code)
