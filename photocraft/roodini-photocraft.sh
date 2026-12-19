#!/bin/sh
# Roodini for PhotoCraft (Linux and macOS): starts PhotoCraft with its control channel and
# shows the Roodini bar next to it. Needs Python 3.10+ with Pillow. The system Python is
# tried first when it has Tk (its Tk draws proper fonts), then ComfyUI's own Python.
# SPDX-License-Identifier: Apache-2.0
DIR=$(cd "$(dirname "$0")" && pwd)
if [ -d "$DIR/roodini_photocraft" ]; then
  export PYTHONPATH="$DIR${PYTHONPATH:+:$PYTHONPATH}"
fi
# An explicit interpreter wins, including a ComfyUI environment without Tk: ROODINI_PYTHON, else the
# OPENFILL_PYTHON an older setup may still set.
CHECK='import sys, PIL; sys.exit(sys.version_info < (3, 10))'
WANT=${ROODINI_PYTHON:-$OPENFILL_PYTHON}
WANTVAR=ROODINI_PYTHON
[ -n "$ROODINI_PYTHON" ] || WANTVAR=OPENFILL_PYTHON
if [ -n "$WANT" ]; then
  if "$WANT" -c "$CHECK" 2>/dev/null; then
    exec "$WANT" -m roodini_photocraft "$@"
  fi
  echo "$WANTVAR must point to Python 3.10 or newer with Pillow." >&2
  exit 1
fi
for need in 'import tkinter; ' ''; do
  for py in /usr/bin/python3 python3 \
    "$HOME/ComfyUI/venv/bin/python3" "$HOME/ComfyUI/.venv/bin/python3" \
    "$HOME/AI/ComfyUI/venv/bin/python3" "$HOME/AI/ComfyUI/.venv/bin/python3" \
    "$HOME/Documents/ComfyUI/venv/bin/python3" "$HOME/Documents/ComfyUI/.venv/bin/python3" python; do
    command -v "$py" >/dev/null 2>&1 || [ -x "$py" ] || continue
    if "$py" -c "$need$CHECK" 2>/dev/null; then
      exec "$py" -m roodini_photocraft "$@"
    fi
  done
done
echo "Roodini needs Python 3.10 or newer with Pillow. ComfyUI's Python can be used." >&2
echo 'Set ROODINI_PYTHON to its full path and run this script again. Tk is optional.' >&2
exit 1
