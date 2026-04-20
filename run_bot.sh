#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
cd "$SCRIPT_DIR"

source "$SCRIPT_DIR/.venv/bin/activate"
exec python "$SCRIPT_DIR/bot.py"
