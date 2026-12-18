"""Revoke a grant without starting a server, importing the SDK or requiring compositor access."""

import json
import os
from pathlib import Path
import socket


def stop():
    uid = os.getuid()
    root = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{uid}"))
    if not root.is_absolute() or root.stat().st_uid != uid:
        raise RuntimeError("No local runtime directory.")
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(2)
            sock.connect(str(root / "t3-computer-use.sock"))
            sock.sendall(b'["revoke",{}]\n')
            with sock.makefile("rb") as stream:
                reply = json.loads(stream.readline(512))
            if not isinstance(reply, dict) or reply.get("result") != "Revoked.":
                raise ValueError("Bad response")
            return "Desktop control revoked."
    except (OSError, ValueError) as exc:
        try:
            os.close(
                os.open(
                    root / "t3-computer-use.lease",
                    os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW,
                )
            )
        except FileNotFoundError:
            pass
        if isinstance(exc, (FileNotFoundError, ConnectionRefusedError)):
            return "No desktop service running. Local grant cleared."
        raise RuntimeError(
            "Revocation unconfirmed. Switch window focus immediately."
        ) from None


if __name__ == "__main__":
    print(stop())
