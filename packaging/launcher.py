"""Double-click launcher for Agent Essay Grader.

Used by both install routes:
  * the downloadable app (PyInstaller build, see packaging/essay-grader.spec), and
  * the start files in the source folder ("Start Essay Grader.command" / ".bat"),
    which run:  uv run python packaging/launcher.py

What it does, in order:
  1. Picks a stable folder for the teacher's work (essays, reports, progress.xlsx):
       macOS / Linux : ~/Documents/Agent Essay Grader
       Windows       : <Documents>\\Agent Essay Grader   (follows OneDrive redirection)
     Override with ESSAY_DATA_DIR.
  2. Picks a private place for the settings file (.env with the API key), outside Documents
     so it is never synced or shared together with the essays:
       macOS   : ~/Library/Application Support/Agent Essay Grader/.env
       Windows : %APPDATA%\\Agent Essay Grader\\.env
       Linux   : ~/.config/agent-essay-grader/.env
     Override with ESSAY_ENV_FILE.
  3. If the app is already running, just opens the browser on it and exits.
  4. Otherwise starts the server on this computer only (127.0.0.1), waits until it answers,
     and opens the browser: on /settings when the chosen AI provider has no key yet, else on /.

Environment variables it reads: ESSAY_DATA_DIR, ESSAY_ENV_FILE, PORT, NO_BROWSER.
Environment variables it sets for the app: ESSAY_DATA_DIR, ESSAY_ENV_FILE, NO_BROWSER=1.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

APP_NAME = "Agent Essay Grader"
FROZEN = getattr(sys, "frozen", False)
QUIET = os.environ.get("NO_BROWSER") == "1"  # read before we set NO_BROWSER=1 for the server below

# Source route: make the repo root importable (office_server.py, llm.py ... live there).
if not FROZEN:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# ---------------- folders ----------------
def _windows_documents() -> Path:
    """The real Documents folder on Windows (it may be redirected to OneDrive)."""
    try:
        import ctypes
        from ctypes import wintypes

        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        # CSIDL_PERSONAL = 5 (My Documents), SHGFP_TYPE_CURRENT = 0
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    except Exception:
        pass
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Documents"


def data_dir() -> Path:
    if os.environ.get("ESSAY_DATA_DIR"):
        return Path(os.environ["ESSAY_DATA_DIR"]).expanduser()
    docs = _windows_documents() if sys.platform == "win32" else Path.home() / "Documents"
    return docs / APP_NAME


def env_file() -> Path:
    if os.environ.get("ESSAY_ENV_FILE"):
        return Path(os.environ["ESSAY_ENV_FILE"]).expanduser()
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_NAME
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / APP_NAME
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "agent-essay-grader"
    return base / ".env"


def forget_other_keys() -> None:
    """Start clean: a key, sign-in or address that belongs to the program that started the app (an AI agent, a developer's
    shell) is never used for marking. Only what the teacher saves in Settings counts."""
    for k in list(os.environ):
        if k.startswith(("ANTHROPIC_", "OPENAI_", "GEMINI_", "GOOGLE_API", "MISTRAL_", "AZURE_OPENAI_")):
            del os.environ[k]


def load_env(path: Path) -> None:
    """Same rules as llm.load_env_file: KEY=value lines, the file wins over the shell. Values are never printed."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'").strip("“”‘’").strip()
        if v:
            os.environ[k] = v
            if k == "ANTHROPIC_API_KEY":
                os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)


# ---------------- port + browser ----------------
def _get(url: str, timeout: float = 1.0) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, r.read(200_000)
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception:
        return 0, b""


def is_our_app(port: int) -> bool:
    status, body = _get(f"http://127.0.0.1:{port}/api/info")
    if status != 200:
        return False
    try:
        info = json.loads(body)
    except ValueError:
        return False
    return isinstance(info, dict) and "demo" in info and "model" in info


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if sys.platform != "win32":  # same as uvicorn: a port left in TIME_WAIT after a restart is reusable
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def choose_port() -> tuple[int, bool]:
    """Return (port, already_running). Prefers PORT or 8000 so bookmarks keep working."""
    first = int(os.environ.get("PORT") or 8000)
    for port in range(first, first + 20):
        if is_our_app(port):
            return port, True
        if port_free(port):
            return port, False
    raise SystemExit(f"{APP_NAME}: no free port between {first} and {first + 19}. Restart the computer and try again.")


def start_page(port: int) -> str:
    """Settings while the app still needs a key. The app itself knows: it follows the chosen provider and demo mode."""
    base = f"http://localhost:{port}"
    status, body = _get(f"http://127.0.0.1:{port}/api/info")
    try:
        needs_setup = status == 200 and json.loads(body).get("needs_setup") is True
    except ValueError:
        needs_setup = False
    return base + ("/settings?first=1" if needs_setup else "/")


def open_browser(url: str) -> None:
    if QUIET:
        print(f"Open {url} in your browser.")
        return
    try:
        webbrowser.open(url)
    except Exception:
        pass
    print(f"\n  {APP_NAME} is running.\n  If the browser did not open, go to: {url}\n")


def open_when_ready(port: int) -> None:
    for _ in range(240):  # up to about 60 s: the first start of the app can be slow
        if is_our_app(port):
            open_browser(start_page(port))
            return
        time.sleep(0.25)
    print(f"{APP_NAME} did not answer after one minute. Look above for an error message.")


# ---------------- logging for the windowed app ----------------
def _redirect_output(log_dir: Path) -> None:
    """A double-clicked app has no terminal: keep messages in a log file next to the settings."""
    if not FROZEN or (sys.stdout is not None and sys.stdout.isatty()):
        return
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        f = open(log_dir / "app.log", "a", encoding="utf-8", buffering=1)
        f.write(f"\n--- start {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
        sys.stdout = sys.stderr = f
    except Exception:
        pass


def no_access(folder: Path) -> None:
    """The work folder cannot be written: say so where the teacher sees it, then stop."""
    msg = f"{APP_NAME} cannot write to the folder {folder}."
    if sys.platform == "darwin":
        msg += (" Open System Settings > Privacy & Security > Files and Folders, allow the Documents folder for "
                f"{APP_NAME if FROZEN else 'Terminal'}, then open the app again.")
    else:
        msg += " Check that the folder is not read-only, or ask your IT team."
    print(msg)
    if FROZEN and sys.platform == "darwin" and not QUIET:  # the Mac app has no window of its own
        import subprocess

        try:
            subprocess.run(["osascript", "-e", "on run argv", "-e", "display alert (item 1 of argv) message (item 2 of argv)",
                            "-e", "end run", APP_NAME, msg], check=False, timeout=600)
        except Exception:
            pass
    sys.exit(1)


# ---------------- main ----------------
def main() -> None:
    data = data_dir()
    envf = env_file()
    envf.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(envf.parent, 0o700)  # settings folder: only this user (no effect on Windows)
    except OSError:
        pass
    _redirect_output(envf.parent)  # first, so that every later problem is in app.log
    try:
        data.mkdir(parents=True, exist_ok=True)
        probe = data / f".write-test-{os.getpid()}"  # an existing folder can still be closed to the app
        probe.touch()
        probe.unlink()
    except OSError:
        no_access(data)

    os.environ["ESSAY_DATA_DIR"] = str(data)
    os.environ["ESSAY_ENV_FILE"] = str(envf)
    forget_other_keys()
    load_env(envf)  # works even if llm.py does not read ESSAY_ENV_FILE yet
    os.environ["NO_BROWSER"] = "1"  # the launcher opens the browser itself, on the right page

    port, running = choose_port()
    if running:
        open_browser(start_page(port))
        return
    os.environ["PORT"] = str(port)

    # Data folder: documents.DATA is a module constant. Set it before office_server imports it, so the
    # app writes to the user folder even if documents.py does not read ESSAY_DATA_DIR yet.
    import documents

    if Path(documents.DATA).resolve() != data.resolve():
        documents.DATA = data

    import office_server
    import uvicorn

    print(f"{APP_NAME}\n  Your work is saved in: {data}\n  Keep this window open while you mark. Close it to stop the app.")
    threading.Thread(target=open_when_ready, args=(port,), daemon=True).start()
    uvicorn.run(office_server.app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    if FROZEN:
        import multiprocessing

        multiprocessing.freeze_support()
    main()
