"""The stand-in file manager (story D10), not a real one: it owns org.freedesktop.FileManager1 on the drill's own session
bus, as a desktop's file manager does, and records each call it gets, one JSON line each. It shows nothing and opens
nothing. `python3 filemanager.py <log>` serves (it prints `ready` once it owns the name); the drill reads the log with
shown() and opened(). The stand-in xdg-open (bin/xdg-open) records to the same log."""
import json, sys
from urllib.parse import unquote, urlsplit

NAME = "org.freedesktop.FileManager1"
PATH = "/org/freedesktop/FileManager1"
METHODS = ("ShowFolders", "ShowItems", "ShowItemProperties")
XML = ('<node><interface name="%s">' % NAME
       + "".join('<method name="%s"><arg type="as" direction="in"/><arg type="s" direction="in"/></method>' % m for m in METHODS)
       + "</interface></node>")


def record(method, uris, startup_id):
    return json.dumps({"method": method, "uris": list(uris), "startup_id": startup_id})


def uri_path(uri):
    """the local path of a file:// URI, or None"""
    u = urlsplit(uri)
    return unquote(u.path) if u.scheme == "file" and u.netloc in ("", "localhost") else None


def entries(log):
    for line in log.splitlines():
        try: e = json.loads(line)
        except ValueError: continue
        if isinstance(e, dict): yield e


def shown(log):
    """the paths the app asked the file manager to show (ShowItems: select the item in its folder)"""
    return [p for e in entries(log) if e.get("method") == "ShowItems" for p in map(uri_path, e.get("uris", [])) if p]


def opened(log):
    """anything the app asked to open in another program"""
    return [f"{e['method']} {u}" for e in entries(log) if e.get("method") == "xdg-open" for u in e.get("uris", [])]


def register(conn, iface, call):
    """export the stand-in at PATH. GLib 2.84 added register_object_with_closures2 and PyGObject 3.56 (Ubuntu 26.04)
    warns on the older register_object, the only one before it (Ubuntu 24.04)"""
    reg = getattr(conn, "register_object_with_closures2", None) or conn.register_object
    return reg(PATH, iface, call, None, None)


def serve(log):
    from gi.repository import Gio, GLib
    iface = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
    loop = GLib.MainLoop()

    def call(conn, sender, path, name, method, params, invocation):
        uris, startup_id = params.unpack()
        with open(log, "a") as f: f.write(record(method, uris, startup_id) + "\n")
        invocation.return_value(None)

    def bus(conn, name): register(conn, iface, call)
    def got(conn, name): print("ready", flush=True)
    def lost(conn, name):
        print(f"stand-in file manager: could not own {NAME} on the session bus", file=sys.stderr, flush=True); loop.quit()

    Gio.bus_own_name(Gio.BusType.SESSION, NAME, Gio.BusNameOwnerFlags.DO_NOT_QUEUE, bus, got, lost)
    loop.run()
    return 1


if __name__ == "__main__":
    sys.exit(serve(sys.argv[1]))
