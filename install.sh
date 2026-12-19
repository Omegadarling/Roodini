#!/bin/sh
# OpenFill - generative fill for GIMP 3
# Copyright (C) 2026 Beckett Harriman
# SPDX-License-Identifier: Apache-2.0
#
# Installs Roodini (built on OpenFill) into the per-user GIMP 3 profile (Linux, Flatpak, macOS)
# and writes a default config if none exists.
#
#   sh install.sh [--link] [--gimp-version 3.2] [--profile-dir DIR] [--comfy-dir ~/ComfyUI] [--keep-openfill]
#   sh install.sh --uninstall [--remove-config] [--profile-dir DIR]
#
# Profile folders searched (newest 3.x wins):
#   $GIMP3_DIRECTORY                                   (if set: the profile folder itself)
#   Linux:   ${XDG_CONFIG_HOME:-~/.config}/GIMP/3.x
#   Flatpak: ~/.var/app/org.gimp.GIMP/config/GIMP/3.x
#   macOS:   ~/Library/Application Support/GIMP/3.x
#
# --link        symlink the repository folder instead of copying (development). Not
#               recommended for Flatpak: the sandbox may not see the repository.
# --uninstall   remove the plug-in (folder or symlink). The settings folder
#               <profile>/roodini (config.json with the Hugging Face token, logs)
#               is kept unless --remove-config is given. OpenFill's old folder
#               <profile>/openfill and <profile>/roodini-backups are never removed.
#
# Over OpenFill (before the rename to Roodini): its settings folder <profile>/openfill is never
# changed; Roodini copies it to <profile>/roodini the first time it starts, so no default config is
# written in front of it. An OpenFill plug-in folder (plug-ins/gimp-openfill, checked to be one) is
# moved out of GIMP's plug-ins folder to <profile>/roodini-backups once Roodini is in place; a
# symlink, or a folder that is not clearly OpenFill, is left as it is. --keep-openfill leaves it
# installed beside Roodini.
set -eu

REPO=$(cd "$(dirname "$0")" && pwd)
SOURCE="$REPO/gimp-roodini"
NAME="gimp-roodini"
LEGACY_NAMES="gimp-openfill"  # the plug-in folder before the rename
KEEP_OPENFILL=0
LINK=0
UNINSTALL=0
REMOVE_CONFIG=0
GIMP_VERSION=""
PROFILE=""
COMFY_DIR=""

usage() {
  sed -n '8,9p' "$0" | sed 's/^# \{0,1\}//'
}

die() {
  echo "error: $*" >&2
  exit 1
}

while [ $# -gt 0 ]; do
  case "$1" in
    --link) LINK=1 ;;
    --keep-openfill) KEEP_OPENFILL=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --remove-config) REMOVE_CONFIG=1 ;;
    --gimp-version) [ $# -ge 2 ] || die "--gimp-version needs a value"; shift; GIMP_VERSION=$1 ;;
    --profile-dir) [ $# -ge 2 ] || die "--profile-dir needs a value"; shift; PROFILE=$1 ;;
    --comfy-dir) [ $# -ge 2 ] || die "--comfy-dir needs a value"; shift; COMFY_DIR=$1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

# Newest 3.x folder name under $1 (empty when none).
newest_3x() {
  for dir in "$1"/3.*; do
    [ -d "$dir" ] || continue
    name=${dir##*/}
    case "$name" in 3.*[!0-9]*|3.) continue ;; esac
    echo "$name"
  done | sort -t. -k2,2n | tail -n 1
}

FLATPAK=0
if [ -z "$PROFILE" ] && [ -n "${GIMP3_DIRECTORY:-}" ]; then
  PROFILE=$GIMP3_DIRECTORY
fi
if [ -z "$PROFILE" ]; then
  if [ "$(uname -s)" = "Darwin" ]; then
    CANDIDATES="$HOME/Library/Application Support/GIMP"
  else
    CANDIDATES="${XDG_CONFIG_HOME:-$HOME/.config}/GIMP
$HOME/.var/app/org.gimp.GIMP/config/GIMP"
  fi
  BASE=""
  # Newline-separated list; paths may contain spaces, so split on newlines only.
  OLD_IFS=$IFS
  IFS='
'
  for candidate in $CANDIDATES; do
    if [ -n "$GIMP_VERSION" ] && [ -d "$candidate/$GIMP_VERSION" ]; then BASE=$candidate; break; fi
    if [ -z "$GIMP_VERSION" ] && [ -n "$(newest_3x "$candidate")" ]; then BASE=$candidate; break; fi
  done
  IFS=$OLD_IFS
  if [ -z "$BASE" ]; then
    if [ "$UNINSTALL" = 1 ]; then
      echo "No GIMP 3.x profile found; nothing to uninstall."
      exit 0
    fi
    if command -v gimp >/dev/null 2>&1 || command -v gimp-3.0 >/dev/null 2>&1 \
        || { command -v flatpak >/dev/null 2>&1 && flatpak info org.gimp.GIMP >/dev/null 2>&1; } \
        || [ -d "/Applications/GIMP.app" ]; then
      die "GIMP is installed but has no 3.x profile yet. Start GIMP 3 once, close it, then re-run."
    fi
    die "GIMP 3 does not seem to be installed (no 3.x profile found). Install it from https://www.gimp.org/downloads/, start it once, then re-run."
  fi
  [ -n "$GIMP_VERSION" ] || GIMP_VERSION=$(newest_3x "$BASE")
  PROFILE="$BASE/$GIMP_VERSION"
  case "$BASE" in */.var/app/org.gimp.GIMP/*) FLATPAK=1 ;; esac
fi

TARGET="$PROFILE/plug-ins/$NAME"
CONFIG_DIR="$PROFILE/roodini"
CONFIG="$CONFIG_DIR/config.json"
# OpenFill's settings folder, before the rename: only read here. Roodini copies it on its first start.
LEGACY_CONFIG_DIR="$PROFILE/openfill"
echo "GIMP profile: $PROFILE"

check_roodini_plugin() {
  [ -f "$1/$NAME.py" ] && [ -f "$1/roodini/__init__.py" ] &&
    grep -q 'python-fu-roodini-generative-fill' "$1/$NAME.py" && grep -q '<Image>/Filters/Roodini' "$1/$NAME.py" ||
    die "Cannot verify a Roodini plug-in at $1. Leave it in place or move it aside before installing."
}

remove_target() {
  [ -e "$TARGET" ] || [ -L "$TARGET" ] || return 1
  check_roodini_plugin "$TARGET"
  if [ -L "$TARGET" ]; then
    rm -f "$TARGET" || die "Could not remove the link at $TARGET"
    echo "Removed plug-in symlink $TARGET"
  elif [ -e "$TARGET" ]; then
    rm -rf "$TARGET" || die "Could not remove the plug-in at $TARGET"
    echo "Removed plug-in folder $TARGET"
  else
    return 1
  fi
}

if [ "$UNINSTALL" = 1 ]; then
  remove_target || echo "No plug-in installed at $TARGET"
  if [ "$REMOVE_CONFIG" = 1 ]; then
    if [ -d "$CONFIG_DIR" ]; then
      rm -rf "$CONFIG_DIR"
      echo "Removed settings folder $CONFIG_DIR (config.json, logs, task queue)"
    fi
  elif [ -d "$CONFIG_DIR" ]; then
    echo "Kept settings folder $CONFIG_DIR (holds config.json and the Hugging Face token; use --remove-config to delete it)"
  fi
  if [ -d "$LEGACY_CONFIG_DIR" ]; then
    echo "OpenFill's settings folder $LEGACY_CONFIG_DIR stays as it is."
  fi
  echo "Done. Restart GIMP; the Filters > Roodini entries are gone. Models in the ComfyUI folder are not touched."
  exit 0
fi

# An OpenFill plug-in folder as its installer left it: a real folder (not a symlink), its entry script
# registering OpenFill's procedures, and its openfill core package. Anything else is not ours to move.
is_openfill_plugin() {
  [ -d "$1" ] && [ ! -L "$1" ] || return 1
  [ -f "$1/$2.py" ] && [ -f "$1/openfill/__init__.py" ] || return 1
  grep -q 'python-fu-openfill-generative-fill' "$1/$2.py" && grep -q '<Image>/Filters/OpenFill' "$1/$2.py"
}

# After Roodini is in place: OpenFill's plug-in leaves GIMP's plug-ins folder (moved, not deleted), so the
# Filters menu shows Roodini once and only one supervisor starts ComfyUI. Never a symlink or an unclear folder.
move_openfill_plugins() {
  for old in $LEGACY_NAMES; do
    old_target="$PROFILE/plug-ins/$old"
    [ -e "$old_target" ] || [ -L "$old_target" ] || continue
    if [ "$KEEP_OPENFILL" = 1 ]; then
      echo "Kept the OpenFill plug-in at $old_target (--keep-openfill): Filters > OpenFill stays beside Filters > Roodini."
    elif [ -L "$old_target" ]; then
      echo "warning: $old_target is a symlink, left as it is: GIMP shows Filters > OpenFill as well." >&2
      echo "         To use only Roodini, delete that symlink (the folder it points to is not touched)." >&2
    elif ! is_openfill_plugin "$old_target" "$old"; then
      echo "warning: $old_target does not look like an OpenFill plug-in, so it was left as it is." >&2
      echo "         If it adds a second Filters menu, move that folder out of $PROFILE/plug-ins." >&2
    else
      backups="$PROFILE/roodini-backups"
      dest="$backups/$old-$(date +%Y%m%d-%H%M%S)"
      n=1
      while [ -e "$dest" ]; do dest="$backups/$old-$(date +%Y%m%d-%H%M%S)-$n"; n=$((n + 1)); done
      mkdir -p "$backups"
      mv "$old_target" "$dest"
      echo "Moved the OpenFill plug-in out of GIMP's plug-ins folder to $dest (Roodini replaces it;"
      echo "  move that folder back into $PROFILE/plug-ins to have Filters > OpenFill again)."
    fi
  done
}

[ -f "$SOURCE/$NAME.py" ] || die "plug-in source not found at $SOURCE"

# GIMP runs Python plug-ins with python3 from PATH on Linux (Flatpak and macOS bundle their own).
if [ "$FLATPAK" = 0 ] && [ "$(uname -s)" != "Darwin" ]; then
  if command -v python3 >/dev/null 2>&1; then
    if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
      echo "warning: the python3 on PATH does not run or is older than 3.10; Roodini needs Python 3.10 or newer" >&2
    fi
  else
    echo "warning: python3 not found on PATH; GIMP needs it to run Python plug-ins" >&2
  fi
fi

mkdir -p "$PROFILE/plug-ins"
if remove_target >/dev/null; then
  echo "Replaced the existing plug-in at $TARGET"
fi
if [ "$LINK" = 1 ]; then
  if [ "$FLATPAK" = 1 ]; then
    echo "warning: the Flatpak sandbox may not be able to follow a symlink into $REPO; use a copy if the menu entries do not appear" >&2
  fi
  ln -s "$SOURCE" "$TARGET"
  echo "Linked $TARGET -> $SOURCE"
else
  cp -R "$SOURCE" "$TARGET"
  find "$TARGET" -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
  mkdir -p "$TARGET/models"
  cp "$REPO/models/catalog.json" "$TARGET/models/catalog.json"
  cp "$REPO/models/comfy_setup.json" "$TARGET/models/comfy_setup.json"
  chmod +x "$TARGET/$NAME.py"
  echo "Copied plug-in (with its model catalog and ComfyUI setup list) to $TARGET"
fi
[ -f "$TARGET/$NAME.py" ] && [ -f "$TARGET/roodini/__init__.py" ] \
  || die "the plug-in at $TARGET is incomplete; the OpenFill plug-in (if any) was left in place"
move_openfill_plugins

# A ComfyUI the plug-in can start: a checkout with main.py and a venv (mirrors config.comfy_layout).
comfy_usable() {
  [ -f "$1/main.py" ] || return 1
  for venv in venv .venv env; do
    for py in bin/python3 bin/python; do
      [ -x "$1/$venv/$py" ] && return 0
    done
  done
  return 1
}

# First usable ComfyUI in the usual places (mirrors comfy_setup.detect_comfy; empty when none).
find_comfy() {
  for dir in "$HOME/ComfyUI" "$HOME/Documents/ComfyUI" "$HOME/Desktop/ComfyUI" "$HOME/Downloads/ComfyUI" \
      "$HOME/Library/Application Support/StabilityMatrix/Packages/ComfyUI" \
      "${XDG_DATA_HOME:-$HOME/.local/share}/StabilityMatrix/Packages/ComfyUI" \
      "$HOME/pinokio/api/comfy.git/app"; do
    if comfy_usable "$dir"; then
      echo "$dir"
      return
    fi
  done
}

# Default config (only if missing). comfy_dir is written only when a ComfyUI is given or found;
# the models are left to the plug-in's defaults and the Models tab, as install.ps1 does.
# Mirror legacy.pick_source and DURABLE_FILES. Even a saved model list alone needs the first-start copy.
previous_settings=
for folder in openfill stable-boy; do
  if [ -f "$PROFILE/$folder/config.json" ]; then previous_settings="$PROFILE/$folder"; break; fi
  for file in hub-selected.json models-cache.json hub-cache.json local-models.json; do
    if [ -z "$previous_settings" ] && [ -f "$PROFILE/$folder/$file" ]; then previous_settings="$PROFILE/$folder"; fi
  done
done
if [ ! -f "$CONFIG" ] && [ ! -f "$CONFIG_DIR/.roodini-migrated.json" ] && [ -n "$previous_settings" ]; then
  LEGACY_CONFIG="$previous_settings/config.json"
  echo "Keeping OpenFill's settings at $previous_settings; Roodini copies them to $CONFIG_DIR"
  echo "  the first time it starts (the old folder stays as it is)."
  if [ -z "$COMFY_DIR" ] && [ -f "$LEGACY_CONFIG" ]; then
    COMFY_DIR=$(sed -n 's/^ *"comfy_dir": *"\(.*\)",\{0,1\} *$/\1/p' "$LEGACY_CONFIG" | head -n 1)
  fi
elif [ ! -f "$CONFIG" ]; then
  mkdir -p "$CONFIG_DIR"
  if [ -z "$COMFY_DIR" ]; then
    COMFY_DIR=$(find_comfy)
    [ -z "$COMFY_DIR" ] || echo "Found ComfyUI: $COMFY_DIR"
  fi
  COMFY_LINE=""
  if [ -n "$COMFY_DIR" ]; then
    # JSON-escape backslashes and double quotes in the path.
    ESCAPED=$(printf '%s' "$COMFY_DIR" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')
    COMFY_LINE="
  \"comfy_dir\": \"$ESCAPED\","
  fi
  umask 077  # config.json will hold the Hugging Face token
  cat > "$CONFIG" <<EOF
{$COMFY_LINE
  "backend": "comfyui",
  "url": "http://127.0.0.1:8188",
  "autostart": true,
  "idle_timeout_minutes": 20
}
EOF
  echo "Wrote default config to $CONFIG"
else
  echo "Keeping existing config at $CONFIG"
  if [ -z "$COMFY_DIR" ]; then
    COMFY_DIR=$(sed -n 's/^ *"comfy_dir": *"\(.*\)",\{0,1\} *$/\1/p' "$CONFIG" | head -n 1)
  fi
fi

HAVE_COMFY=0
if [ -n "$COMFY_DIR" ] && comfy_usable "$COMFY_DIR"; then
  HAVE_COMFY=1
  # Fill and Generative Expand continue the picture into the new area with OpenCV; without it they
  # start from a flat colour. Roodini installs it itself when it sets up its inpaint nodes.
  for py in "$COMFY_DIR"/venv/bin/python3 "$COMFY_DIR"/.venv/bin/python3 "$COMFY_DIR"/env/bin/python3 \
      "$COMFY_DIR"/venv/bin/python "$COMFY_DIR"/.venv/bin/python "$COMFY_DIR"/env/bin/python; do
    if [ -x "$py" ]; then
      if ! "$py" -s -c "import cv2" >/dev/null 2>&1; then
        echo "note: ComfyUI's Python has no OpenCV. Roodini installs it by itself when a fill first needs it;"
        echo "      to do it now: \"$py\" -m pip install opencv-python-headless"
      fi
      break
    fi
  done
elif [ -n "$COMFY_DIR" ]; then
  echo "warning: no usable ComfyUI at $COMFY_DIR (it needs main.py and a venv folder)." >&2
fi
echo ""
echo "Roodini is installed. Next steps:"
echo "  1. Start (or restart) GIMP; plug-ins are registered at start-up."
if [ "$HAVE_COMFY" = 1 ]; then
  echo "  2. Open an image, select an area and run Filters > Roodini > Generative Fill..."
else
  echo "  2. Install ComfyUI in a folder with a venv (the README shows how), then run this script again"
  echo "     with --comfy-dir <folder>, or choose 'I already have ComfyUI' when Roodini asks for it."
  echo "  3. Open an image, select an area and run Filters > Roodini > Generative Fill..."
fi
echo "The first time, the model manager opens: download LaMa (object removal) and DreamShaper 8 Inpainting"
echo "(fill and expand), about 2.3 GB together, then run Generative Fill again."
echo "To remove the plug-in later: sh install.sh --uninstall (add --remove-config to delete the settings too)."
