import io
import json
import os
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch, MagicMock

import bridge
import desktop as d
from nested_session import require_nested_session


class Guards(unittest.TestCase):
    def test_default_runner_does_not_launch_windows(self):
        script = Path(__file__).with_name("isolated.py")
        with (
            patch.object(sys, "argv", [str(script)]),
            patch("subprocess.call", return_value=0) as command,
            patch("subprocess.Popen") as launch,
            patch("builtins.print"),
            self.assertRaises(SystemExit) as result,
        ):
            runpy.run_path(str(script), run_name="__main__")
        self.assertEqual(result.exception.code, 0)
        command.assert_called_once_with(
            [sys.executable, "-m", "unittest", "-v", "test_guards"],
            cwd=script.resolve().parent,
        )
        launch.assert_not_called()

    def test_helpers_refuse_regular_sessions(self):
        for display in ("wayland-1", "/run/user/1000/wayland-1"):
            with (
                patch.dict(
                    os.environ,
                    {"WAYLAND_DISPLAY": display, "XDG_RUNTIME_DIR": "/run/user/1000"},
                ),
                self.assertRaisesRegex(SystemExit, "isolated.py"),
            ):
                require_nested_session()

    def test_request_limit_keeps_stream_open(self):
        stream = MagicMock()
        stream.readline.return_value = b'{"result": "ok"}\n'
        overhead = len(json.dumps(["action", {"value": ""}]).encode()) + 1
        fits = "a" * (8192 - overhead)
        with patch.object(bridge, "stream", stream):
            for value in (fits + "a", "é" * 1500):
                with self.assertRaisesRegex(ValueError, "8192"):
                    bridge.request("action", {"value": value})
            stream.write.assert_not_called()
            stream.close.assert_not_called()
            self.assertEqual(bridge.request("action", {"value": fits}), "ok")
            self.assertEqual(len(stream.write.call_args.args[0]), 8192)
            self.assertEqual(bridge.request("status", {}), "ok")

    def test_lock(self):
        for state in ({"locked": True}, {}):
            with (
                patch.object(d, "hypr", return_value=state),
                self.assertRaises(RuntimeError),
            ):
                d.require_unlocked()

    def test_denial(self):
        proc = MagicMock()
        proc.__enter__.return_value = proc
        proc.communicate.return_value = ("", None)
        proc.returncode = 1
        with (
            patch.object(d, "require_unlocked"),
            patch.object(
                d, "hypr", return_value=[{"pid": 1, "class": "test", "title": "safe"}]
            ),
            patch.object(d, "eligible", return_value=True),
            patch.object(
                d.subprocess,
                "Popen",
                return_value=proc,
            ),
            self.assertRaisesRegex(RuntimeError, "No window granted"),
        ):
            d.choose()

    def test_stop_closes_picker(self):
        proc = MagicMock()
        proc.__enter__.return_value = proc
        proc.communicate.side_effect = d.subprocess.TimeoutExpired("picker", 0.1)
        with (
            patch.object(d, "require_unlocked"),
            patch.object(
                d,
                "hypr",
                return_value=[dict(pid=5, title="fixture", **{"class": "test"})],
            ),
            patch.object(d, "eligible", return_value=True),
            patch.object(d.subprocess, "Popen", return_value=proc),
            self.assertRaisesRegex(RuntimeError, "revoked"),
        ):
            tick = iter([False, True])
            d.choose(lambda: next(tick))
        proc.terminate.assert_called_once()

    def test_fractional_monitor(self):
        monitor = dict(x=-1536, y=0, width=1920, height=1080, scale=1.25, transform=0)
        self.assertTrue(d.on_monitor(monitor, -1, 863))
        self.assertFalse(d.on_monitor(monitor, 0, 863))
        self.assertFalse(d.on_monitor(monitor, -1, 864))

    def test_high_resolution_capture_and_last_pixel(self):
        original = io.BytesIO()
        d.Pixels.new("RGB", (2400, 1350), "gray").save(original, format="PNG")
        driver = d.Desktop()
        window = dict(at=[0, 0], size=[1920, 1080], stableId="abcd", pid=1)
        responses = {
            "clients": [],
            "layers": {},
            "monitors": [dict(x=0, y=0, width=2400, height=1350, scale=1.25)],
        }
        with (
            patch.object(driver, "check", return_value=window),
            patch.object(d, "run", return_value=original.getvalue()),
            patch.object(d, "hypr", side_effect=responses.get),
            patch.object(d, "dispatch") as send,
        ):
            _, image = driver.snapshot(io.StringIO())
            with d.Pixels.open(io.BytesIO(image.data)) as result:
                self.assertEqual(result.size, (1440, 810))
            driver.act(io.StringIO(), driver.frame, "click", 1439, 809)
            self.assertIn("x=1919,y=1079", send.call_args.args[0])

    def test_focus_away_and_back(self):
        driver = d.Desktop()
        w = dict(
            address="0xabc",
            pid=3,
            stableId="f",
            visible=True,
            mapped=True,
            acceptsInput=True,
        )
        driver.window = d.identity(w)
        driver.expires = d.time.monotonic() + 60
        driver.lease = "sample"
        source, driver.events = d.socket.socketpair()
        driver.events.setblocking(False)
        driver.pending = b""
        with (
            source,
            patch.object(d, "require_unlocked"),
            patch.object(d, "hypr", return_value=w),
        ):
            source.sendall(b"activewindowv2>>abc\n")
            self.assertEqual(driver.check(io.StringIO("sample")), w)
            source.sendall(b"activewindowv2>>def\nactivewindowv2>>abc\n")
            with self.assertRaisesRegex(RuntimeError, "Focus lost"):
                driver.check(io.StringIO("sample"))
            self.assertIsNone(driver.lease)

    def test_floating_over_tiled(self):
        driver = d.Desktop()
        driver.frame = "fresh"
        driver.frame_time = d.time.monotonic()
        driver.geometry = (0, 0, 200, 100)
        driver.pixels = (250, 125)
        w = dict(
            at=[0, 0],
            size=[200, 100],
            stableId="abc",
            pid=1,
            workspace={"id": 1},
            floating=True,
        )
        behind = dict(w, floating=False, pid=2, visible=True, mapped=True)
        responses = {
            "clients": [behind],
            "monitors": [dict(x=0, y=0, width=1920, height=1080, scale=1.25)],
            "layers": {},
        }
        with (
            patch.object(driver, "check", return_value=w),
            patch.object(driver, "snapshot", return_value=[]),
            patch.object(d, "hypr", side_effect=responses.get),
            patch.object(d, "dispatch") as send,
        ):
            driver.act(io.StringIO(), "fresh", "click", 249, 124)
            self.assertIn("x=199,y=99", send.call_args.args[0])

    def test_no_input_on_drift_or_overlap(self):
        driver = d.Desktop()
        w = dict(at=[0, 0], size=[100, 100], stableId="abcd", pid=4)
        driver.frame = "fresh"
        driver.frame_time = d.time.monotonic()
        driver.pixels = (125, 125)
        with (
            patch.object(driver, "check", return_value=w),
            patch.object(d, "dispatch") as send,
            patch.object(
                d, "hypr", return_value=[dict(w, pid=5, visible=True, mapped=True)]
            ),
        ):
            for width, error in [(100, "overlaps"), (99, "resized")]:
                driver.geometry = (0, 0, width, 100)
                with self.assertRaisesRegex(RuntimeError, error):
                    driver.act(io.StringIO(), "fresh", "click", 1, 1)
            send.assert_not_called()

    def test_expired_frame_and_lease(self):
        driver = d.Desktop()
        driver.frame = "old"
        driver.frame_time = d.time.monotonic() - 46
        with (
            patch.object(driver, "check", return_value={}),
            patch.object(d, "dispatch") as send,
        ):
            with self.assertRaisesRegex(RuntimeError, "Stale"):
                driver.act(io.StringIO(), "old", "key", value="enter")
            send.assert_not_called()
        driver.lease = "lease"
        driver.expires = d.time.monotonic() - 1
        with self.assertRaisesRegex(RuntimeError, "No active"):
            driver.check(io.StringIO("lease"))
        self.assertIsNone(driver.lease)

    def test_revoked_during_picker(self):
        with (
            patch.object(d, "choose", return_value={}),
            patch.object(d.desktop, "start") as start,
            patch.object(d, "serial", return_value=io.StringIO()),
        ):
            with self.assertRaisesRegex(RuntimeError, "revoked"):
                d.start_checked(lambda: True)
            start.assert_not_called()

    def test_capslock(self):
        driver = d.Desktop()
        driver.frame = "fresh"
        driver.frame_time = d.time.monotonic()
        driver.geometry = (0, 0, 100, 100)
        window = dict(at=[0, 0], size=[100, 100], stableId="abc", pid=1)
        with (
            patch.object(driver, "check", return_value=window),
            patch.object(d, "dispatch") as send,
            patch.object(
                d,
                "hypr",
                return_value={
                    "keyboards": [
                        {
                            "main": True,
                            "active_keymap": "English (US)",
                            "capsLock": True,
                        }
                    ]
                },
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "Caps Lock"):
                driver.act(io.StringIO(), "fresh", "type", value="hello")
            send.assert_not_called()

    def test_xwayland(self):
        self.assertFalse(
            d.eligible(
                dict(
                    mapped=True,
                    acceptsInput=True,
                    xwayland=True,
                    pid=1,
                    stableId="abc",
                    address="0xff",
                )
            )
        )

    def test_omarchy_passthrough_layers_allowed_and_real_overlays_blocked(self):
        w = dict(
            at=[40, 12],
            size=[1484, 840],
            stableId="abcd",
            pid=1,
            address="0x1",
            workspace={"id": 1},
            floating=False,
            monitor=0,
        )
        monitors = [
            dict(id=0, name="eDP-1", x=0, y=0, width=1920, height=1080, scale=1.25)
        ]
        layers = {
            "eDP-1": {
                "levels": {
                    "2": [
                        dict(x=0, y=0, w=28, h=864, alpha=1, namespace="omarchy-bar"),
                        dict(
                            x=28,
                            y=657,
                            w=1508,
                            h=207,
                            alpha=1,
                            namespace="omarchy-dock",
                        ),
                        dict(
                            x=1200,
                            y=20,
                            w=300,
                            h=80,
                            alpha=1,
                            namespace="omarchy-notifications",
                        ),
                    ],
                    "3": [
                        dict(
                            x=0,
                            y=0,
                            w=1536,
                            h=864,
                            alpha=1,
                            namespace="omarchy-keyboard-panel",
                        )
                    ],
                }
            }
        }
        # Passthrough layers (keyboard panel + dock) must not block clicks.
        d.check_point_clear(w, 400, 700, [], monitors, layers)
        # Real overlays (bar, notification popup) must still block clicks.
        with self.assertRaisesRegex(RuntimeError, "overlay"):
            d.check_point_clear(w, 10, 200, [], monitors, layers)
        with self.assertRaisesRegex(RuntimeError, "overlay"):
            d.check_point_clear(w, 1300, 50, [], monitors, layers)

    def test_cross_workspace_and_floating_zorder(self):
        w = dict(
            at=[300, 139],
            size=[965, 587],
            stableId="a1",
            pid=1,
            address="0x1",
            workspace={"id": 1},
            floating=True,
            focusHistoryID=0,
            monitor=0,
            **{"class": "t3"},
        )
        monitors = [
            dict(id=0, name="eDP-1", x=0, y=0, width=1920, height=1080, scale=1.25)
        ]
        other_ws = dict(
            at=[40, 12],
            size=[1484, 840],
            stableId="b2",
            pid=2,
            address="0x2",
            workspace={"id": 2},
            floating=False,
            visible=True,
            mapped=True,
            hidden=False,
            pinned=False,
            monitor=0,
            **{"class": "brave"},
        )
        behind_float = dict(
            at=[250, 100],
            size=[1000, 700],
            stableId="c3",
            pid=3,
            address="0x3",
            workspace={"id": 1},
            floating=True,
            focusHistoryID=2,
            visible=True,
            mapped=True,
            hidden=False,
            pinned=False,
            monitor=0,
            **{"class": "notes"},
        )
        # Other workspace and lower floating windows must not block clicks.
        d.check_point_clear(w, 500, 300, [other_ws, behind_float], monitors, {})
        # A pinned window on the same monitor must still block clicks.
        pinned_above = dict(behind_float, pinned=True)
        with self.assertRaisesRegex(RuntimeError, "overlaps"):
            d.check_point_clear(w, 500, 300, [pinned_above], monitors, {})

    def test_background_focus_monitor(self):
        driver = d.Desktop()
        w = dict(
            address="0xabc",
            pid=3,
            stableId="f",
            visible=True,
            mapped=True,
            acceptsInput=True,
        )
        driver.window = d.identity(w)
        driver.expires = d.time.monotonic() + 60
        driver.lease = "sample"
        source, sink = d.socket.socketpair()
        driver._attach_monitor_socket(sink, "0xabc")
        try:
            with source:
                source.sendall(b"activewindowv2>>abc\n")
                d.time.sleep(0.02)
                driver._check_lease_and_events(io.StringIO("sample"))
                source.sendall(b"activewindowv2>>def\nactivewindowv2>>abc\n")
                deadline = d.time.monotonic() + 1
                while driver._lost_reason is None and d.time.monotonic() < deadline:
                    d.time.sleep(0.01)
                with self.assertRaisesRegex(RuntimeError, "Focus lost"):
                    driver._check_lease_and_events(io.StringIO("sample"))
                self.assertIsNone(driver.lease)
        finally:
            driver.clear()

    def test_batch_validation_is_all_or_nothing(self):
        driver = d.Desktop()
        driver.frame = "fresh"
        driver.frame_time = d.time.monotonic()
        driver.geometry = (0, 0, 200, 100)
        driver.pixels = (200, 100)
        w = dict(at=[0, 0], size=[200, 100], stableId="abc", pid=1, address="0x1")
        responses = {
            "clients": [],
            "monitors": [dict(x=0, y=0, width=1920, height=1080, scale=1)],
            "layers": {},
        }
        with (
            patch.object(driver, "check", return_value=w),
            patch.object(d, "hypr", side_effect=responses.get),
            patch.object(d, "dispatch") as send,
        ):
            with self.assertRaises(ValueError):
                driver.batch(
                    io.StringIO(),
                    "fresh",
                    [
                        {"action": "click", "x": 10, "y": 10},
                        {"action": "key", "value": "bad_key_name"},
                    ],
                )
            send.assert_not_called()
            self.assertEqual(driver.frame, "fresh")

    def test_batch_executes_sequence_with_single_snapshot(self):
        driver = d.Desktop()
        driver.frame = "fresh"
        driver.frame_time = d.time.monotonic()
        driver.geometry = (0, 0, 200, 100)
        driver.pixels = (200, 100)
        w = dict(at=[0, 0], size=[200, 100], stableId="abc", pid=1, address="0x1")
        responses = {
            "clients": [],
            "monitors": [dict(x=0, y=0, width=1920, height=1080, scale=1)],
            "layers": {},
            "devices": {
                "keyboards": [
                    {"main": True, "active_keymap": "English (US)", "capsLock": False}
                ]
            },
        }
        with (
            patch.object(driver, "check", return_value=w),
            patch.object(driver, "snapshot", return_value=["ok", None]) as snap,
            patch.object(d, "hypr", side_effect=responses.get),
            patch.object(d, "dispatch") as send,
        ):
            driver.batch(
                io.StringIO(),
                "fresh",
                [
                    {"action": "click", "x": 10, "y": 10},
                    {"action": "key", "value": "ctrl+a"},
                    {"action": "type", "value": "Fast!"},
                    {"action": "key", "value": "enter"},
                ],
            )
            self.assertEqual(send.call_count, 4)
            snap.assert_called_once()

    def test_jpeg_header_probe_and_capture_scale(self):
        buf = io.BytesIO()
        d.Pixels.new("RGB", (800, 600), "gray").save(buf, format="JPEG", quality=85)
        raw = buf.getvalue()
        self.assertEqual(d._probe_image_header(raw), (800, 600, "jpeg"))
        self.assertEqual(d.image_mime(raw), "image/jpeg")
        w = dict(at=[0, 0], size=[1920, 1080], monitor=0)
        monitors = [dict(id=0, x=0, y=0, width=2400, height=1350, scale=1.25)]
        # Physical capture is 2400x1350; grim -s 0.600 scales it directly to 1440x810.
        self.assertEqual(d._capture_scale(w, monitors), 0.6)

    def test_damage_aware_snapshot_retries_only_when_unchanged(self):
        img1 = io.BytesIO()
        d.Pixels.new("RGB", (100, 80), "gray").save(img1, format="JPEG")
        img2 = io.BytesIO()
        d.Pixels.new("RGB", (100, 80), "white").save(img2, format="JPEG")
        b1, b2 = img1.getvalue(), img2.getvalue()
        d1 = d.hashlib.blake2b(b1, digest_size=16).digest()
        driver = d.Desktop()
        w = dict(at=[0, 0], size=[100, 80], stableId="abcd", pid=1)
        monitors = [dict(id=0, x=0, y=0, width=1920, height=1080, scale=1)]
        with (
            patch.object(driver, "check", return_value=w),
            patch.object(d, "hypr", return_value=monitors),
            patch.object(d, "run", side_effect=[b2]) as cap_changed,
        ):
            driver.snapshot(io.StringIO(), wait_change=True, prev_digest=d1, settle=0)
            self.assertEqual(cap_changed.call_count, 1)
        with (
            patch.object(driver, "check", return_value=w),
            patch.object(d, "hypr", return_value=monitors),
            patch.object(d, "run", side_effect=[b1, b2]) as cap_unchanged,
        ):
            driver.snapshot(io.StringIO(), wait_change=True, prev_digest=d1, settle=0)
            self.assertEqual(cap_unchanged.call_count, 2)

    def test_hypr_batch_single_roundtrip(self):
        with patch.object(
            d, "ipc", return_value=b'{"locked":false}\n\n\n{"pid":42}'
        ) as call_ipc:
            locked, active = d.hypr_batch("locked", "activewindow")
            call_ipc.assert_called_once_with("[[BATCH]]j/locked;j/activewindow")
            self.assertEqual(locked, {"locked": False})
            self.assertEqual(active, {"pid": 42})

    def test_special_workspace_overlap_blocked(self):
        # Floating regular-workspace window covered by a tiled window on an active special
        # workspace using Hyprland 0.57.2's real schema (address + type, no numeric id).
        w = dict(
            at=[0, 0],
            size=[800, 600],
            stableId="a1",
            pid=1,
            address="0x1",
            workspace={"address": "1", "id": 1, "type": "normal", "name": "1"},
            floating=True,
            focusHistoryID=0,
            monitor=0,
            **{"class": "app"},
        )
        special_win = dict(
            at=[100, 100],
            size=[400, 300],
            stableId="s1",
            pid=2,
            address="0x2",
            workspace={
                "address": "0xsp1",
                "type": "special",
                "name": "special:magic",
            },
            floating=False,
            visible=True,
            mapped=True,
            hidden=False,
            pinned=False,
            monitor=0,
            **{"class": "scratch"},
        )
        mon_active = [
            dict(
                id=0,
                name="eDP-1",
                x=0,
                y=0,
                width=1920,
                height=1080,
                scale=1,
                specialWorkspace={
                    "address": "0xsp1",
                    "type": "special",
                    "name": "special:magic",
                },
            )
        ]
        with self.assertRaisesRegex(RuntimeError, "overlaps"):
            d.check_point_clear(w, 200, 200, [special_win], mon_active, {})
        mon_inactive = [
            dict(
                id=0,
                name="eDP-1",
                x=0,
                y=0,
                width=1920,
                height=1080,
                scale=1,
                specialWorkspace={"address": "", "type": "", "name": ""},
            )
        ]
        d.check_point_clear(w, 200, 200, [special_win], mon_inactive, {})

    def test_start_rolls_back_lease_on_initial_snapshot_failure(self):
        driver = d.Desktop()
        w = dict(
            address="0xabc",
            pid=3,
            stableId="abcd",
            visible=True,
            mapped=True,
            hidden=False,
            acceptsInput=True,
            xwayland=False,
            at=[0, 0],
            size=[200, 100],
            **{"class": "app"},
        )
        lease = io.StringIO()
        with (
            patch.object(d, "hypr_batch", return_value=({"locked": False}, [w], w)),
            patch.object(driver, "_start_monitor"),
            patch.object(
                driver, "snapshot", side_effect=RuntimeError("capture failed")
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "capture failed"):
                driver.start(lease, w)
        self.assertIsNone(driver.lease)
        self.assertEqual(lease.getvalue(), "")

    def test_batch_stops_when_cancelled_during_wait(self):
        driver = d.Desktop()
        driver.frame = "fresh"
        driver.frame_time = 100.0
        driver.geometry = (0, 0, 200, 100)
        driver.pixels = (200, 100)
        w = dict(at=[0, 0], size=[200, 100], stableId="abc", pid=1, address="0x1")
        responses = {
            "clients": [],
            "monitors": [dict(x=0, y=0, width=1920, height=1080, scale=1)],
            "layers": {},
        }
        now = 100.0
        slept = []
        cancelled = False

        def fake_monotonic():
            return now

        def fake_sleep(dt):
            nonlocal now, cancelled
            now += dt
            slept.append(dt)
            # Cancel inside the wait loop after the first 50 ms slice.
            cancelled = True

        with (
            patch.object(driver, "check", return_value=w),
            patch.object(d, "hypr", side_effect=responses.get),
            patch.object(d, "dispatch") as send,
            patch.object(d.time, "monotonic", side_effect=fake_monotonic),
            patch.object(d.time, "sleep", side_effect=fake_sleep),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "Input may have been delivered.*disconnected"
            ):
                driver.batch(
                    io.StringIO(),
                    "fresh",
                    [
                        {"action": "click", "x": 10, "y": 10},
                        {"action": "wait", "ms": 200},
                        {"action": "key", "value": "enter"},
                    ],
                    cancelled=lambda: cancelled,
                )
            # Only step 1 (click) ran; wait aborted after first 50 ms slice and enter never ran.
            self.assertEqual(send.call_count, 1)
            self.assertEqual(slept, [0.05])

    def test_batch_rechecks_keyboard_before_typing(self):
        driver = d.Desktop()
        driver.frame = "fresh"
        driver.frame_time = d.time.monotonic()
        driver.geometry = (0, 0, 200, 100)
        driver.pixels = (200, 100)
        w = dict(at=[0, 0], size=[200, 100], stableId="abc", pid=1, address="0x1")
        caps = False

        def fake_hypr(cmd):
            if cmd == "devices":
                return {
                    "keyboards": [
                        {
                            "main": True,
                            "active_keymap": "English (US)",
                            "capsLock": caps,
                        }
                    ]
                }
            return {
                "clients": [],
                "monitors": [dict(x=0, y=0, width=1920, height=1080, scale=1)],
                "layers": {},
            }[cmd]

        def toggle_caps(_cmd):
            nonlocal caps
            caps = True

        with (
            patch.object(driver, "check", return_value=w),
            patch.object(d, "hypr", side_effect=fake_hypr),
            patch.object(d, "dispatch", side_effect=toggle_caps) as send,
        ):
            with self.assertRaisesRegex(
                RuntimeError, "Input may have been delivered.*Caps Lock"
            ):
                driver.batch(
                    io.StringIO(),
                    "fresh",
                    [
                        {"action": "click", "x": 10, "y": 10},
                        {"action": "type", "value": "hello"},
                    ],
                )
            self.assertEqual(send.call_count, 1)

    def test_batch_rechecks_pointer_clearance_after_delay(self):
        driver = d.Desktop()
        driver.frame = "fresh"
        driver.frame_time = d.time.monotonic()
        driver.geometry = (0, 0, 200, 100)
        driver.pixels = (200, 100)
        w = dict(at=[0, 0], size=[200, 100], stableId="abc", pid=1, address="0x1")
        layers_state = {}

        def fake_hypr(cmd):
            return {
                "clients": [],
                "monitors": [dict(x=0, y=0, width=1920, height=1080, scale=1)],
                "layers": layers_state,
            }[cmd]

        def appear_overlay(_cmd):
            layers_state["eDP-1"] = {
                "levels": {
                    "2": [
                        dict(
                            x=0,
                            y=0,
                            w=100,
                            h=100,
                            alpha=1,
                            namespace="omarchy-notifications",
                        )
                    ]
                }
            }

        with (
            patch.object(driver, "check", return_value=w),
            patch.object(d, "hypr", side_effect=fake_hypr),
            patch.object(d, "dispatch", side_effect=appear_overlay) as send,
        ):
            with self.assertRaisesRegex(RuntimeError, "overlay"):
                driver.batch(
                    io.StringIO(),
                    "fresh",
                    [
                        {"action": "click", "x": 10, "y": 10},
                        {"action": "click", "x": 20, "y": 20},
                    ],
                )
            # Second click was blocked after the notification appeared.
            self.assertEqual(send.call_count, 1)

    def test_lease_expiry_before_first_dispatch_sends_no_input(self):
        w = dict(
            at=[0, 0],
            size=[200, 100],
            stableId="abc",
            pid=1,
            address="0x1",
            mapped=True,
            hidden=False,
            visible=True,
            acceptsInput=True,
            xwayland=False,
            **{"class": "app"},
        )
        batch_reply = b"\n\n\n".join(
            json.dumps(x).encode()
            for x in (
                {"locked": False},
                w,
                [],
                [dict(id=0, x=0, y=0, width=1920, height=1080, scale=1)],
                {},
            )
        )

        # Control: unexpired lease reaches dispatch.
        driver_ok = d.Desktop()
        driver_ok.window = d.identity(w)
        driver_ok.lease = "tok"
        driver_ok.expires = 200.0
        driver_ok.frame = "fresh"
        driver_ok.frame_time = 100.0
        driver_ok.geometry = (0, 0, 200, 100)
        driver_ok.pixels = (200, 100)
        with (
            patch.object(d, "ipc", return_value=batch_reply),
            patch.object(d.time, "monotonic", return_value=105.0),
            patch.object(driver_ok, "snapshot", return_value=["ok", None]),
            patch.object(d, "dispatch") as send_ok,
        ):
            driver_ok.act(io.StringIO("tok"), "fresh", "click", 10, 10)
            send_ok.assert_called_once()

        # Expired during the compositor query: real _check_lease_and_events rejects before dispatch.
        driver_exp = d.Desktop()
        driver_exp.window = d.identity(w)
        driver_exp.lease = "tok"
        driver_exp.expires = 110.0
        driver_exp.frame = "fresh"
        driver_exp.frame_time = 100.0
        driver_exp.geometry = (0, 0, 200, 100)
        driver_exp.pixels = (200, 100)
        now = 105.0

        def advance_during_ipc(_cmd):
            nonlocal now
            now = 115.0
            return batch_reply

        with (
            patch.object(d, "ipc", side_effect=advance_during_ipc),
            patch.object(d.time, "monotonic", side_effect=lambda: now),
            patch.object(d, "dispatch") as send_exp,
        ):
            with self.assertRaisesRegex(RuntimeError, "No active local grant"):
                driver_exp.act(io.StringIO("tok"), "fresh", "click", 10, 10)
            send_exp.assert_not_called()
