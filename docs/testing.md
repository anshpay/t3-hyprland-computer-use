# Verification and troubleshooting

Run the commands from the checkout after `./setup.sh`. Only the explicit graphical modes (`--visible`, `--picker`, `--lifecycle`) open a temporary Hyprland window on your local display. They use a private runtime directory and close the processes they started. The fixture and its helpers refuse to run outside the temporary session. Do not type private information into the fixture. The test records only the expected text and input events to check the result.

| Command | What to expect |
| --- | --- |
| `.venv/bin/python -m unittest -v test_guards` | Guard tests, including simulated lock, picker cancellation, background focus monitor, Omarchy passthrough layers vs real overlays, cross-workspace and floating z-order, batch validation, JPEG capture scaling, damage-aware retries and a 2400×1350 capture |
| `.venv/bin/python isolated.py` | Guard tests only. No window opens. |
| `.venv/bin/python isolated.py --visible` | A new nested compositor, a disposable app, decoded captures and verified single and batched text, Enter and click events |
| `.venv/bin/python isolated.py --picker` | A manual grant test. Select **T3 Computer Use · Input test** before the 45-second timeout. The test types `T3 verified`, sends Enter and clicks Verify. |
| `.venv/bin/python isolated.py --lifecycle` | Two broker start, revoke and idle exit cycles |

## What we observed on Omarchy

**Desktop.** The unattended test used real input in a nested Hyprland session. It substituted a fixture-only selector for the user picker. The app received a 160-character string, editing shortcuts, `Hello, T3!`, Enter and button clicks across both individual actions and a 5-step `computer_batch` sequence (click entry, Ctrl+A, type, Enter, click Verify). The right-click call returned a frame. We did not check an app-specific context menu.

The test rejected a stale click and a second client. A request exceeding 8,192 bytes was rejected before sending input. The next valid action succeeded on the same grant. Revocation blocked another snapshot. Giving a second disposable app focus ended sharing. A separate live request from T3 reached the picker and timed out without a selection. No input was sent during that request. A complete human-approved desktop action through T3 remains unverified.

**Browser.** Codex and Claude Code each opened a new tab through their own extension, read the Example Domain title and page text, and closed their tab. We separately tested form input, Enter, click submission and reload in T3 Preview. We did not test login flows or purchases.

## When something fails

- **No eligible window.** Check that the app is running natively on Wayland and is mapped. XWayland clients are excluded.
- **Desktop busy.** Another client may hold the grant. Let that client stop. Use the local stop command only when you intend to revoke the current grant.
- **Focus lost.** A popup, approval dialog or another app may have taken focus. Check the screen. Request a new grant only when the user is ready.
- **Window moved or stale frame.** Request a fresh snapshot. Inspect the new layout before acting.
- **Compositor unavailable.** Run `hyprctl -j locked` and check that `grim -h` lists `-T`. The server needs access to the local user's session and a compatible Hyprland Lua API. Do not run it as root.
- **Browser disconnected.** Check the [provider connection](browsers.md) in a live turn. Tool registration alone does not prove browser access.
