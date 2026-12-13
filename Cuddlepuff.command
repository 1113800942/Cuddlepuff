#!/bin/bash
# Cuddlepuff（Mac：理论支持、未实测）
cd "$(dirname "$0")"
# No uv yet: install it once with the official installer, so users install nothing by hand
command -v uv >/dev/null || [ -x "$HOME/.local/bin/uv" ] || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
uv run --no-dev python -m cuddlepuff.firstrun   # first run only: portable Node + Claude / Codex connectors
uv run --no-dev python -m cuddlepuff
