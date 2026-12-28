"""Sets up and starts GP-AI on this computer. Run it again at any time: python start.py

  python start.py             start the app, with fictional demo patients on the first run
  python start.py --no-demo   first run without demo data
  python start.py --lan       also open the app to phones and tablets on the same Wi-Fi
"""
import argparse
import hashlib
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
WINDOWS = os.name == "nt"
PY = BACKEND / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def stop(message: str):
    sys.exit(f"\n{message}")


def run(*cmd, cwd=BACKEND):
    if subprocess.run([str(c) for c in cmd], cwd=cwd).returncode:
        stop("That step failed. The message above says why. Fix it and run this command again.")


def once(name: str, source: Path, marker: Path, action):
    """Runs an install step only when its list of packages has changed."""
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if not marker.exists() or marker.read_text() != digest:
        print(f"Installing {name}. This takes a few minutes the first time.")
        action()
        marker.write_text(digest)


def port_is_busy(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def lan_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))  # sends nothing; it only selects the network card
        return s.getsockname()[0]


def setup(demo: bool):
    if not PY.exists():
        print("Creating the Python environment.")
        venv.create(BACKEND / ".venv", with_pip=True)
    once("the backend packages", BACKEND / "requirements.txt", BACKEND / ".venv" / ".installed",
         lambda: run(PY, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", "requirements.txt"))
    npm = shutil.which("npm")
    once("the web packages", FRONTEND / "package-lock.json", FRONTEND / "node_modules" / ".installed",
         lambda: run(npm, "ci", "--no-fund", "--no-audit", cwd=FRONTEND))

    env = BACKEND / ".env"
    if not env.exists():
        if (BACKEND / "gpai.db").exists():
            stop("backend/.env is missing, but a database exists. Put your saved .env back, because it holds the key that reads this data.")
        text = (BACKEND / ".env.example").read_text(encoding="utf-8")
        env.write_text(text.replace("ENCRYPTION_KEYS=\n", f"ENCRYPTION_KEYS={secrets.token_urlsafe(48)}\n"), encoding="utf-8")
        print("Created backend/.env with a new encryption key. Keep a private copy of this file.")
    run(PY, "-m", "app.manage", "migrate")
    if demo:
        run(PY, "-m", "app.manage", "seed-demo")


def end(process: subprocess.Popen):
    if process.poll() is None:
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        else:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--no-demo", action="store_true")
    p.add_argument("--lan", action="store_true")
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args()
    if sys.version_info < (3, 11):
        stop("GP-AI needs Python 3.11 or newer: https://www.python.org/downloads/")
    node = shutil.which("node")
    if not node or not shutil.which("npm"):
        stop("GP-AI needs Node.js 22 or newer: https://nodejs.org/")
    if int(subprocess.run([node, "-p", "process.versions.node.split('.')[0]"], capture_output=True, text=True).stdout) < 22:
        stop("Your Node.js is too old. GP-AI needs version 22 or newer: https://nodejs.org/")
    for port in (3000, 8000):
        if port_is_busy(port):
            stop(f"Port {port} is already in use. GP-AI may already be running. Close the other window and try again.")

    setup(demo=not args.no_demo)
    env, host, address = dict(os.environ), "127.0.0.1", ""
    if args.lan:
        address, host = lan_address(), "0.0.0.0"
        env["DEV_ORIGINS"] = address
    group = {} if WINDOWS else {"start_new_session": True}
    api = subprocess.Popen([PY, "-m", "uvicorn", "app.main:app", "--port", "8000", "--log-level", "warning"], cwd=BACKEND, **group)
    web = subprocess.Popen([node, "node_modules/next/dist/bin/next", "dev", "-H", host, "-p", "3000"], cwd=FRONTEND, env=env, **group)
    closing = [getattr(signal, n) for n in ("SIGTERM", "SIGHUP") if hasattr(signal, n)]  # SIGHUP: the terminal was closed
    for s in closing:
        signal.signal(s, lambda *_: sys.exit(0))
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(120):
            if api.poll() is not None or web.poll() is not None:
                break
            try:
                opener.open("http://127.0.0.1:3000/login", timeout=30).close()
                opener.open("http://127.0.0.1:8000/api/health", timeout=5).close()
            except OSError:
                time.sleep(0.5)
                continue
            print("\nGP-AI is ready: http://localhost:3000")
            if args.lan:
                print(f"On your phone or tablet: http://{address}:3000  (fictional patients only)")
            print("Press Ctrl+C here to stop it.\n")
            if not args.no_browser:
                webbrowser.open("http://localhost:3000")
            break
        while api.poll() is None and web.poll() is None:
            time.sleep(1)
        print("One part of GP-AI stopped. The message above says why.")
    except KeyboardInterrupt:
        print("\nStopping GP-AI.")
    finally:
        for s in (signal.SIGINT, *closing):
            signal.signal(s, signal.SIG_IGN)  # a second Ctrl+C must not leave a server running
        end(web)
        end(api)


if __name__ == "__main__":
    main()
