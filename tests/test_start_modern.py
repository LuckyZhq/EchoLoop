import errno
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.error import URLError
from urllib.request import urlopen

import pytest

from echoloop import server

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("start_modern", ROOT / "scripts" / "start_modern.py")
launcher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(launcher)


def free_port():
    with socket.socket() as connection:
        connection.bind(("127.0.0.1", 0))
        return connection.getsockname()[1]


class FakeBackend(BaseHTTPRequestHandler):
    server_version = "echoloop"

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        payload = json.dumps({"running": "isolated", "stale": False, "marker": "isolated-backend"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


@pytest.fixture
def fake_backend():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), FakeBackend)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield httpd
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()


@pytest.fixture
def fake_frontend():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/api/version":
                payload = b'{"running":"isolated"}'
            else:
                payload = b'<script src="/@vite/client"></script><script src="/src/main.tsx"></script>'
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield httpd
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()


def test_occupied_development_port_is_left_alone(monkeypatch, capsys):
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        monkeypatch.setenv("ECHOLOOP_DEV_PORT", str(occupied.getsockname()[1]))
        monkeypatch.setenv("ECHOLOOP_PORT", str(free_port()))
        assert launcher.main() == 1
        assert "occupied" in capsys.readouterr().err
        assert launcher.listening(occupied.getsockname()[1])


def test_missing_node_is_reported_without_starting_processes(monkeypatch, capsys):
    monkeypatch.setenv("ECHOLOOP_PORT", str(free_port()))
    monkeypatch.setenv("ECHOLOOP_DEV_PORT", str(free_port()))
    monkeypatch.setattr(launcher.shutil, "which", lambda _: None)
    assert launcher.main() == 1
    assert "Node.js and npm" in capsys.readouterr().err


def test_existing_services_are_reused_and_left_running(fake_backend, fake_frontend, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("ECHOLOOP_PORT", str(fake_backend.server_port))
    monkeypatch.setenv("ECHOLOOP_DEV_PORT", str(fake_frontend.server_port))
    monkeypatch.setenv("ECHOLOOP_NO_BROWSER", "1")
    monkeypatch.setattr(launcher.shutil, "which", lambda _: sys.executable)
    monkeypatch.setattr(launcher.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=sys.executable))
    monkeypatch.setattr(launcher, "start_process", lambda *args, **kwargs: pytest.fail("started an extra process"))
    monkeypatch.setattr(launcher.sys, "stdin", io.StringIO("\n"))
    vite = tmp_path / "vite.js"
    vite.touch()
    monkeypatch.setattr(launcher, "VITE", vite)
    assert launcher.main() == 0
    assert "Reusing the existing Vite server" in capsys.readouterr().out
    assert launcher.listening(fake_backend.server_port)
    assert launcher.listening(fake_frontend.server_port)


def test_existing_backend_does_not_trigger_stale_restart(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "LIBRARY_DIR", tmp_path)
    monkeypatch.setattr(server, "say", lambda *args: None)
    monkeypatch.setattr(server, "_already_running", lambda _: True)
    monkeypatch.setattr(server, "_running_is_stale", lambda _: pytest.fail("checked for automatic restart"))
    monkeypatch.setattr(server, "_request_shutdown", lambda _: pytest.fail("stopped an existing backend"))
    monkeypatch.setattr(server, "App", lambda: None)
    monkeypatch.setattr(server, "make_handler", lambda _: None)
    monkeypatch.setattr(server.network, "bind_host", lambda: "127.0.0.1")

    def occupied(*args):
        raise OSError(errno.EADDRINUSE, "occupied")

    monkeypatch.setattr(server, "Server", occupied)
    with pytest.raises(SystemExit) as result:
        server.main(open_browser=False, restart_stale=False)
    assert result.value.code == 0


@pytest.mark.skipif(
    sys.platform != "win32" or not shutil.which("uv") or not shutil.which("node") or not shutil.which("npm"),
    reason="Windows launcher with uv, Node.js and npm required",
)
def test_one_click_launcher_reuses_backend_and_stops_vite(fake_backend, tmp_path):
    frontend_port = free_port()
    env = os.environ.copy()
    env.update({
        "ECHOLOOP_PORT": str(fake_backend.server_port),
        "ECHOLOOP_DEV_PORT": str(frontend_port),
        "ECHOLOOP_NO_BROWSER": "1",
        "ECHOLOOP_NO_PAUSE": "1",
        "ECHOLOOP_SKIP_BUILD": "1",
        "ECHOLOOP_VITE_CACHE_DIR": str(tmp_path / "vite-cache"),
        "ECHOLOOP_LIBRARY": str(tmp_path / "library"),
        "ECHOLOOP_ARTICLES": str(tmp_path / "articles"),
    })
    process = subprocess.Popen(
        [os.environ.get("COMSPEC", "cmd.exe"), "/c", str(ROOT / "EchoLoop-modern.bat"), "--no-browser"],
        cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
    )
    marker = None
    try:
        deadline = time.monotonic() + 600
        html = None
        while time.monotonic() < deadline and process.poll() is None:
            try:
                with urlopen(f"http://127.0.0.1:{frontend_port}/static/modern/", timeout=1) as response:
                    html = response.read()
                break
            except (OSError, URLError):
                time.sleep(0.25)
        if html:
            with urlopen(f"http://127.0.0.1:{frontend_port}/api/version", timeout=5) as response:
                marker = json.load(response)["marker"]
    finally:
        try:
            output, _ = process.communicate(input="\n", timeout=20)
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
            output, _ = process.communicate()
    assert process.returncode == 0, output
    assert html and b"/@vite/client" in html, output
    assert marker == "isolated-backend", output
    assert not launcher.listening(frontend_port)
    assert launcher.listening(fake_backend.server_port)


def test_isolated_backend_process_starts_and_stops(tmp_path):
    source = tmp_path / "src"
    shutil.copytree(ROOT / "src" / "echoloop", source / "echoloop", ignore=shutil.ignore_patterns("__pycache__"))
    (source / "sitecustomize.py").write_text(
        "import sys\n"
        "if sys.argv[0] == '-c':\n"
        "    from echoloop import server\n"
        "    from types import SimpleNamespace\n"
        "    server.App = SimpleNamespace\n"
        "    server._start_upgrade_check = lambda: None\n"
        "    server.periodicals.ensure_seeded_async = lambda: None\n"
        "    server.backup.start_auto = lambda: None\n"
        "    server.asr.ensure_default_model_async = lambda: None\n",
        encoding="utf-8",
    )
    backend_port = free_port()
    env = os.environ.copy()
    env.update({
        "ECHOLOOP_PORT": str(backend_port),
        "ECHOLOOP_LIBRARY": str(tmp_path / "library"),
        "ECHOLOOP_ARTICLES": str(tmp_path / "articles"),
        "PYTHONPATH": str(source),
    })
    process = launcher.start_process(
        [sys.executable, "-c", "from echoloop.server import main; main(open_browser=False, restart_stale=False)"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
    )
    try:
        url = f"http://127.0.0.1:{backend_port}"
        launcher.wait_for(lambda: launcher.is_backend(url), process, "Backend", timeout=30)
        with urlopen(url + "/api/version", timeout=5) as response:
            assert json.load(response)["running"]
        assert (tmp_path / "library").is_dir()
    finally:
        launcher.stop_process(process)
    assert not launcher.listening(backend_port)
