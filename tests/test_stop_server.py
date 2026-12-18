"""Closing the server with stop.bat: it asks the server to close, so the server's own clean-up runs (Singing Settler's
songs go back in their folder, what it keeps is saved); only a server that does not close in time is closed by force."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from src.http.http_server import http_server

REPO = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(os.name != "nt", reason="the stop script is for Windows")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def post(port: int, headers: dict | None = None) -> tuple[int, dict]:
    request = urllib.request.Request(f"http://127.0.0.1:{port}/stop", data=b"", method="POST", headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def wait_for(condition, seconds=15.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.1)
    return False


def listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


class TestTheServerClosesWhenAsked:
    @pytest.fixture
    def running(self):
        port = free_port()
        server = http_server()
        thread = threading.Thread(target=server.start, args=(port, [], False), daemon=True)
        thread.start()
        assert wait_for(lambda: listening(port)), "the server did not start"
        yield port, thread
        server.stop()
        thread.join(10)

    def test_asked_by_the_stop_script_it_closes(self, running):
        port, thread = running
        assert post(port, {"X-Mantella-Stop": "1"}) == (200, {"stopping": True})
        thread.join(15)
        assert not thread.is_alive(), "the server went on running"

    def test_a_request_without_the_stop_script_header_is_refused(self, running):
        """A web page open in the browser can send a plain request to the server, but not this header."""
        port, thread = running
        assert post(port) == (403, {"stopping": False})
        time.sleep(1)
        assert thread.is_alive() and listening(port)


# A stand-in for the server: a process named main.py on a port. "obeys" closes when asked; "hangs" says it closes
# and does not; "deaf" never answers; "stranger" is another program's server and knows no /stop.
STAND_IN = r'''
import http.server, pathlib, sys, threading, time
port, mode, note = int(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3])
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_POST(self):
        if mode == "deaf":
            time.sleep(60)
            return
        asked = self.path == "/stop" and self.headers.get("X-Mantella-Stop") == "1"
        note.write_text("asked" if asked else "not asked")
        known = mode != "stranger" and self.path == "/stop"
        body = b'{"stopping": true}' if known and asked else b'{}'
        self.send_response(200 if known and asked else 404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        if known and asked and mode == "obeys":
            threading.Thread(target=server.shutdown).start()
server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
server.daemon_threads = True
server.serve_forever()
'''


class TestTheStopScript:
    @pytest.fixture
    def stand_in(self, tmp_path):
        started = []

        def start(mode: str, name: str = "main.py"):
            port = free_port()
            script = tmp_path / name
            script.write_text(STAND_IN, encoding="utf-8")
            note = tmp_path / "note.txt"
            proc = subprocess.Popen([sys.executable, str(script), str(port), mode, str(note)],
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            started.append(proc)
            assert wait_for(lambda: listening(port)), "the stand-in did not start"
            return port, proc, note

        yield start
        for proc in started:
            if proc.poll() is None:
                proc.kill()

    def run_stop(self, port: int, wait: int = 3) -> subprocess.CompletedProcess:
        env = dict(os.environ, MANTELLA_PORT=str(port), MANTELLA_STOP_WAIT=str(wait))
        return subprocess.run(["cmd", "/c", str(REPO / "stop.bat")], cwd=REPO, env=env, capture_output=True,
                              text=True, stdin=subprocess.DEVNULL, timeout=90,
                              creationflags=subprocess.CREATE_NO_WINDOW)

    def test_the_server_is_asked_and_closes_by_itself(self, stand_in):
        port, proc, note = stand_in("obeys")
        result = self.run_stop(port)
        assert note.read_text() == "asked"
        assert wait_for(lambda: proc.poll() is not None, 5)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "Mantella closed." in result.stdout
        assert "force" not in result.stdout

    def test_a_server_that_does_not_close_in_time_is_closed_by_force(self, stand_in):
        port, proc, note = stand_in("hangs")
        result = self.run_stop(port, wait=2)
        assert note.read_text() == "asked"
        assert wait_for(lambda: proc.poll() is not None, 5), "it was left running"
        assert result.returncode == 0, result.stdout + result.stderr
        assert "closed by force" in result.stdout

    def test_a_server_that_does_not_answer_is_closed_by_force(self, stand_in):
        port, proc, _ = stand_in("deaf")
        result = self.run_stop(port, wait=2)
        assert wait_for(lambda: proc.poll() is not None, 5), "it was left running"
        assert result.returncode == 0, result.stdout + result.stderr
        assert "closed by force" in result.stdout

    def test_another_program_on_the_port_is_left_alone(self, stand_in):
        port, proc, _ = stand_in("stranger", name="other_program.py")
        result = self.run_stop(port, wait=2)
        time.sleep(1)
        assert proc.poll() is None, "another program was closed"
        assert result.returncode == 1
        assert "not Mantella" in result.stdout

    def test_nothing_running_is_said_plainly(self):
        result = self.run_stop(free_port())
        assert result.returncode == 0, result.stdout + result.stderr
        assert "Mantella is not running" in result.stdout
