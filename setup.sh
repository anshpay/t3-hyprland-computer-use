#!/usr/bin/env bash
# Create a checkout-local environment. T3 registration is a separate, explicit step.
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ ! -x .venv/bin/python ]]; then
    uv venv --python /usr/bin/python3 .venv
fi
uv pip sync --python .venv/bin/python requirements.txt
.venv/bin/python - <<'PY'
from pathlib import Path
import json
import sys

root = Path.cwd()
print("T3 project MCP server (stdio)")
print(json.dumps({
    "name": "hyprland-desktop",
    "server": {
        "command": sys.executable,
        "args": [str(root / "bridge.py")],
        "enabled": True,
    },
}, indent=2))
print("Emergency stop:", root / "stop.py")
PY
