"""One local driver per runtime directory. Each stdio bridge owns one connection."""

import base64
import fcntl
import json
import os
import socket
import socketserver
import subprocess
import sys
import threading
import time
from pathlib import Path
import desktop as d

MAX_REQUEST_BYTES = 8192  # Includes the newline terminating each JSON request.

gate = threading.Lock()
owner = None
generation_lock = threading.Lock()
generation = 0
client_lock = threading.Lock()
clients = set()


def endpoint():
    return str(d.runtime().with_suffix(".sock"))


def revision():
    with generation_lock:
        return generation


def revoke():
    global generation
    with generation_lock:
        generation += 1
        os.close(
            os.open(
                d.runtime(),
                os.O_WRONLY | os.O_TRUNC | os.O_CREAT | os.O_NOFOLLOW,
                0o600,
            )
        )
    return "Revoked."


def perform(client, op, args):
    global owner
    if op == "revoke":
        return revoke()
    issued = revision()

    def cancelled():
        if revision() != issued:
            return True
        try:
            return client.request.recv(1, socket.MSG_DONTWAIT | socket.MSG_PEEK) == b""
        except BlockingIOError:
            return False
        except OSError:
            return True

    if not gate.acquire(False):
        raise RuntimeError("Desktop busy.")
    try:
        if owner is not None and (owner is not client or op == "start"):
            try:
                d.computer_status()
            except RuntimeError:
                if d.desktop.lease:
                    raise
            if d.desktop.lease:
                raise RuntimeError("Desktop busy. Stop the current grant first.")
            owner = None
        if cancelled():
            raise RuntimeError("Revoked.")
        if op == "start":
            result = d.start_checked(cancelled)
            owner = client
        elif op == "action":
            result = d.action_checked(cancelled, **args)
        elif op == "batch":
            result = d.batch_checked(cancelled, **args)
        else:
            fn = {
                "status": d.computer_status,
                "snapshot": d.computer_snapshot,
                "stop": d.computer_stop,
            }[op]
            result = fn(**args)
        if cancelled():
            d.desktop.clear()
            raise RuntimeError("Revoked.")
        if isinstance(result, list):
            return [
                result[0],
                base64.b64encode(result[1].data).decode(),
                d.image_mime(result[1].data),
            ]
        return result
    finally:
        if not d.desktop.lease:
            owner = None
        gate.release()


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        global owner
        with client_lock:
            clients.add(self)
        try:
            while line := self.rfile.readline(MAX_REQUEST_BYTES):
                if not line.endswith(b"\n"):
                    break
                try:
                    op, args = json.loads(line)
                    response = {"result": perform(self, op, args)}
                except Exception as exc:
                    response = {"error": str(exc)}
                self.wfile.write(json.dumps(response).encode() + b"\n")
        finally:
            with gate:
                if owner is self:
                    d.desktop.clear()
                    owner = None
            with client_lock:
                clients.discard(self)


def serve():
    os.umask(0o077)
    address = endpoint()
    with open(address + ".lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        Path(address).unlink(missing_ok=True)
        with socketserver.ThreadingUnixStreamServer(address, Handler) as server:
            server.timeout = 10
            while True:
                server.handle_request()
                with client_lock:
                    if not clients and threading.active_count() == 1:
                        Path(address).unlink(missing_ok=True)
                        break


def connect():
    for n in range(120):
        sock = socket.socket(socket.AF_UNIX)
        try:
            sock.settimeout(75)
            sock.connect(endpoint())
            return sock.makefile("rwb")
        except (FileNotFoundError, ConnectionRefusedError):
            sock.close()
            if n in (0, 60):
                subprocess.Popen(
                    [sys.executable, __file__, "--serve"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            time.sleep(0.05)
    raise RuntimeError("Desktop service unavailable.")


if __name__ == "__main__":
    d.connect_display()
    serve()
