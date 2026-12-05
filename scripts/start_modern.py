"""Start the React preview and the existing Python backend together."""
from __future__ import annotations

import json
import os
import signal
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
VITE = FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"


def port(name: str, default: str) -> int:
    value = os.environ.get(name, default)
    if not value.isdecimal() or not 1 <= int(value) <= 65535:
        raise ValueError(f"{name} must be a port from 1 to 65535")
    return int(value)


def listening(port_number: int) -> bool:
    with socket.socket() as connection:
        connection.settimeout(0.5)
        return connection.connect_ex(("127.0.0.1", port_number)) == 0


def is_backend(url: str) -> bool:
    try:
        response = urlopen(Request(url, method="HEAD"), timeout=2)
    except HTTPError as error:
        response = error
    except (OSError, URLError):
        return False
    with response:
        return response.headers.get("Server", "").startswith(("echoloop", "ielts-study", "whatsub-lite"))


def is_frontend(frontend: str, backend: str) -> bool:
    try:
        with urlopen(frontend, timeout=2) as response:
            html = response.read(65536)
        if b"/@vite/client" not in html or b"/src/main.tsx" not in html:
            return False
        with urlopen(frontend.split("/static/modern/", 1)[0] + "/api/version", timeout=2) as response:
            proxied = json.load(response)
        with urlopen(backend + "/api/version", timeout=2) as response:
            direct = json.load(response)
        return bool(direct.get("running")) and proxied.get("running") == direct["running"]
    except (OSError, URLError, ValueError, TypeError, AttributeError):
        return False


def wait_for(check, process: subprocess.Popen, name: str, timeout: int = 90) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{name} exited before it was ready")
        if check():
            return
        time.sleep(0.25)
    raise RuntimeError(f"{name} did not become ready within {timeout} seconds")


def start_process(command: list[str], **kwargs) -> subprocess.Popen:
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    return subprocess.Popen(command, creationflags=flags, **kwargs)


def stop_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            process.send_signal(signal.CTRL_BREAK_EVENT)
        except OSError:
            pass
    else:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
            )
        else:
            process.kill()
        process.wait(timeout=5)


def main() -> int:
    children: list[subprocess.Popen] = []
    try:
        backend_port = port("ECHOLOOP_PORT", os.environ.get("IELTS_PORT") or os.environ.get("WHATSUB_PORT") or "8765")
        frontend_port = port("ECHOLOOP_DEV_PORT", "5173")
        if frontend_port == backend_port:
            raise ValueError("ECHOLOOP_DEV_PORT and ECHOLOOP_PORT must differ")
        backend = f"http://127.0.0.1:{backend_port}"
        frontend = f"http://127.0.0.1:{frontend_port}/static/modern/"

        existing_frontend = listening(frontend_port)
        existing_backend = listening(backend_port)
        if existing_backend and not is_backend(backend + "/"):
            raise RuntimeError(f"Backend port {backend_port} is occupied by another program")
        if existing_backend:
            try:
                with urlopen(backend + "/api/version", timeout=2) as response:
                    version = json.load(response)
                if not version.get("running"):
                    raise ValueError("missing backend version")
                if version.get("stale"):
                    print("[EchoLoop] The existing backend uses older code; restart it separately to update it.", flush=True)
            except (OSError, ValueError, AttributeError, URLError) as error:
                raise RuntimeError("The existing backend is too old to use this preview; restart it separately") from error
        if existing_frontend and (not existing_backend or not is_frontend(frontend, backend)):
            raise RuntimeError(f"Development port {frontend_port} is occupied; set ECHOLOOP_DEV_PORT to another port")

        node = shutil.which("node")
        npm = shutil.which("npm")
        if not node or not npm:
            raise RuntimeError("Node.js and npm are required; install them and reopen this launcher")
        node = subprocess.run(
            [node, "-p", "process.execPath"], capture_output=True, text=True,
            encoding="utf-8", check=True, timeout=10,
        ).stdout.strip()
        if not Path(node).is_file():
            raise RuntimeError("Could not resolve the active Node.js executable")
        if not VITE.is_file():
            if VITE.parents[2].exists():
                raise RuntimeError("frontend/node_modules is incomplete; run npm install in frontend")
            print("[EchoLoop] Installing frontend dependencies...", flush=True)
            subprocess.run([npm, "ci"], cwd=FRONTEND, check=True)

        if os.environ.get("ECHOLOOP_SKIP_BUILD") != "1":
            print("[EchoLoop] Building the same-origin preview...", flush=True)
            subprocess.run([npm, "run", "build"], cwd=FRONTEND, check=True)

        if existing_backend:
            print(f"[EchoLoop] Reusing the existing backend: {backend}", flush=True)
        else:
            print("[EchoLoop] Starting the Python backend...", flush=True)
            backend_process = start_process(
                [sys.executable, "-c", "from echoloop.server import main; main(open_browser=False, restart_stale=False)"],
                cwd=ROOT,
            )
            children.append(backend_process)
            wait_for(lambda: is_backend(backend + "/"), backend_process, "Backend", timeout=600)

        if existing_frontend:
            print(f"[EchoLoop] Reusing the existing Vite server: {frontend}", flush=True)
        else:
            env = os.environ.copy()
            env["VITE_ECHOLOOP_BACKEND"] = backend
            print("[EchoLoop] Starting the Vite development server...", flush=True)
            frontend_process = start_process(
                [node, str(VITE), "--host", "127.0.0.1", "--port", str(frontend_port), "--strictPort"],
                cwd=FRONTEND,
                env=env,
            )
            children.append(frontend_process)
            wait_for(lambda: is_frontend(frontend, backend), frontend_process, "Vite")

        print(f"\n[EchoLoop] Preview: {backend}/modern/", flush=True)
        print(f"[EchoLoop] Development with hot reload: {frontend}", flush=True)
        print("[EchoLoop] Press Enter or Ctrl+C to stop the processes started here.", flush=True)
        if "--no-browser" not in sys.argv and not os.environ.get("ECHOLOOP_NO_BROWSER"):
            webbrowser.open(backend + "/modern/")

        stop = threading.Event()

        def read_stop() -> None:
            try:
                if sys.stdin.readline():
                    stop.set()
            except (OSError, ValueError):
                pass

        threading.Thread(target=read_stop, daemon=True).start()
        while not stop.wait(0.5):
            for process in children:
                if process.poll() is not None:
                    raise RuntimeError("A started process exited; stopping the remaining processes")
        return 0
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"[EchoLoop] {error}", file=sys.stderr, flush=True)
        return 1
    finally:
        for process in reversed(children):
            stop_process(process)


if __name__ == "__main__":
    raise SystemExit(main())
