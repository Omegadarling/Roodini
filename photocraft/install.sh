#!/bin/sh
# Install Roodini for PhotoCraft for this user (Linux or macOS): run  sh install.sh
# Options: --get-photocraft (download PhotoCraft without asking), --separate-icon, --uninstall
# SPDX-License-Identifier: Apache-2.0
DIR=$(cd "$(dirname "$0")" && pwd)
export PYTHONPATH="$DIR${PYTHONPATH:+:$PYTHONPATH}"
# Python looks for modules in the current folder first, also with -c and -m. What happens to lie there must not run.
SAFE='import sys; sys.path[:] = [p for p in sys.path if p]'
RUN="$SAFE; import runpy; runpy.run_module(sys.argv.pop(1), run_name='__main__', alter_sys=True)"  # python -m, without that folder
# Pillow 10.3 is the first with ImageMath.lambda_eval, which Remove needs. Ubuntu 24.04 and Debian 12 have older ones.
CHECK='from PIL import ImageMath; sys.exit(sys.version_info < (3, 10) or not hasattr(ImageMath, "lambda_eval"))'
# An explicit interpreter wins, including a ComfyUI environment without Tk: ROODINI_PYTHON, else the
# OPENFILL_PYTHON an older setup may still set.
WANT=${ROODINI_PYTHON:-$OPENFILL_PYTHON}
WANTVAR=ROODINI_PYTHON
[ -n "$ROODINI_PYTHON" ] || WANTVAR=OPENFILL_PYTHON
if [ -n "$WANT" ]; then
  if "$WANT" -c "$SAFE; $CHECK" 2>/dev/null; then
    exec "$WANT" -c "$RUN" roodini_photocraft.install "$@"
  fi
  echo "$WANTVAR must point to Python 3.10 or newer with Pillow 10.3 or newer." >&2
  exit 1
fi

# A Mac's own /usr/bin/python3 is too old, and without Apple's developer tools it only opens a window that offers to
# install those. It is never started there, not even as the python3 on the PATH.
APPLE=
[ "$(uname)" != Darwin ] || APPLE=/usr/bin/python3
there() {
  command -v "$1" >/dev/null 2>&1 && [ "$(command -v "$1")" != "$APPLE" ]
}
# Hands one Python after the other to the function "$1", until it takes one: the usual python3 first (the system's Tk
# draws proper fonts), then the numbered ones of any version, newest first (python.org's on a Mac), then ComfyUI's own.
each_python() {
  for py in /usr/bin/python3 python3; do
    there "$py" && "$1" "$py" && return 0
  done
  n=40
  while [ "$n" -ge 10 ]; do
    for py in "python3.$n" "/Library/Frameworks/Python.framework/Versions/3.$n/bin/python3" \
      "/opt/homebrew/bin/python3.$n" "/usr/local/bin/python3.$n"; do
      there "$py" && "$1" "$py" && return 0
    done
    n=$((n - 1))
  done
  for py in \
    "$HOME/ComfyUI/venv/bin/python3" "$HOME/ComfyUI/.venv/bin/python3" \
    "$HOME/AI/ComfyUI/venv/bin/python3" "$HOME/AI/ComfyUI/.venv/bin/python3" \
    "$HOME/Documents/ComfyUI/venv/bin/python3" "$HOME/Documents/ComfyUI/.venv/bin/python3" python; do
    there "$py" && "$1" "$py" && return 0
  done
  return 1
}

# An import that fails ends quietly: Python 3.15 would look through the whole current folder for a similar name.
QUIET="$SAFE; sys.excepthook = lambda *error: None"
ready() {  # with Tk and Pillow
  "$1" -c "$QUIET; import tkinter, PIL.Image; $CHECK" 2>/dev/null
}
without_tk() {
  "$1" -c "$QUIET; $CHECK" 2>/dev/null
}

# Roodini's own Python, with Tk and Pillow, in a folder beside the program: for a computer where only an administrator could
# add them. The files and their SHA-256 are those of pins.json; no other program sees them.
if [ "$(uname)" = Darwin ]; then
  HOME_OF_ROODINI=~/"Library/Application Support/Roodini for PhotoCraft"
else
  HOME_OF_ROODINI="${XDG_DATA_HOME:-$HOME/.local/share}/roodini-photocraft"
fi
RUNTIME="$HOME_OF_ROODINI/runtime"
pin() {  # url, size or sha256 ("$2") of the python or pillow ("$1") for this computer
  sed -n "/\"$KIND\": {/,/^ *}/s/^ *\"$1\": {.*\"$2\": \"\{0,1\}\([^\",}]*\).*/\1/p" "$DIR/pins.json"
}
sum() {
  { sha256sum <"$1" || shasum -a 256 <"$1"; } 2>/dev/null | cut -d' ' -f1
}
load() {  # the file "$2" from the address "$1"; its SHA-256 must be "$3"
  [ -f "$2" ] && [ "$(sum "$2")" = "$3" ] && return 0
  echo "  ${2##*/}"
  if ! { [ -f "$2.part" ] && [ "$(sum "$2.part")" = "$3" ]; }; then
    if command -v curl >/dev/null 2>&1; then
      curl -fL --proto "=https" --retry 3 --connect-timeout 20 -C - --progress-bar -o "$2.part" "$1"
    else
      wget -c -O "$2.part" "$1"
    fi || return 1
  fi
  if [ "$(sum "$2.part")" = "$3" ]; then
    mv "$2.part" "$2"
  else
    rm -f "$2.part"
    echo "It is not the file its publisher lists, so it was deleted." >&2
    return 1
  fi
}
own_works() {
  [ -x "$1/bin/python3" ] && "$1/bin/python3" -I -c 'import ssl, tkinter, PIL._imaging; tkinter.Tcl()' 2>/dev/null
}
own_is_there() {  # made of the files that pins.json names now
  [ "$(cat "$RUNTIME/roodini-runtime.txt" 2>/dev/null)" = "$python_sha $pillow_sha" ] && own_works "$RUNTIME"
}
own_pins() {  # which files are for this computer
  case "$(uname)-$(uname -m)" in
    Darwin-arm64) KIND=macos-arm64 ;;
    Darwin-x86_64)
      KIND=macos-x86_64
      [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" != 1 ] || KIND=macos-arm64 ;;  # a terminal under Rosetta
    Linux-x86_64) KIND=linux-x86_64 ;;
    Linux-aarch64 | Linux-arm64) KIND=linux-aarch64 ;;
    *) return 1 ;;
  esac
  [ -f "$DIR/pins.json" ] || return 1
  python_sha=$(pin python sha256) pillow_sha=$(pin pillow sha256)
  [ -n "$python_sha" ] && [ -n "$pillow_sha" ]
}
own_python() {
  own_pins || return 1
  case " $* " in *" --uninstall "*) return 1 ;; esac  # nothing is loaded only to remove Roodini
  command -v curl >/dev/null 2>&1 || command -v wget >/dev/null 2>&1 || return 1
  echo "This computer has no Python with Tk and Pillow 10.3 or newer. Roodini can bring a small one of its own along: 40 MB from"
  echo "github.com and pypi.org, into $RUNTIME. Nothing else on this computer changes."
  if [ -t 0 ]; then
    printf 'Get it? [Y/n] '
    read -r answer
    case "$answer" in [nN]*) return 1 ;; esac
  fi
  files="$HOME_OF_ROODINI/downloads" new="$HOME_OF_ROODINI/runtime.new"
  wheel=$(pin pillow url)
  wheel="$files/${wheel##*/}"
  mkdir -p "$files" || return 1
  load "$(pin python url)" "$files/python.tar.gz" "$python_sha" && load "$(pin pillow url)" "$wheel" "$pillow_sha" || return 1
  rm -rf "$new"
  if mkdir -p "$new" && tar -xzf "$files/python.tar.gz" -C "$new" &&
    packages=$("$new/python/bin/python3" -I -c 'import sysconfig; print(sysconfig.get_path("purelib"))') &&
    "$new/python/bin/python3" -I -m zipfile -e "$wheel" "$packages" && own_works "$new/python"; then
    rm -rf "$RUNTIME"
    mv "$new/python" "$RUNTIME" && echo "$python_sha $pillow_sha" >"$RUNTIME/roodini-runtime.txt"
  fi
  rm -rf "$new" "$files/python.tar.gz" "$wheel"
  rmdir "$files" 2>/dev/null
  own_is_there && return 0
  echo "Roodini's own Python does not run on this computer." >&2
  return 1
}

with_own_python() {
  unset PYTHONHOME
  export PYTHONNOUSERSITE=1
  exec "$RUNTIME/bin/python3" -c "$RUN" roodini_photocraft.install "$@"
}

# Adds Pillow for this user to a Python with Tk, once to each. Not where the system looks after its packages (PEP 668),
# nor in a virtual environment, where pip adds nothing for a user.
ADD='import os, pip, sysconfig, tkinter
managed = os.path.join(sysconfig.get_path("stdlib"), "EXTERNALLY-MANAGED")
if sys.version_info < (3, 10) or sys.prefix != sys.base_prefix or os.path.exists(managed):
    sys.exit(1)
print(os.path.realpath(sys.executable))'
FAILED=
add_pillow() {
  real=$("$1" -c "$QUIET; $ADD" 2>/dev/null) || return 1
  case "$FAILED" in *":$real:"*) return 1 ;; esac
  echo "Adding Pillow, which opens pictures, to $real ..."
  "$1" -c "$RUN" pip install --user --quiet --disable-pip-version-check --only-binary :all: "pillow>=10.3"
  ready "$1" && return 0
  FAILED="$FAILED:$real:"
  return 1
}

if each_python ready; then
  exec "$py" -c "$RUN" roodini_photocraft.install "$@"
fi
if own_pins && own_is_there; then
  with_own_python "$@"
fi
if each_python add_pillow; then
  exec "$py" -c "$RUN" roodini_photocraft.install "$@"
fi
if own_python "$@"; then
  with_own_python "$@"
fi
if [ -n "$FAILED" ]; then
  echo "Pillow could not be added to Python. Check the internet connection, then run this again." >&2
elif [ "$(uname)" = Darwin ]; then
  echo "Roodini needs Python 3.10 or newer, which is free." >&2
  echo "Install it from https://www.python.org/downloads/macos/ and run this again." >&2
else
  echo "Roodini needs Python 3.10 or newer with Tk, and Pillow 10.3 or newer. Install them, then run this again." >&2
  echo "Debian 13, Ubuntu 25.04 and newer ones: sudo apt install python3-tk python3-pil" >&2
  echo "Fedora: sudo dnf install python3-tkinter python3-pillow" >&2
fi
if each_python without_tk; then
  echo "Until then Roodini opens in your browser, because this Python has no Tk: $py" >&2
  exec "$py" -c "$RUN" roodini_photocraft.install "$@"
fi
exit 1
