"""Real MCP round trip to a disposable native Wayland app. No user windows selected."""

import asyncio
import base64
import io
import os
from pathlib import Path
import subprocess
import sys
import time
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image
import desktop
from nested_session import require_nested_session

HERE = Path(__file__).resolve().parent


def test_server(pid):
    # In the test process, restrict selection to our own disposable child.
    def fixture_only(cancelled):
        assert not cancelled()
        win = next(w for w in desktop.hypr("clients") if w["pid"] == pid)
        assert win["title"] == "T3 Computer Use · Input test" and not win["xwayland"]
        assert desktop.hypr("activewindow").get("pid") == pid
        x, y = [a + b // 2 for a, b in zip(win["at"], win["size"])]
        desktop.dispatch(
            f"assert(hl.get_active_window().pid=={pid});hl.dispatch(hl.dsp.cursor.move({{x={x},y={y}}}))"
        )
        return win

    desktop.connect_display()
    desktop.runtime = lambda: (
        Path(os.environ["XDG_RUNTIME_DIR"]) / f"t3-smoke-{pid}.lease"
    )
    desktop.choose = fixture_only
    import threading
    import broker

    threading.Thread(target=broker.serve, daemon=True).start()
    for _ in range(100):
        if Path(broker.endpoint()).exists():
            break
        desktop.time.sleep(0.01)
    import bridge

    bridge.server.run()


async def smoke(p):
    async with (
        stdio_client(
            StdioServerParameters(
                command=sys.executable,
                env={
                    k: os.environ[k]
                    for k in [
                        "XDG_RUNTIME_DIR",
                        "HYPRLAND_INSTANCE_SIGNATURE",
                        "WAYLAND_DISPLAY",
                        "DBUS_SESSION_BUS_ADDRESS",
                    ]
                },
                args=[str(HERE / "smoke.py"), str(p.pid)],
            )
        ) as (rx, tx),
        ClientSession(rx, tx) as c,
    ):
        await c.initialize()
        print([tool.name for tool in (await c.list_tools()).tools])

        async def call(tool, args=None, error=None):
            before = time.perf_counter()
            result = await c.call_tool("computer_" + tool, args or {})
            text = result.content[0].text
            print(tool, text[:180])
            assert bool(result.isError) == bool(error) and (not error or error in text)
            if not error and tool in {"start", "snapshot", "action", "batch"}:
                print(
                    "latency_ms",
                    tool,
                    (args or {}).get("action", len((args or {}).get("steps", []))),
                    round(1000 * (time.perf_counter() - before)),
                )
                assert result.content[1].type == "image"
                with Image.open(
                    io.BytesIO(base64.b64decode(result.content[1].data))
                ) as im:
                    im.load()
                    return text.split()[1][:-1], im.size

        await call("status")
        await call("snapshot", error="No active")
        await asyncio.sleep(0.4)
        frame, pixels = await call("start")
        # A malformed request must leave the current connection and frame usable.
        await call(
            "action", dict(action="type", value="x" * 8192, frame=frame), error="8192"
        )
        await call("status")
        import socket
        import json

        with socket.socket(socket.AF_UNIX) as peer:
            peer.connect(
                str(Path(os.environ["XDG_RUNTIME_DIR"]) / f"t3-smoke-{p.pid}.sock")
            )
            peer.sendall(b'["start",{}]\n')
            assert "busy" in json.loads(peer.recv(4096))["error"]
            print("second client refused")
        await asyncio.sleep(0.35)
        target = next(w for w in desktop.hypr("clients") if w["pid"] == p.pid)
        coords = [list(map(int, p.stdout.readline().split()[1:])) for _ in range(2)]
        ex, ey = [int(a * b / c) for a, b, c in zip(coords[0], pixels, target["size"])]
        x, y = [int(a * b / c) for a, b, c in zip(coords[1], pixels, target["size"])]
        print("geom", coords, pixels, target["at"], target["size"], x, y)
        await call(
            "action", dict(action="click", x=-1, y=0, frame=frame), error="within"
        )
        await call(
            "action",
            dict(action="key", value='ctrl+X");', frame=frame),
            error="navigation",
        )
        await call("action", dict(action="type", value="é", frame=frame), error="ASCII")
        frame, _ = await call("action", dict(action="type", value="ab", frame=frame))
        frame, _ = await call(
            "action", dict(action="key", value="backspace", frame=frame)
        )
        frame, _ = await call("action", dict(action="key", value="ctrl+a", frame=frame))
        long_text = "Ab3!" * 40
        frame, _ = await call(
            "action", dict(action="type", value=long_text, frame=frame)
        )
        frame, _ = await call("action", dict(action="key", value="ctrl+a", frame=frame))
        next_frame, _ = await call(
            "action", dict(action="type", value="Hello, T3!", frame=frame)
        )
        await call(
            "action", dict(action="key", value="enter", frame=frame), error="Stale"
        )
        await call("action", dict(action="click", x=x, y=y, frame=frame), error="Stale")
        frame, _ = await call(
            "action", dict(action="key", value="enter", frame=next_frame)
        )
        frame, _ = await call("action", dict(action="move", x=x, y=y, frame=frame))
        frame, _ = await call("action", dict(action="click", x=x, y=y, frame=frame))
        frame, _ = await call(
            "action", dict(action="right_click", x=x, y=y, frame=frame)
        )
        frame, _ = await call(
            "action", dict(action="double_click", x=x, y=y, frame=frame)
        )
        # Invalid batch must fail before sending any input and keep the frame usable.
        await call(
            "batch",
            dict(
                frame=frame,
                steps=[
                    {"action": "click", "x": x, "y": y},
                    {"action": "key", "value": "not_a_real_key"},
                ],
            ),
            error="navigation",
        )
        # Multi-step batch: click entry, select all, retype, press Enter, and click Verify in one call.
        await call(
            "batch",
            dict(
                frame=frame,
                steps=[
                    {"action": "click", "x": ex, "y": ey},
                    {"action": "key", "value": "ctrl+a"},
                    {"action": "type", "value": "Hello, T3!"},
                    {"action": "key", "value": "enter"},
                    {"action": "click", "x": x, "y": y},
                ],
            ),
        )
        await call("stop")
        await call("snapshot", error="No active")
        await call("start")
        with socket.socket(socket.AF_UNIX) as peer:
            peer.connect(
                str(Path(os.environ["XDG_RUNTIME_DIR"]) / f"t3-smoke-{p.pid}.sock")
            )
            peer.sendall(b'["revoke",{}]\n')
            assert "Revoked" in json.loads(peer.recv(4096))["result"]
        await call("snapshot", error="No active")
        print("out-of-band revocation passed")
        await call("start")
        with subprocess.Popen(
            ["/usr/bin/python3", str(HERE / "fixture.py")],
            env={**os.environ, "GDK_BACKEND": "wayland"},
            stdout=subprocess.DEVNULL,
        ) as other:
            try:
                for _ in range(50):
                    if desktop.hypr("activewindow").get("pid") == other.pid:
                        break
                    await asyncio.sleep(0.05)
                else:
                    raise AssertionError("second fixture did not receive focus")
                await call("snapshot", error="Focus lost")
            finally:
                other.terminate()
        p.terminate()
        logs = p.communicate(timeout=3)[0]
        print(
            "\n".join(
                line
                for line in logs.splitlines()
                if not line.startswith("TEXT")
                or line in {"TEXT Hello, T3!", "TEXT " + long_text}
            )
        )
        assert (
            logs.count("TEXT Hello, T3!\n") == 2
            and logs.count("RETURN") == 2
            and logs.count("CLICK") == 4
            and "TEXT " + long_text + "\n" in logs
        )
        await call("snapshot", error="No active")
        await call("stop")


if __name__ == "__main__":
    require_nested_session()
    if len(sys.argv) == 2:
        test_server(int(sys.argv[1]))
    else:
        with subprocess.Popen(
            ["/usr/bin/python3", str(HERE / "fixture.py")],
            env={**os.environ, "GDK_BACKEND": "wayland"},
            stdout=subprocess.PIPE,
            text=True,
        ) as fixture:
            try:
                asyncio.run(smoke(fixture))
            finally:
                if fixture.poll() is None:
                    print(
                        "focused?",
                        desktop.hypr("activewindow").get("pid") == fixture.pid,
                    )
                    fixture.terminate()
                    print(fixture.communicate()[0])
