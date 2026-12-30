"""Sets up and starts GP-AI on this computer. Run it again at any time: python start.py

  python start.py             start the app, with fictional demo patients on the first run
  python start.py --no-demo   first run without demo data
  python start.py --lan       also open the app to phones and tablets on the same Wi-Fi
  python start.py --share doctor@example.com
                              let this person, and nobody else, open the app over the internet. Cloudflare checks the email address
  python start.py --invite "Dr Rao" "Dr Khan"
                              open the app over the internet with a private link for each person, without Cloudflare's email check
  python start.py --update    get the newest version, then start. Records are copied before the database changes
  python start.py --undo-update
                              go back to the version before, keeping the records
"""
import argparse
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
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
    remember_older()
    run(PY, "-m", "app.manage", "migrate")
    if demo:
        run(PY, "-m", "app.manage", "seed-demo")


# --- Versions, for --update and --undo-update ---

VERSIONS = ROOT / ".tools" / "versions.json"  # the versions that ran here, newest last: [{"commit": ..., "schema": ...}]


def git(*args) -> str | None:
    """The answer of a git command, or None if git is missing or refuses."""
    if not (program := shutil.which("git")):
        return None
    r = subprocess.run([program, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout.strip() if r.returncode == 0 else None


def schema() -> str:
    r = subprocess.run([str(PY), "-m", "app.manage", "schema"], cwd=BACKEND, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def versions() -> list[dict]:
    try:
        return json.loads(VERSIONS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def remember(commit: str | None, database: str):
    found = versions()
    if commit and database and (not found or found[-1]["commit"] != commit):
        VERSIONS.parent.mkdir(exist_ok=True)
        VERSIONS.write_text(json.dumps([*found, {"commit": commit, "schema": database}][-20:], indent=1), encoding="utf-8")


def remember_older():
    """On the first start after `git pull` from a version that kept no list, git still knows which version that was."""
    if not versions() and (older := git("rev-parse", "ORIG_HEAD")) and older != git("rev-parse", "HEAD") \
            and git("merge-base", "--is-ancestor", older, "HEAD") is not None:
        remember(older, schema())


def update(rest: list[str]):
    before = git("rev-parse", "HEAD")
    if not before:
        stop("This folder was not made with git, so it cannot be updated this way. See docs/OPERATIONS.md.")
    print("Looking for a newer version.")
    if git("pull", "--ff-only") is None:
        stop("The new version could not be fetched, and nothing was changed. Check the internet connection. "
             "If you changed files yourself, run `git status` to see them.")
    after = git("rev-parse", "HEAD")
    print("You already have the newest version." if after == before else "Updated. What changed is in CHANGELOG.md.")
    # From here on the new version's own start.py must run.
    command = [sys.executable, str(ROOT / "start.py"), *rest]
    if not WINDOWS:
        os.execv(sys.executable, command)
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C is for the app, which then closes by itself
    sys.exit(subprocess.run(command).returncode)


def undo_update():
    here = git("rev-parse", "HEAD")
    target = next((v for v in reversed(versions()) if v["commit"] != here), None)
    if not here or not target:
        stop("There is no earlier version to go back to on this computer.")
    own = set((git("diff", "--name-only", "HEAD") or "").splitlines()) & set((git("diff", "--name-only", "HEAD", target["commit"]) or "").splitlines())
    if own:
        stop(f"You changed these files yourself, so going back would lose your changes: {', '.join(sorted(own))}")
    print("Going back to the version before. Your records are copied first.")
    run(PY, "-m", "app.manage", "downgrade", target["schema"])
    if git("reset", "--keep", target["commit"]) is None:
        run(PY, "-m", "app.manage", "migrate")
        stop("The version before could not be restored, so nothing was changed.")
    VERSIONS.write_text(json.dumps([v for v in versions() if v["commit"] != here], indent=1), encoding="utf-8")
    print("Done. Start it with: python start.py\nTo get the newest version again later: git pull")


# Cloudflare's own program for a temporary https address. The version is fixed and the download is checked against these sums.
TUNNEL = "https://github.com/cloudflare/cloudflared/releases/download/2026.12.2/"
TUNNEL_FILES = {
    ("Windows", "amd64"): ("cloudflared-windows-amd64.exe", "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264"),
    ("Darwin", "amd64"): ("cloudflared-darwin-amd64.tgz", "f64432dc7b116f78f70853900cc2bb2fd8bc2d9b38acd704b23dcdce2cacfa97"),
    ("Darwin", "arm64"): ("cloudflared-darwin-arm64.tgz", "9a01239dc2fbdb1af4b7ea7230db612069ae2e6a2ca4466ee70e18b04b7156e3"),
    ("Linux", "amd64"): ("cloudflared-linux-amd64", "758796d8fdea3c095a6899865e50a7a80b99d12d63a6e0e881ac14dcb1da51c2"),
    ("Linux", "arm64"): ("cloudflared-linux-arm64", "4dcab96c353485a9b7f3919c2762f2875560553469460c821a696b6f16e2d947"),
}


def tunnel_program() -> Path:
    system, machine = platform.system(), platform.machine().lower()
    # Windows on ARM runs the ordinary Windows program.
    chip = "arm64" if machine in ("arm64", "aarch64") and system != "Windows" else "amd64"
    if (system, chip) not in TUNNEL_FILES:
        stop("Sharing over the internet is not available on this computer.")
    name, digest = TUNNEL_FILES[system, chip]
    folder = ROOT / ".tools"
    folder.mkdir(exist_ok=True)
    file = folder / name
    if not file.exists() or hashlib.sha256(file.read_bytes()).hexdigest() != digest:
        print("Downloading Cloudflare's sharing program (about 55 MB, once).")
        try:
            with urllib.request.urlopen(TUNNEL + name, timeout=120) as r:
                data = r.read()
        except OSError as e:
            stop(f"The download failed ({e}). Check your internet connection and try again.")
        if hashlib.sha256(data).hexdigest() != digest:
            stop("The downloaded file is not the one expected, so it was not used. Try again.")
        file.write_bytes(data)
    if name.endswith(".tgz"):
        with tarfile.open(file) as t:
            (folder / "cloudflared").write_bytes(t.extractfile("cloudflared").read())
        file = folder / "cloudflared"
    file.chmod(0o755)
    return file


def note_sign_in(line: str):
    """Keeps only the time and result of Cloudflare's email check. The rest of its log can hold addresses, so it is never stored."""
    found = re.search(r"authOutcome=(\w+)", re.sub(r"\x1b\[\d*m", "", line))
    if found and found[1] != "session_valid":
        try:
            with (ROOT / ".tools" / "sharing.log").open("a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {found[1]}\n")
        except OSError:
            pass  # a full disk must not stop the sharing


def open_tunnel(emails: list[str], group: dict) -> tuple[subprocess.Popen, str, threading.Event]:
    """Starts the tunnel and returns its address, and an event for when it is connected. Cloudflare admits only these emails, after a code sent to them.
    With no emails, everything is let through and frontend/proxy.ts asks for the key of a private link."""
    program = tunnel_program()
    config = ROOT / ".tools" / "tunnel.yml"
    config.write_text("# Left empty on purpose, so that other Cloudflare settings on this computer are not used.\n")
    allowed = [part for e in emails for part in ("--allowed-mail", e)]
    process = subprocess.Popen([program, "--config", config, "--no-autoupdate", "tunnel", "--loglevel", "debug", "--url", "http://127.0.0.1:3000", *allowed],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **group)
    lines, address, ready, connected = [], [], threading.Event(), threading.Event()

    def read():
        for line in process.stdout:  # keeps reading for as long as it runs, or the program would stall
            if "Registered tunnel connection" in line:
                connected.set()
            if address:
                note_sign_in(line)
                continue
            lines.append(line.strip())
            if found := re.search(r"https://(?!api\.|login\.)[a-z0-9-]+\.trycloudflare\.com", line):
                address.append(found.group(0))
                ready.set()
        ready.set()

    threading.Thread(target=read, daemon=True).start()
    ready.wait(60)
    if not address:
        end(process)
        stop("The internet address could not be opened. Nothing is shared.\n" + "\n".join(lines[-3:]))
    return process, address[0], connected


# Cloudflare's own name servers for these addresses. Asking them directly shows the moment a new address is published. Asking the
# usual way too early makes this computer, or the internet provider, remember "does not exist" for a while.
NAME_SERVERS = ("kevin.ns.cloudflare.com", "marjory.ns.cloudflare.com")


def ask_name_server(server: str, host: str, port: int = 53) -> list[str] | None:
    """The IPv4 addresses of a name. Empty: it does not exist yet. None: no usable reply, for example because the network blocks this."""
    number = secrets.token_bytes(2)
    question = b"".join(bytes([len(part)]) + part.encode() for part in host.split(".")) + b"\0\0\1\0\1"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(4)
            s.connect((socket.gethostbyname(server), port))
            s.send(number + b"\0\0\0\1\0\0\0\0\0\0" + question)
            r = s.recv(2048)
        if r[:2] != number or not r[2] & 0x04 or r[3] & 15 not in (0, 3):  # only the word of the server in charge counts
            return None
        found, at = [], 12 + len(question)
        for _ in range(int.from_bytes(r[6:8], "big")):
            while r[at] and r[at] < 192:
                at += r[at] + 1
            at += 2 if r[at] else 1
            kind, size = int.from_bytes(r[at:at + 2], "big"), int.from_bytes(r[at + 8:at + 10], "big")
            at += 10
            if kind == 1:
                found.append(socket.inet_ntoa(r[at:at + size]))
            at += size
        return found
    except (OSError, IndexError):
        return None


def ask_google(host: str) -> list[str] | None:
    try:
        with urllib.request.urlopen(f"https://dns.google/resolve?name={host}&type=A", timeout=8) as r:
            return [a["data"] for a in json.load(r).get("Answer", []) if a["type"] == 1]
    except (OSError, ValueError):
        return None


def answers(host: str, ip: str) -> bool:
    """The address leads to this app. Any reply below 500 will do, because a visitor without a link is refused."""
    try:
        with socket.create_connection((ip, 443), timeout=10) as plain, ssl.create_default_context().wrap_socket(plain, server_hostname=host) as s:
            s.sendall(f"GET /login HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
            return re.match(rb"HTTP/\S+ [1-4]", s.recv(64)) is not None
    except ssl.SSLError:
        return True  # some virus scanners sit in between, so this cannot be checked here
    except OSError:
        return False


OFFLINE = """
This network does not let the sharing program connect to Cloudflare. It needs port 7844, which some offices, hospitals and
Wi-Fi networks block. Connect this computer to a phone hotspot. The program tries again by itself, so leave this window open."""


def wait_until_reachable(address: str, connected: threading.Event, alive, minutes: float = 40, pause: float = 5) -> str:
    """Waits until people elsewhere can open the address: open | offline | unpublished | unknown | stopped."""
    host, start, told, asked, result = address.removeprefix("https://"), time.monotonic(), set(), -1e9, "offline"

    def tell(key: str, text: str):
        if key not in told:
            told.add(key)
            print(text, flush=True)

    while (waited := time.monotonic() - start) < minutes * 60:
        if not alive():
            return "stopped"
        if not connected.is_set():
            if waited > 60:
                tell("offline", OFFLINE)
        else:
            tell("wait", "\nThe link is made. Waiting until Cloudflare publishes it. This often takes a minute, and sometimes up to 30 minutes.\n"
                         "Please do not restart: that makes a new link and the waiting starts again. You can already use the app on this computer.")
            found = next((a for n in NAME_SERVERS if (a := ask_name_server(n, host)) is not None), None)
            if found is None and waited > 90 and time.monotonic() - asked > 120:
                asked, found = time.monotonic(), ask_google(host)
            result = "unknown" if found is None and result != "unpublished" else "unpublished"
            if found and answers(host, found[0]):
                return "open"
            if fives := int(waited // 300):
                tell(f"{fives}", f"Still waiting, {fives * 5} minutes so far.")
        time.sleep(pause)
    return result


NOT_REACHABLE = {
    "offline": "The links do not work, because this network blocks the connection to Cloudflare. Use a phone hotspot and start again.",
    "unpublished": "Cloudflare has still not published the links, so they do not work yet. Leave this window open and try them later, or start again for new ones.",
    "unknown": "This computer could not check whether the links work. Try one on a phone with mobile data before you send them.",
}


def known_here(address: str) -> bool:
    """Whether this computer's own name lookup finds the address."""
    if WINDOWS:
        subprocess.run(["ipconfig", "/flushdns"], capture_output=True)
    try:
        return bool(socket.getaddrinfo(address.removeprefix("https://"), 443))
    except OSError:
        return False


def closed_to_strangers(address: str) -> bool:
    """Asks for a page and for data the way a visitor without a private link would. Both must be refused."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for path in ("/login", "/api/health"):
        try:
            opener.open(urllib.request.Request("http://127.0.0.1:3000" + path, headers={"Host": address.removeprefix("https://")}), timeout=30).close()
            return False
        except urllib.error.HTTPError as e:
            if e.code != 403:
                return False
    return True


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
    p.add_argument("--share", nargs="+", metavar="EMAIL")
    p.add_argument("--invite", nargs="+", metavar="NAME")
    p.add_argument("--update", action="store_true")
    p.add_argument("--undo-update", action="store_true")
    args = p.parse_args()
    emails = [e.strip().lower() for text in args.share or [] for e in text.split(",") if e.strip()]
    if args.share and not (emails and all(re.fullmatch(r"[^@\s*,]+@[a-z0-9-]+(\.[a-z0-9-]+)+", e) for e in emails)):
        stop("After --share, type the full email address of each person who may open the app, for example: --share doctor@example.com")
    if sum(map(bool, (args.share, args.invite, args.lan))) > 1:
        stop("Use only one of --share, --invite and --lan.")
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

    if args.undo_update:
        return undo_update()
    if args.update:
        return update([a for a in sys.argv[1:] if a != "--update"])
    setup(demo=not args.no_demo)
    env, host, address = dict(os.environ), "127.0.0.1", ""
    if args.lan:
        address, host = lan_address(), "0.0.0.0"
        env["DEV_ORIGINS"] = address
        os.environ["APP_URL"] = f"http://{address}:3000"  # links and the code for photos must open on the other device
    group = {} if WINDOWS else {"start_new_session": True}
    tunnel, api_env, mode = None, dict(os.environ), "dev"
    invites = {name.strip(): secrets.token_urlsafe(32) for name in args.invite or [] if name.strip()}
    if args.invite and not invites:
        stop('After --invite, type a name for each person, for example: --invite "Dr Rao" "Dr Khan"')
    env.pop("GPAI_INVITES", None)
    if invites:
        env["GPAI_INVITES"] = ",".join(invites.values())
    if args.share or invites:
        print("Preparing the shared version. This takes about a minute.")
        run(node, "node_modules/next/dist/bin/next", "build", cwd=FRONTEND)
        tunnel, address, connected = open_tunnel(emails, group)
        api_env["APP_URL"], mode = address, "start"  # invitation links must open for the person elsewhere
    api = subprocess.Popen([PY, "-m", "uvicorn", "app.main:app", "--port", "8000", "--log-level", "warning"], cwd=BACKEND, env=api_env, **group)
    web = subprocess.Popen([node, "node_modules/next/dist/bin/next", mode, "-H", host, "-p", "3000"], cwd=FRONTEND, env=env, **group)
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
            if invites and not closed_to_strangers(address):
                print("\nThe app would be open to strangers, so it was not shared. Please report this.")
                return  # the lines under `finally` close everything
            print("\nGP-AI is ready: http://localhost:3000")
            remember(git("rev-parse", "HEAD"), schema())
            if args.lan:
                print(f"On your phone or tablet: http://{address}:3000  (fictional patients only)")
            if not args.no_browser:
                webbrowser.open("http://localhost:3000")
            if tunnel:
                state = wait_until_reachable(address, connected, lambda: all(x.poll() is None for x in (api, web, tunnel)))
                if state == "stopped":
                    break
                if state != "open":
                    print("\n" + NOT_REACHABLE[state])
                elif not known_here(address):
                    print("\nThe links work, but this computer's internet provider does not find them yet. If a link does not open for you or for a doctor,\n"
                          "use mobile data, or choose Cloudflare under Secure DNS in the browser's privacy settings.")
                else:
                    print("\nThe links work now.")
            if args.share:
                print(f"""
Send this to {", ".join(emails)}:

  1. Open {address}
  2. Type your email address. Cloudflare emails you a code. Enter it.
  3. Choose "Register as a doctor". Use invented patients only.

Nobody with a different email address can get in. Keep this computer awake, online and this window open.
The link stops when you stop the app, and it is different each time.""")
            if invites:
                print("\nSend each person their own link, privately. Whoever has a link can open the app, so ask them not to pass it on.\n")
                for name, key in invites.items():
                    print(f"  {name}:\n  {address}/invite#{key}\n")
                print("They then choose \"Register as a doctor\". Use invented patients only.\n"
                      "Keep this computer awake, online and this window open. All links stop when you stop the app, and new ones are made each time.")
            print("Press Ctrl+C here to stop it.\n")
            break
        while api.poll() is None and web.poll() is None:
            time.sleep(1)
            if tunnel and tunnel.poll() is not None:
                print("\nThe internet link has closed. The app still works on this computer. Stop and start again for a new link.")
                tunnel = None
        print("One part of GP-AI stopped. The message above says why.")
    except KeyboardInterrupt:
        print("\nStopping GP-AI.")
    finally:
        for s in (signal.SIGINT, *closing):
            signal.signal(s, signal.SIG_IGN)  # a second Ctrl+C must not leave a server running
        if tunnel:
            end(tunnel)
        end(web)
        end(api)


if __name__ == "__main__":
    main()
