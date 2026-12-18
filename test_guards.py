import io
import unittest
from unittest.mock import patch, MagicMock
import desktop as d


class Guards(unittest.TestCase):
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
