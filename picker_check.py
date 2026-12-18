"""Real opt-in check. Requires nested runtime, a human selection and the installed bridge."""

import os
import asyncio
import subprocess
from pathlib import Path
import desktop
from nested_session import require_nested_session
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


MCP = {
    "command": sys.executable,
    "args": [str(Path(__file__).resolve().with_name("bridge.py"))],
}


async def main():
    require_nested_session()
    env = {**os.environ, "GDK_BACKEND": "wayland"}
    assert not desktop.hypr("clients")
    with subprocess.Popen(
        ["/usr/bin/python3", "fixture.py"], env=env, stdout=subprocess.PIPE, text=True
    ) as app:
        try:
            positions = [
                list(map(int, app.stdout.readline().split()[1:])) for _ in range(2)
            ]
            async with (
                stdio_client(StdioServerParameters(**MCP, env=env)) as io,
                ClientSession(*io) as session,
            ):
                await session.initialize()

                async def call(op, **args):
                    r = await session.call_tool("computer_" + op, args)
                    text = r.content[0].text
                    print(op, text, flush=True)
                    if r.isError:
                        raise RuntimeError("Picker or action refused")
                    return text.split()[1].rstrip(".")

                frame = await call("start")
                try:
                    target = desktop.hypr("activewindow")
                    assert target["pid"] == app.pid
                    frame = await call(
                        "action", frame=frame, action="type", value="T3 verified"
                    )
                    frame = await call(
                        "action", frame=frame, action="key", value="enter"
                    )
                    # Inspect returned frame dimensions directly for the button check.
                    shot = await session.call_tool("computer_snapshot", {})
                    assert not shot.isError
                    parts = shot.content[0].text.split()
                    size = [int(parts[2]), int(parts[4])]
                    x, y = [
                        int(a * b / c)
                        for a, b, c in zip(positions[1], size, target["size"])
                    ]
                    await call("action", frame=parts[1][:-1], action="click", x=x, y=y)
                finally:
                    await call("stop")
        finally:
            app.terminate()
            logs = app.communicate(timeout=2)[0]
            print(logs, flush=True)
        assert (
            "TEXT T3 verified" in logs
            and logs.count("RETURN") == 1
            and logs.count("CLICK") == 1
        )


asyncio.run(main())
