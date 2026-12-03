"""Flea market price website, served on this PC at http://localhost:8787

Started in the background by the launcher (at Windows login). Downloads the flea prices
from tarkov.dev (Seasonal market) every 3 minutes and serves the page:
  * a price search, and
  * "Items I need": your own list, saved in %APPDATA%\\TarkovOverlay\\needed.json.
Item pictures are downloaded once and kept in %APPDATA%\\TarkovOverlay\\icons.

Run by hand:  python website.py   (then open http://localhost:8787)
"""
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("APPDATA") or Path.home() / ".config") / "TarkovOverlay"
ICON_DIR = DATA_DIR / "icons"
PAGE = APP_DIR / "tarkov_overlay" / "web" / "index.html"
PORT = 8787
REFRESH_SEC = 3 * 60
JSON_URL = "https://json.tarkov.dev"
MARKET_NAMES = {"regular": "Regular PvP", "pvp-season": "Seasonal"}
HEADERS = {"User-Agent": "TarkovOverlay-web/1.0", "Accept-Encoding": "gzip"}
ID_RE = re.compile(r"^[0-9a-f]{24}$")
NEEDED_FILE = DATA_DIR / "needed.json"
_needed_lock = threading.Lock()


def read_needed():
    try:
        rows = json.loads(NEEDED_FILE.read_text(encoding="utf-8"))
        return [{"id": r["id"], "count": max(1, int(r.get("count", 1)))} for r in rows if ID_RE.match(r.get("id", ""))]
    except Exception:
        return []


def write_needed(rows):
    clean, seen = [], set()
    for r in rows:
        iid = str(r.get("id", ""))
        if ID_RE.match(iid) and iid not in seen:
            seen.add(iid)
            clean.append({"id": iid, "count": max(1, min(9999, int(r.get("count", 1))))})
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = NEEDED_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean), encoding="utf-8")
    tmp.replace(NEEDED_FILE)
    return clean


def market():
    return "pvp-season"     # Seasonal (current season); "regular" = normal PvP


class Prices:
    def __init__(self):
        self.lock = threading.Lock()
        self.payload = b'{"items": [], "error": "Loading prices..."}'
        self.icons = {}           # id -> icon url on tarkov.dev
        self._names = {}          # translations, refreshed hourly
        self._names_at = 0.0
        self._names_market = None
        self.last_error = ""

    def _get(self, path):
        r = requests.get(f"{JSON_URL}/{path}", headers=HEADERS, timeout=90)
        r.raise_for_status()
        return r.json()["data"]

    def refresh(self):
        m = market()
        if m != self._names_market or time.time() - self._names_at > 3600:
            self._names, self._names_at, self._names_market = self._get(f"{m}/items_en"), time.time(), m
        items = self._get(f"{m}/items")["items"]
        tr = self._names
        rows, icons = [], {}
        for it in items.values():
            types = it.get("types") or []
            if "preset" in types:
                continue          # pre-built guns: not real flea listings
            name = tr.get(it.get("name"), it.get("name"))
            short = tr.get(it.get("shortName"), it.get("shortName"))
            if not name or name == it.get("name"):
                continue
            icons[it["id"]] = it.get("iconLink") or it.get("gridImageLink") or ""
            rows.append([it["id"], name, short, it.get("lastLowPrice") or 0, it.get("avg24hPrice") or 0,
                         it.get("updated") or "", "noFlea" in types, it.get("link") or ""])
        now = time.time()
        body = json.dumps({"market": MARKET_NAMES[m], "fetched_at": now, "next_at": now + REFRESH_SEC,
                           "refresh_sec": REFRESH_SEC, "items": rows}, separators=(",", ":")).encode()
        with self.lock:
            self.payload, self.icons, self.last_error = body, icons, ""

    def loop(self):
        while True:
            try:
                self.refresh()
            except Exception as e:
                self.last_error = str(e)
                print("[web] refresh failed:", e)
                with self.lock:
                    if b'"error"' in self.payload:
                        self.payload = json.dumps({"items": [], "error": f"Could not load prices: {e}"}).encode()
                time.sleep(30)          # try again soon
                continue
            time.sleep(REFRESH_SEC)


PRICES = Prices()


def icon_bytes(item_id):
    f = ICON_DIR / f"{item_id}.webp"
    if f.exists():
        return f.read_bytes()
    url = PRICES.icons.get(item_id)
    if not url or not url.startswith("https://assets.tarkov.dev/"):
        return None
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
    except requests.RequestException:
        return None
    if r.status_code != 200:
        return None
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    f.write_bytes(r.content)
    return r.content


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype, cache="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        try:
            if path in ("/", "/index.html"):
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/items":
                with PRICES.lock:
                    body = PRICES.payload
                self._send(200, body, "application/json")
            elif path == "/api/needed":
                with _needed_lock:
                    body = json.dumps(read_needed()).encode()
                self._send(200, body, "application/json")
            elif path.startswith("/icon/"):
                iid = path[6:].removesuffix(".webp")
                data = icon_bytes(iid) if ID_RE.match(iid) else None
                if data is None:
                    self._send(404, b"", "text/plain")
                else:
                    self._send(200, data, "image/webp", cache="max-age=604800")
            else:
                self._send(404, b"not found", "text/plain")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self._send(500, str(e).encode(), "text/plain")
            except Exception:
                pass

    def do_POST(self):
        # Only the page itself can save: a JSON content type can't be sent by other
        # websites without a CORS check, which this server never approves.
        if self.path != "/api/needed" or not self.headers.get("Content-Type", "").startswith("application/json"):
            self._send(403, b"", "text/plain")
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            rows = json.loads(self.rfile.read(min(n, 1_000_000)) or b"[]")
            with _needed_lock:
                body = json.dumps(write_needed(rows if isinstance(rows, list) else [])).encode()
            self._send(200, body, "application/json")
        except Exception as e:
            self._send(400, str(e).encode(), "text/plain")

    def log_message(self, *args):
        pass   # quiet


def main():
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        print(f"[web] port {PORT} busy: the price website is already running")
        return
    threading.Thread(target=PRICES.loop, daemon=True).start()
    print(f"[web] Flea prices at http://localhost:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
