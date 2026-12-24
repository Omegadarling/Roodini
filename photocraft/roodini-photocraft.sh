#!/bin/sh
# Roodini for PhotoCraft (Linux and macOS): starts PhotoCraft with its control channel and
# shows the Roodini bar next to it. Needs Python 3.10+ with Pillow 10.3+. The system Python is
# tried first when it has Tk (its Tk draws proper fonts), then ComfyUI's own Python.
# SPDX-License-Identifier: Apache-2.0
DIR=$(cd "$(dirname "$0")" && pwd)
if [ -d "$DIR/roodini_photocraft" ]; then
  export PYTHONPATH="$DIR${PYTHONPATH:+:$PYTHONPATH}"
fi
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
    exec "$WANT" -c "$RUN" roodini_photocraft "$@"
  fi
  echo "$WANTVAR must point to Python 3.10 or newer with Pillow 10.3 or newer." >&2
  exit 1
fi
# A Mac's own /usr/bin/python3 is too old, and without Apple's developer tools it only opens a window that offers them. It
# is never started there; python.org's and Homebrew's need not be on the PATH. The last two are what install.sh brings along.
APPLE=
[ "$(uname)" != Darwin ] || APPLE=/usr/bin/python3
for need in 'import tkinter; ' ''; do
  for py in /usr/bin/python3 python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
    /opt/homebrew/bin/python3 /usr/local/bin/python3 \
    "$HOME/Library/Application Support/Roodini for PhotoCraft/runtime/bin/python3" \
    "${XDG_DATA_HOME:-$HOME/.local/share}/roodini-photocraft/runtime/bin/python3" \
    "$HOME/ComfyUI/venv/bin/python3" "$HOME/ComfyUI/.venv/bin/python3" \
    "$HOME/AI/ComfyUI/venv/bin/python3" "$HOME/AI/ComfyUI/.venv/bin/python3" \
    "$HOME/Documents/ComfyUI/venv/bin/python3" "$HOME/Documents/ComfyUI/.venv/bin/python3" python; do
    command -v "$py" >/dev/null 2>&1 && [ "$(command -v "$py")" != "$APPLE" ] || continue
    if "$py" -c "$SAFE; $need$CHECK" 2>/dev/null; then
      exec "$py" -c "$RUN" roodini_photocraft "$@"
    fi
  done
done
echo "Roodini needs Python 3.10 or newer with Pillow 10.3 or newer. ComfyUI's Python can be used." >&2
echo 'Set ROODINI_PYTHON to its full path and run this script again. Tk is optional.' >&2
exit 1
