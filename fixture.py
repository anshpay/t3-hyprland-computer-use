from nested_session import require_nested_session

require_nested_session()

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib  # noqa: E402

win = Gtk.Window(title="T3 Computer Use · Input test")
win.set_type_hint(Gdk.WindowTypeHint.DIALOG)
win.set_default_size(380, 200)
win.set_decorated(False)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=24)
win.add(box)
label = Gtk.Label(label="T3 Code  •  Desktop input check")
entry = Gtk.Entry()
button = Gtk.Button(label="Verify")
box.pack_start(label, True, True, 0)
box.pack_start(entry, True, True, 0)
box.pack_start(button, True, True, 0)


def log(*args):
    # Keep accidental keystrokes out of test logs, even in the nested session.
    if args[0] == "TEXT" and args[1] not in {"T3 verified", "Ab3!" * 40, "Hello, T3!"}:
        return
    print(*args, flush=True)


entry.connect("changed", lambda e: log("TEXT", e.get_text()))
entry.connect("activate", lambda e: log("RETURN"))
button.connect("clicked", lambda b: (log("CLICK"), label.set_text("Verified")))
win.connect("destroy", Gtk.main_quit)
win.show_all()


def show():
    for widget in (entry, button):
        a = widget.get_allocation()
        log("POSITION", a.x + a.width // 2, a.y + a.height // 2)
    return False


GLib.timeout_add(1050, show)
GLib.timeout_add_seconds(65, lambda: Gtk.main_quit())
Gtk.main()
