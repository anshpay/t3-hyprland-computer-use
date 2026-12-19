# Computer use for Codex and Claude on Omarchy

Give a T3 Code agent three minutes to work in **one native Wayland window you choose**. A local picker asks which window to share. The agent gets a screenshot, clicks or types, then sees a fresh screenshot. Switch focus to end the grant.

We built this for [Omarchy](https://omarchy.org) and [T3 Code](https://github.com/pingdotgg/t3code). It runs as an external [Model Context Protocol](https://modelcontextprotocol.io/) (MCP) server on Hyprland. You can use it with the stock T3 Code app.

| What you want to do | Which tool to use |
| --- | --- |
| Work in a Linux app | This repo's `hyprland-desktop` server, shared by Codex and Claude Code |
| Work in an existing browser profile | The official ChatGPT extension for Codex or Claude in Chrome for Claude Code |
| Test a web app in T3's browser | T3 Preview, which has its own session |

The browser extensions work independently of this driver. [Set up the native browser integrations](docs/browsers.md) if you want to use an existing browser profile.

## Try it on Omarchy

Use a local, unlocked Hyprland session. We tested Hyprland 0.57.2 with its Lua dispatch API, `grim` 1.5.0 with per-window capture, Python 3.14 and T3 Code 0.1.16. Earlier Hyprland releases and other compositors may lack the required interfaces.

1. Install the missing packages. The GTK packages are for the disposable test window. Run the driver as your normal desktop user.

   ```sh
   sudo pacman -S --needed git uv python grim zenity gtk3 python-gobject
   git clone https://github.com/anshpay/t3-hyprland-computer-use.git
   cd t3-hyprland-computer-use
   ./setup.sh
   ```

2. Check the connection and run the test before sharing a real app.

   ```sh
   .venv/bin/python bridge.py --status
   .venv/bin/python isolated.py
   ```

   The first command should say **Hyprland ready**. The second runs guard tests without opening a window. To see the optional GTK input test in a temporary nested desktop, run `.venv/bin/python isolated.py --visible`. [More tests and expected results](docs/testing.md).

3. Create a dedicated T3 project on the same machine. In **Settings → Tools**, add a stdio server named `hyprland-desktop`. Use the absolute command and single argument printed by `./setup.sh`. Keep the environment default off and enable it for the project. You can also ask T3 to [add a server for one project](https://github.com/pingdotgg/t3code/blob/v0.1.16/docs/user/tools.md#per-project) and give it the printed values. The setup script creates a local virtual environment and leaves T3 and provider settings untouched.

4. Start a fresh **approval-required** chat with Codex or Claude Code. Open an empty text editor and ask the agent to try this task.

   > Use hyprland-desktop. Check status, then ask me to share one window. If I select an empty text editor, type Hello from T3, check the returned screenshot and stop. Don't save the file or switch apps.

5. Check the app and title in the local picker before you click **Share window**. Nothing is selected by default. Leave the editor focused during input. A focus change, including one caused by a permission dialog, can end sharing.

## Stop immediately

Switch focus or run this from the checkout. It revokes the current grant across clients and cancels a pending picker. It cannot undo input already delivered.

```sh
/usr/bin/python3 stop.py
```

To uninstall, revoke access, remove the server from T3, and close the agent sessions that used it. The local broker exits when idle. You can then delete the checkout and its virtual environment.

## What the agent can do

| Tool | Effect |
| --- | --- |
| `computer_status` | Check availability without a screenshot or grant |
| `computer_start` | Request local selection and return the first window image and frame ID |
| `computer_snapshot` | Refresh the approved window image and replace the frame ID |
| `computer_action` | Move, click, double-click, right-click, type or send a key using the latest frame ID |
| `computer_batch` | Run 1–16 validated sequential actions (including short waits) and return one updated screenshot |
| `computer_stop` | End the requesting session's grant |

Each T3 session runs [a stdio bridge](bridge.py). A [shared broker](broker.py) gives one client at a time access to [the Hyprland driver](desktop.py). The driver captures the selected window with `grim -t jpeg -T` (downscaling in C when the physical capture exceeds 1440×1080), maps image pixels to logical window coordinates, batches Hyprland IPC checks, monitors `.socket2.sock` continuously in the background for instant focus-loss revocation, and checks the target again inside the compositor before every dispatch. After an action, the driver performs a bounded frame-change check: if the first capture matches the previous screenshot, it waits 55 ms and captures once more (call `computer_snapshot` to refresh if an expected change is not visible yet). A used frame, a frame older than 45 seconds, or a change in window geometry requires a new snapshot.

## Limits and privacy

- Screenshots go to the selected agent and may leave your computer or appear in chat history. Share a disposable window first. Keep secrets, terminals with sensitive output and password managers out of view.
- The window grant applies to this server. Other tools available to an agent, including shell access, have their own permissions. The broker runs as your desktop user. It cannot isolate you from other programs running as that user.
- A window can change contents without moving. A valid frame ID cannot guarantee that a button is still there. If an input result is uncertain, inspect the app before trying again.
- Desktop typing supports up to 160 printable ASCII characters per call with an English (US) layout and Caps Lock off. Send Enter separately. Use PageUp or PageDown for paging. Drag, arbitrary Unicode entry and XWayland windows are unsupported.
- This is a community integration. The desktop driver requires Hyprland. Browser access depends on your provider, extension and site permissions.

See [what we verified](docs/testing.md) for the live browser results, the desktop test boundary and troubleshooting.
