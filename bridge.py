"""One T3 stdio session. Only the read-only status check can reconnect."""

import functools
import json
import sys
import threading
from mcp.server.fastmcp import FastMCP
from mcp.types import ImageContent
import broker
import desktop as d

server = FastMCP("computer-use", log_level="ERROR")
stream = None
lock = threading.Lock()


def exchange(op, args):
    global stream
    payload = json.dumps([op, args]).encode() + b"\n"
    if len(payload) > broker.MAX_REQUEST_BYTES:
        raise ValueError(
            f"Desktop request exceeds {broker.MAX_REQUEST_BYTES} bytes. No input sent."
        )
    with lock:
        if stream is None:
            d.connect_display()
            stream = broker.connect()
        try:
            stream.write(payload)
            stream.flush()
            line = stream.readline(16 * 1024 * 1024)
            if not line.endswith(b"\n"):
                raise EOFError()
            response = json.loads(line)
        except (OSError, EOFError, ValueError):
            try:
                stream.close()
            except OSError:
                pass
            stream = None
            raise ConnectionError("Desktop service disconnected.") from None
    if "error" in response:
        raise RuntimeError(response["error"])
    result = response["result"]
    if isinstance(result, list):
        mime = result[2] if len(result) > 2 else "image/png"
        return [
            result[0],
            ImageContent(type="image", data=result[1], mimeType=mime),
        ]
    return result


def request(op, args):
    try:
        return exchange(op, args)
    except ConnectionError:
        if op == "status":
            return exchange(op, args)
        raise RuntimeError(
            "Desktop disconnected. Input may have reached the app. Never retry it blindly. Check status first."
        ) from None


def register(fn):
    @functools.wraps(fn)
    def proxy(**args):
        return request(fn.__name__.removeprefix("computer_"), args)

    server.tool()(proxy)


for fn in (
    d.computer_status,
    d.computer_start,
    d.computer_snapshot,
    d.computer_action,
    d.computer_batch,
    d.computer_stop,
):
    register(fn)

if __name__ == "__main__":
    if sys.argv[1:] == ["--stop"]:
        print(request("revoke", {}))
    elif sys.argv[1:] == ["--status"]:
        print(request("status", {}))
    elif sys.argv[1:]:
        raise SystemExit("Use --status or --stop, or no arguments for T3.")
    else:
        server.run()
