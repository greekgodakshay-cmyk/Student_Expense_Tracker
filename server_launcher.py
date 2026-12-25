"""Portable local launcher and safe stopper for Student Expense Tracker.

Used by START.bat and STOP.bat so startup and shutdown require no PowerShell,
no system Python, no administrator rights, and no internet connection.
"""

from __future__ import annotations

import ctypes
import json
import os
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
STATE_FILE = INSTANCE_DIR / "server.json"
DEFAULT_HOST = "127.0.0.1"
PREFERRED_PORT = 5050
PORT_FALLBACK_RANGE = range(5050, 5075)
APP_MARKER = "student_expense_tracker"


def _banner() -> None:
    print("========================================")
    print("     STUDENT EXPENSE TRACKER")
    print("========================================")
    print()


def _check_writable(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    probe = directory / f".write_test_{os.getpid()}"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except OSError as exc:
        raise RuntimeError(
            f"Folder is not writable: {directory}\n"
            "Extract the ZIP into a writable folder such as Documents, Desktop, or Downloads."
        ) from exc


def _read_state() -> dict | None:
    if not STATE_FILE.exists():
        return None
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError):
        return None
    return None


def _remove_state() -> None:
    try:
        if STATE_FILE.exists():
            STATE_FILE.unlink()
    except OSError:
        pass


def _probe_health(port: int, timeout: float = 1.5) -> dict | None:
    url = f"http://{DEFAULT_HOST}:{port}/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            payload = json.loads(resp.read().decode("utf-8"))
            if isinstance(payload, dict):
                return payload
    except (urllib.error.URLError, OSError, json.JSONDecodeError, ValueError):
        return None
    return None


def _is_port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex((DEFAULT_HOST, port)) == 0


def _get_process_image_path(pid: int) -> str | None:
    """Return full executable path for a Windows PID using kernel32, or None."""
    if os.name != "nt" or pid <= 0:
        return None
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return None
    try:
        buf_len = ctypes.c_ulong(1024)
        buf = ctypes.create_unicode_buffer(buf_len.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
            return buf.value
        return None
    finally:
        kernel32.CloseHandle(handle)


def _terminate_pid_windows(pid: int) -> bool:
    """Terminate a single verified Windows process PID."""
    PROCESS_TERMINATE = 0x0001
    SYNCHRONIZE = 0x00100000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_TERMINATE | SYNCHRONIZE, False, int(pid))
    if not handle:
        return False
    try:
        ok = bool(kernel32.TerminateProcess(handle, 0))
        if ok:
            kernel32.WaitForSingleObject(handle, 5000)
        return ok
    finally:
        kernel32.CloseHandle(handle)


def _pid_matches_project(state: dict) -> bool:
    pid = int(state.get("pid", 0) or 0)
    if pid <= 0:
        return False
    expected_exe = str((BASE_DIR / "runtime" / "python.exe").resolve())
    actual_exe = _get_process_image_path(pid)
    if not actual_exe:
        return False
    try:
        # Handles Windows 8.3 short paths (e.g., USER~1) vs long paths reliably.
        return os.path.samefile(actual_exe, expected_exe)
    except OSError:
        return os.path.normcase(os.path.abspath(actual_exe)) == os.path.normcase(expected_exe)


def _find_available_port() -> int:
    for port in PORT_FALLBACK_RANGE:
        if not _is_port_open(port):
            return port
    raise RuntimeError(
        "Could not find an available local port between 5050 and 5074.\n"
        "Please close unused local applications and try again."
    )


def _wait_until_ready(port: int, expected_token: str, timeout_sec: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        info = _probe_health(port, timeout=1.0)
        if info and info.get("app") == APP_MARKER and info.get("instance_token") == expected_token:
            return True
        time.sleep(0.25)
    return False


def stop_server() -> int:
    """Stop ONLY this project's verified server process."""
    print("Stopping Student Expense Tracker server...")
    state = _read_state()
    if not state:
        if _is_port_open(PREFERRED_PORT):
            health = _probe_health(PREFERRED_PORT)
            if health and health.get("app") == APP_MARKER:
                print("[INFO] Server state file missing; please close its terminal window with Ctrl+C.")
            else:
                print(
                    f"[INFO] Student Expense Tracker is not running. "
                    f"(Port {PREFERRED_PORT} is used by another application and was left untouched.)"
                )
        else:
            print("[INFO] Student Expense Tracker server is not running.")
        return 0

    pid = int(state.get("pid", 0) or 0)
    port = int(state.get("port", PREFERRED_PORT) or PREFERRED_PORT)
    token = str(state.get("token", ""))

    if not _pid_matches_project(state):
        _remove_state()
        print("[INFO] Student Expense Tracker server is already stopped (stale PID file cleaned).")
        return 0

    # Extra ownership verification via HTTP health endpoint when responsive
    health = _probe_health(port, timeout=1.2)
    if health and (health.get("app") != APP_MARKER or (token and health.get("instance_token") != token)):
        print("[WARN] Port owner did not match this instance token. Leaving process untouched for safety.")
        return 1

    stopped = _terminate_pid_windows(pid)
    if not stopped:
        print(f"[ERROR] Could not terminate server process PID {pid}.")
        return 1

    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if not _is_port_open(port):
            break
        time.sleep(0.2)

    _remove_state()
    if _is_port_open(port):
        print(f"[WARN] Port {port} still appears occupied after stopping PID {pid}.")
        return 1

    print(f"[OK] Stopped Student Expense Tracker server (PID {pid}, port {port}).")
    print("[OK] All database records in instance/expense_tracker.db were preserved.")
    return 0


def start_server() -> int:
    """Validate runtime, initialize DB, avoid duplicates, serve Flask, and open browser."""
    _banner()

    # 1. Verify runtime and required files
    required_files = ["app.py", "config.py", "database.py", "services.py", "schema.sql", "seed_demo.py"]
    missing = [name for name in required_files if not (BASE_DIR / name).exists()]
    if missing:
        print(f"[ERROR] Missing required project files: {', '.join(missing)}")
        return 1

    print(f"[OK] Portable Python runtime detected ({sys.version.split()[0]})")

    # 2. Verify Flask & dotenv dependencies
    try:
        import flask  # noqa: F401
        import dotenv  # noqa: F401
        import sqlite3  # noqa: F401
    except ImportError as exc:
        print(f"[ERROR] Bundled dependency missing: {exc}")
        return 1
    print("[OK] Flask dependencies verified")

    # 3. Verify folder is writable
    try:
        _check_writable(INSTANCE_DIR)
    except RuntimeError as exc:
        print(f"[ERROR] {exc}")
        return 1

    # 4. Prevent duplicate instances of this exact project
    existing = _read_state()
    if existing and _pid_matches_project(existing):
        ex_port = int(existing.get("port", PREFERRED_PORT) or PREFERRED_PORT)
        ex_token = str(existing.get("token", ""))
        health = _probe_health(ex_port, timeout=1.5)
        if health and health.get("app") == APP_MARKER and (not ex_token or health.get("instance_token") == ex_token):
            url = f"http://{DEFAULT_HOST}:{ex_port}"
            print(f"[INFO] Student Expense Tracker is already running at {url}")
            print(f"[OK] Opening existing instance in browser (PID {existing.get('pid')})")
            if os.environ.get("SET_NO_BROWSER", "0") != "1":
                webbrowser.open(url)
            return 0
    elif existing:
        _remove_state()

    # 5. Choose safe port (prefer 5050; fall back if occupied by an unrelated app)
    if _is_port_open(PREFERRED_PORT):
        other = _probe_health(PREFERRED_PORT, timeout=1.0)
        if other and other.get("app") == APP_MARKER:
            url = f"http://{DEFAULT_HOST}:{PREFERRED_PORT}"
            print(f"[INFO] Another Student Expense Tracker instance is running on {url}")
            if os.environ.get("SET_NO_BROWSER", "0") != "1":
                webbrowser.open(url)
            return 0
        port = _find_available_port()
        print(f"[INFO] Port {PREFERRED_PORT} is occupied by another application.")
        print(f"[INFO] Selected available port: {port}")
    else:
        port = PREFERRED_PORT

    # 6. Import app (initializes local secret key, SQLite schema, and one-time demo data)
    os.environ["PORT"] = str(port)
    from flask import jsonify
    from werkzeug.serving import make_server
    from app import create_app

    app = create_app()
    instance_token = secrets.token_hex(12)

    # Replace /health with token-aware version for strict instance ownership checks
    def _health_with_token():
        return jsonify({"app": APP_MARKER, "status": "ok", "instance_token": instance_token})

    app.view_functions["health"] = _health_with_token
    print("[OK] SQLite database initialized")

    # 7. Start WSGI server (strictly localhost, no debug, no reloader)
    try:
        httpd = make_server(DEFAULT_HOST, port, app, threaded=True)
    except OSError as exc:
        print(f"[ERROR] Failed to bind local server on {DEFAULT_HOST}:{port}: {exc}")
        return 1

    server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    server_thread.start()
    print("[OK] Local server started")

    # 8. Record state for STOP.bat and duplicate prevention
    url = f"http://{DEFAULT_HOST}:{port}"
    STATE_FILE.write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "port": port,
                "url": url,
                "token": instance_token,
                "app_dir": str(BASE_DIR),
                "python_exe": sys.executable,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # 9. Verify real HTTP readiness before announcing ready & opening browser
    if not _wait_until_ready(port, instance_token, timeout_sec=20.0):
        print(f"[ERROR] Server failed HTTP readiness check at {url}/health")
        httpd.shutdown()
        _remove_state()
        return 1

    print("[OK] Application ready")
    print()
    print("Opening browser:")
    print(url)
    print()
    print("Demo Login: demo@example.com / Demo@12345")
    print("Keep this window open while using the application.")
    print("Press Ctrl+C or double-click STOP.bat to stop safely.")
    print("========================================")

    if os.environ.get("SET_NO_BROWSER", "0") != "1":
        try:
            webbrowser.open(url)
        except Exception:
            print(f"[INFO] Open this URL manually in your browser: {url}")

    try:
        while server_thread.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping Student Expense Tracker...")
    finally:
        try:
            httpd.shutdown()
            httpd.server_close()
        except Exception:
            pass
        _remove_state()
        print("[OK] Server stopped cleanly.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--stop":
        raise SystemExit(stop_server())
    raise SystemExit(start_server())
