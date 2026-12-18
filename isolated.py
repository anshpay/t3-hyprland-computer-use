"""Run non-graphical checks by default. Visible tests require an explicit choice."""

import argparse

from pathlib import Path
import time
import os
import sys
import subprocess
import tempfile
import contextlib
import json


@contextlib.contextmanager
def spawn(env, log, *cmd):
    with open(log, "wb") as out:
        p = subprocess.Popen(cmd, env=env, stdout=out, stderr=out)
        try:
            yield p
        finally:
            p.terminate()
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


def wait(f, p, log):
    for _ in range(80):
        if p.poll() is not None:
            break
        if f():
            return
        time.sleep(0.1)
    raise RuntimeError(log.read_text(errors="ignore")[-1300:])


if not __debug__:
    raise SystemExit("Run the tests without Python optimization.")
root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
modes = parser.add_mutually_exclusive_group()
modes.add_argument(
    "--visible",
    action="store_true",
    help="open a temporary Hyprland desktop and automate the disposable input app",
)
modes.add_argument(
    "--picker",
    action="store_true",
    help="open a temporary Hyprland desktop and a manual window picker",
)
modes.add_argument(
    "--lifecycle",
    action="store_true",
    help="open a temporary Hyprland desktop for service restart checks",
)
options = parser.parse_args()
if not any(vars(options).values()):
    print(
        "Running non-graphical checks. Use --visible to open the desktop input test.",
        flush=True,
    )
    sys.exit(
        subprocess.call(
            [sys.executable, "-m", "unittest", "-v", "test_guards"], cwd=root
        )
    )
with tempfile.TemporaryDirectory(prefix="t3-wayland-", dir="/tmp") as tmp:
    t = Path(tmp)
    e = dict(
        PATH="/usr/bin",
        HOME=tmp,
        USER=os.environ["USER"],
        XDG_RUNTIME_DIR=tmp,
        DBUS_SESSION_BUS_ADDRESS=os.environ["DBUS_SESSION_BUS_ADDRESS"],
        LANG="C.UTF-8",
        XDG_SESSION_TYPE="wayland",
        WLR_BACKENDS="headless",
        WLR_LIBINPUT_NO_DEVICES="1",
        WLR_RENDERER="gles2",
        WLR_RENDERER_ALLOW_SOFTWARE="1",
    )
    e["WAYLAND_DISPLAY"] = str(
        Path(os.environ["XDG_RUNTIME_DIR"]) / os.environ["WAYLAND_DISPLAY"]
    )
    (t / "test.lua").write_text(
        'hl.monitor({output="",mode="preferred",position="auto",scale=1})\nhl.config({debug={enable_stdout_logs=true},animations={enabled=false},misc={disable_hyprland_logo=true,disable_splash_rendering=true}})\n'
    )
    with spawn(e, t / "hypr.log", "Hyprland", "--config", str(t / "test.lua")) as hyp:
        wait(lambda: any(t.glob("hypr/*/.socket.sock")), hyp, t / "hypr.log")
        e["HYPRLAND_INSTANCE_SIGNATURE"] = next(
            t.glob("hypr/*/.socket.sock")
        ).parent.name
        data = []

        def registered():
            try:
                data[:] = json.loads(
                    subprocess.check_output(["hyprctl", "-j", "instances"], env=e)
                )
                return len(data) == 1 and data[0]["pid"] == hyp.pid
            except (ValueError, subprocess.CalledProcessError):
                return False

        wait(registered, hyp, t / "hypr.log")
        assert len(data) == 1 and data[0]["pid"] == hyp.pid
        time.sleep(1)
        e["WAYLAND_DISPLAY"] = data[0]["wl_socket"]
        assert (t / e["WAYLAND_DISPLAY"]).is_socket()
        if options.lifecycle:
            assert Path(e["XDG_RUNTIME_DIR"]) == t
            sock = t / "t3-computer-use.sock"

            def check(*args):
                result = subprocess.check_output(
                    [sys.executable, *args], env=e, cwd=root, timeout=15, text=True
                )
                print(result.strip(), flush=True)
                return result

            for _ in range(2):
                assert (
                    "Hyprland ready" in check("bridge.py", "--status")
                    and sock.is_socket()
                )
                assert "revoked" in check("stop.py")
                wait_until = time.monotonic() + 14
                while sock.exists() and time.monotonic() < wait_until:
                    time.sleep(0.2)
                assert not sock.exists()
                print("Broker exited cleanly", flush=True)
            assert "No desktop service" in check("stop.py")
        else:
            subprocess.run(
                [
                    sys.executable,
                    "picker_check.py" if options.picker else "smoke.py",
                ],
                env=e,
                cwd=root,
                check=True,
                timeout=75,
            )
