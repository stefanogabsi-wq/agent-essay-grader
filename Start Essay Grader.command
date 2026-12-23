#!/bin/bash
# Agent Essay Grader - start file for Mac.
# Double-click this file. The first time, macOS may ask you to confirm (see docs/install-mac.md).
# It installs "uv" (the free tool that runs the app) if it is missing, then starts the app
# and opens your browser. Keep this window open while you mark; close it to stop the app.
#
# Your work is saved in:  Documents/Agent Essay Grader
# Your settings (AI key):  Library/Application Support/Agent Essay Grader/.env

set -u
cd "$(dirname "$0")" || exit 1

echo ""
echo "  Agent Essay Grader"
echo "  ------------------"
echo ""

pause_and_exit() {
  echo ""
  echo "  Press Enter to close this window."
  read -r _
  exit "${1:-1}"
}

# uv installs into ~/.local/bin (older versions: ~/.cargo/bin)
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
  echo "  First start: installing uv, the free tool that runs the app (about one minute)."
  echo "  It comes from astral.sh, the makers of uv."
  echo ""
  if ! curl -LsSf https://astral.sh/uv/install.sh | sh; then
    echo ""
    echo "  Could not install uv. Check your internet connection and try again."
    echo "  If it still fails, follow docs/install-mac.md, section 'If something goes wrong'."
    pause_and_exit 1
  fi
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "  uv was installed but cannot be found. Close this window and double-click the file again."
  pause_and_exit 1
fi

echo "  Starting the app. The first start downloads what it needs and takes a few minutes."
echo "  Your browser opens by itself when the app is ready."
echo ""

# Shown, not quiet: the first download takes minutes and must not look frozen.
if ! uv sync --frozen --no-dev; then
  echo ""
  echo "  The download did not finish. Check your internet connection and double-click the file again."
  pause_and_exit 1
fi
uv run --quiet --frozen --no-dev python packaging/launcher.py
status=$?
if [ "$status" -ne 0 ]; then
  echo ""
  echo "  The app stopped with an error (code $status). The message above says why."
  pause_and_exit "$status"
fi
