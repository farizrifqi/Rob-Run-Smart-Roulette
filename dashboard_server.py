"""Local spin dashboard for FeltPulse.

The browser UI stays the same page the Node app served. This module replaces
that Express process so one Python process, and one exe, can run the overlay
and the dashboard together. It only reads a CSV the user chose to save.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from suggestion_ledger import public_report
from budget_signal import load_bankroll, save_bankroll

DEFAULT_PORT = 3000
HOST = "127.0.0.1"

_NUMBER_HEADERS = ("number", "num", "result", "value", "winning_number")
_INDEX_HEADERS = ("spin_index", "index", "id", "spin")
_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def app_dir() -> str:
    """Folder next to the script or the frozen exe. Writable data lives here."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def bundle_dir() -> str:
    """Folder that holds bundled read-only files such as public/."""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", app_dir())
    return os.path.dirname(os.path.abspath(__file__))


def bankroll_path() -> str:
    return os.path.join(app_dir(), "data", "feltpulse_bankroll.json")


def csv_path() -> str:
    override = os.environ.get("FELTPULSE_CSV")
    if override:
        return override
    return os.path.join(app_dir(), "data", "feltpulse_spins.csv")


def public_dir() -> str:
    return os.path.join(bundle_dir(), "public")


def write_spins_csv(path: str, spins: list[int]) -> None:
    """Atomically replace a spin log. Callers decide whether a write is allowed."""
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    rows = ["spin_index,number"]
    for index, number in enumerate(spins, start=1):
        value = int(number)
        if not 0 <= value <= 36:
            raise ValueError("spin number out of range")
        rows.append(f"{index},{value}")
    payload = "\n".join(rows) + "\n"
    last_error = None
    for attempt in range(25):
        temporary = f"{path}.{os.getpid()}.{attempt}.tmp"
        try:
            with open(temporary, "w", newline="", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
            return
        except PermissionError as exc:
            last_error = exc
            time.sleep(0.05)
        finally:
            if os.path.exists(temporary):
                try:
                    os.remove(temporary)
                except OSError:
                    pass
    if last_error is not None:
        raise last_error


def reset_dashboard_storage(spins_path: str | None = None, bank_path: str | None = None) -> None:
    """Empty the dashboard spin log and zero the bankroll cursor. Does not change the stack."""
    write_spins_csv(spins_path or csv_path(), [])
    target = bank_path or bankroll_path()
    state = load_bankroll(target, spin_count=0)
    state["applied_through"] = 0
    state["recent"] = []
    save_bankroll(target, state)


def _cells(line: str) -> list[str]:
    cells = []
    for raw in line.replace("\t", ",").replace(";", ",").split(","):
        value = raw.strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        cells.append(value)
    return cells


def _js_isnan(value: str) -> bool:
    if value.strip() == "":
        return True
    try:
        float(value)
    except ValueError:
        return True
    return False


def parse_spins(text: str) -> list[int]:
    """Same column rules as the old Express /api/spins parser. Oldest to newest."""
    rows = [_cells(line) for line in text.splitlines() if line.strip()]
    if not rows or not rows[0]:
        return []
    head = [cell.lower() for cell in rows[0]]
    number_index = next((i for i, name in enumerate(head) if name in _NUMBER_HEADERS), -1)
    index_index = next((i for i, name in enumerate(head) if name in _INDEX_HEADERS), -1)
    start = 1
    if number_index < 0:
        start = 1 if any(_js_isnan(cell) for cell in rows[0]) else 0
        number_index = len(rows[start]) - 1 if start < len(rows) and rows[start] else 0
    parsed = []
    for offset, row in enumerate(rows[start:]):
        if number_index >= len(row) or row[number_index] == "":
            continue
        try:
            number = int(float(row[number_index]))
        except ValueError:
            continue
        if not 0 <= number <= 36:
            continue
        order = float(offset)
        if index_index >= 0 and index_index < len(row) and row[index_index] != "":
            try:
                order = float(row[index_index])
            except ValueError:
                order = float(offset)
        parsed.append((order, number))
    if index_index >= 0:
        parsed.sort(key=lambda item: item[0])
    return [number for _, number in parsed]


def spin_snapshot(path: str | None = None) -> dict:
    """Read the watched CSV. A missing file is an empty log, not an error."""
    target = path or csv_path()
    try:
        stat = os.stat(target)
    except OSError:
        return {"changed": True, "v": "0-0", "updated": None, "spins": []}
    version = f"{stat.st_mtime_ns}-{stat.st_size}"
    with open(target, "r", encoding="utf-8") as handle:
        spins = parse_spins(handle.read())
    updated = datetime.fromtimestamp(stat.st_mtime).isoformat()
    return {"changed": True, "v": version, "updated": updated, "spins": spins}


class Dashboard:
    def __init__(self, httpd: ThreadingHTTPServer, thread: threading.Thread, url: str):
        self.httpd = httpd
        self.thread = thread
        self.url = url
        self.port = httpd.server_address[1]

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/spins":
            self._spins(parse_qs(parsed.query))
            return
        if parsed.path == "/api/bankroll":
            self._send_json(200, load_bankroll(bankroll_path()))
            return
        if parsed.path == "/api/sessions":
            from session_log import list_sessions
            self._send_json(200, {"sessions": list_sessions(os.path.join(app_dir(), "log", "sessions"))})
            return
        self._static(parsed.path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/session":
            self._save_session()
            return
        if parsed.path == "/api/clear":
            try:
                reset_dashboard_storage()
            except OSError:
                self._send_json(500, {"error": "could not clear"})
                return
            self._send_json(200, {"ok": True})
            return
        if parsed.path != "/api/bankroll":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "invalid json"})
            return
        if not isinstance(body, dict):
            self._send_json(400, {"error": "invalid json"})
            return
        spin_count = int(body.get("spin_count") or 0)
        state = load_bankroll(bankroll_path(), spin_count=spin_count)
        field = body.get("field")
        if field == "starting":
            state["starting"] = max(0, int(body.get("starting") or 0))
            state["remaining"] = state["starting"]
            state["applied_through"] = max(0, spin_count)
            state["recent"] = []
        elif field == "remaining":
            state["remaining"] = max(0, int(body.get("remaining") or 0))
            state["applied_through"] = max(0, spin_count)
            state["recent"] = []
        elif field == "strategy":
            choice = body.get("strategy")
            retired = {"line": "stack", "hedge": "shield", "reversion": "shield", "cold_sector": "shield"}
            if choice in retired:
                choice = retired[choice]
            if choice in ("auto", "stack", "shield", "skip"):
                state["strategy"] = choice
        elif field == "cap_percent":
            percent = int(body.get("cap_percent") or 10)
            if percent in (10, 20, 30, 50):
                state["cap_percent"] = percent
        else:
            self._send_json(400, {"error": "field required"})
            return
        save_bankroll(bankroll_path(), state)
        self._send_json(200, state)

    def _save_session(self) -> None:
        from datetime import datetime
        from session_log import save_session

        try:
            snapshot = spin_snapshot()
            report = public_report(snapshot["spins"], persist=False)
        except Exception:
            self._send_json(500, {"error": "could not read spins"})
            return
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        folder = os.path.join(app_dir(), "log", "sessions", stamp)
        save_session(folder, snapshot["spins"], report.get("suggestion"), report.get("recent") or [])
        self._send_json(200, {"name": stamp, "folder": folder})

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _spins(self, query: dict) -> None:
        try:
            snapshot = spin_snapshot()
        except OSError:
            self._send_json(500, {"error": "could not read spin file"})
            return
        reversed_order = query.get("rev", ["0"])[0] == "1"
        try:
            bstat = os.stat(bankroll_path())
            bver = f"{bstat.st_mtime_ns}-{bstat.st_size}"
        except OSError:
            bver = "0-0"
        version = snapshot["v"] + ":" + bver + (":rev" if reversed_order else "")
        asked = query.get("v", [""])[0]
        if asked and asked == version:
            self._send_json(200, {"changed": False, "v": version})
            return
        model_spins = list(reversed(snapshot["spins"])) if reversed_order else snapshot["spins"]
        try:
            snapshot["ledger"] = public_report(model_spins)
        except Exception:
            snapshot["ledger"] = {
                "ready": False,
                "reason": "suggestion ledger unavailable",
                "disclaimer": "Display only. No bet is placed.",
            }
        snapshot["v"] = version
        self._send_json(200, snapshot)

    def _static(self, url_path: str) -> None:
        root = os.path.abspath(public_dir())
        relative = unquote(url_path).lstrip("/") or "index.html"
        target = os.path.abspath(os.path.join(root, relative))
        if target != root and not target.startswith(root + os.sep):
            self.send_error(404)
            return
        if os.path.isdir(target):
            target = os.path.join(target, "index.html")
        if not os.path.isfile(target):
            self.send_error(404)
            return
        ext = os.path.splitext(target)[1].lower()
        content_type = _CONTENT_TYPES.get(ext, "application/octet-stream")
        with open(target, "rb") as handle:
            body = handle.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _safe_print(message: str) -> None:
    stream = getattr(sys, "stdout", None)
    if stream is None:
        return
    try:
        print(message, flush=True)
    except Exception:
        return


def start_dashboard(port: int | None = None, open_browser: bool | None = None) -> Dashboard:
    """Bind localhost and serve the dashboard. Does not write the spin file."""
    if open_browser is None:
        open_browser = os.environ.get("FELTPULSE_NO_BROWSER") != "1"
    if port is None and os.environ.get("FELTPULSE_PORT"):
        port = int(os.environ["FELTPULSE_PORT"])
    if port is None:
        port = DEFAULT_PORT

    httpd = None
    last_error = None
    candidates = [0] if port == 0 else range(port, port + 10)
    for candidate in candidates:
        try:
            httpd = ThreadingHTTPServer((HOST, candidate), _Handler)
            break
        except OSError as exc:
            last_error = exc
    if httpd is None:
        raise RuntimeError("dashboard port unavailable") from last_error

    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, name="feltpulse-dashboard", daemon=True)
    thread.start()
    bound = httpd.server_address[1]
    url = f"http://{HOST}:{bound}/"
    if os.environ.get("FELTPULSE_QUIET") != "1":
        _safe_print(f"Dashboard: {url}")
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    return Dashboard(httpd, thread, url)

