"""Keep test windows and automated input on the disposable compositor."""

import os
from pathlib import Path
import re


def require_nested_session():
    root = Path(os.environ.get("XDG_RUNTIME_DIR", "")).resolve()
    display = os.environ.get("WAYLAND_DISPLAY", "")
    instance = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
    if (
        not __debug__
        or root.parent != Path("/tmp")
        or not root.name.startswith("t3-wayland-")
        or root != Path.home().resolve()
        or not (root / "test.lua").is_file()
        or not re.fullmatch(r"wayland-\d+", display)
        or not (root / display).is_socket()
        or "WAYLAND_SOCKET" in os.environ
        or not re.fullmatch(r"[a-zA-Z0-9_-]+", instance)
        or not (root / "hypr" / instance / ".socket.sock").is_socket()
    ):
        raise SystemExit(
            "Use isolated.py --visible or --picker for a disposable test session."
        )
