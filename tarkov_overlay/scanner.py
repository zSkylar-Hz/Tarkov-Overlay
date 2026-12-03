"""Background loop: capture screen -> OCR -> match -> emit results to the overlay.

Built to be fast and light on the game:
  * Does nothing unless Tarkov's inventory screen is open (a ~25 ms check that reads
    the tab bar: OVERALL / GEAR / HEALTH / SKILLS ...).
  * Skips the gear column and the tab bar (never priced anyway).
  * Only re-reads the part of the screen that CHANGED since the last scan (e.g. the
    loot panel when you open a body), and keeps everything else it already knows.
"""
import re
import time

import mss
import numpy as np
from PIL import Image
from PyQt6.QtCore import QThread, pyqtSignal

from .matcher import Matcher
from .ocr import make_backend
from .tiles import EdgeMap, refine
from .tracker import Tracker
from .winutil import tarkov_focused

TAB_WORDS = ("overall", "gear", "health", "skil", "map", "tasks")
DIFF_SCALE = 8        # change detection runs on a 1/8-size copy of the screen
DIFF_LEVEL = 12       # brightness change (0-255) that counts as "changed"


class Scanner(QThread):
    results = pyqtSignal(list, tuple)   # list[Match], monitor rect (left, top, w, h)
    status = pyqtSignal(str)

    def __init__(self, store, data):
        super().__init__()
        self.store = store
        self.data = data
        self.matcher = Matcher(data.items)
        self._running = True
        self._backend = None
        self._backend_pref = None
        self.debug_next = False
        self.tracker = Tracker()
        self._reset_cache()

    def _reset_cache(self):
        self._known = []          # every Match currently on screen (screen coords)
        self._prev_small = None
        self._last_lines = []

    def rebuild_matcher(self):
        self.matcher = Matcher(self.data.items)
        self._reset_cache()       # prices changed: re-read everything

    def stop(self):
        self._running = False

    # ------------------------------------------------------------------ helpers
    def _inventory_open(self, img):
        """Read the tab bar (OVERALL GEAR HEALTH SKILLS ...). True if it's there."""
        W, H = img.size
        txt = self._backend.read_line(img.crop((0, int(H * 0.008), int(W * 0.33), int(H * 0.042))))
        if txt is None:
            return True   # backend can't do quick reads: always scan
        t = re.sub(r"[^a-z]", "", txt.lower())
        return sum(w in t for w in TAB_WORDS) >= 2

    def _changed_box(self, small, region, slot):
        """Screen box (x0, y0, x1, y1) that changed since the last scan, or None."""
        rx0, ry0, rx1, ry1 = region
        if self._prev_small is None or self._prev_small.shape != small.shape:
            return region
        diff = np.abs(small - self._prev_small) > DIFF_LEVEL
        y0c, y1c = int(ry0 // DIFF_SCALE), int(ry1 // DIFF_SCALE) + 1
        x0c, x1c = int(rx0 // DIFF_SCALE), int(rx1 // DIFF_SCALE) + 1
        sub = diff[y0c:y1c, x0c:x1c]
        ys, xs = np.nonzero(sub)
        if ys.size < 2:       # a single noisy pixel is not a change
            return None
        pad = slot * 1.2
        box = (max(rx0, (xs.min() + x0c) * DIFF_SCALE - pad), max(ry0, (ys.min() + y0c) * DIFF_SCALE - pad),
               min(rx1, (xs.max() + x0c + 1) * DIFF_SCALE + pad), min(ry1, (ys.max() + y0c + 1) * DIFF_SCALE + pad))
        area = (box[2] - box[0]) * (box[3] - box[1])
        if area > 0.6 * (rx1 - rx0) * (ry1 - ry0):
            return region     # most of the screen changed: just read all of it
        return tuple(int(v) for v in box)

    def _save_debug(self, img, lines, matches):
        from .paths import app_dir
        d = app_dir() / "debug"
        d.mkdir(exist_ok=True)
        img.save(d / "capture.png")
        with open(d / "ocr.txt", "w", encoding="utf-8") as f:
            f.write(f"backend={self._backend.name}\n\n# OCR lines (x,y,w,h) of the last read area\n")
            for ln in lines:
                f.write(" | ".join(f"{w.text}@{w.x:.0f},{w.y:.0f},{w.w:.0f},{w.h:.0f}" for w in ln) + "\n")
            f.write("\n# Matches on screen\n")
            for m in matches:
                rng = f" range={m.price_range}" if m.price_range else ""
                f.write(f"{m.item.short!r:20} -> {m.item.name}  tile={m.tile_rect}{rng}\n")
        self.status.emit(f"Debug snapshot saved to {d}")

    def process_frame(self, img, s):
        """One scan of one screenshot. Returns the matches to draw, or None if the
        inventory is closed (overlay should be empty)."""
        t0 = time.perf_counter()
        W, H = img.size
        if not self._inventory_open(img):
            self._reset_cache()
            self.status.emit("Inventory closed - idle")
            return None
        slot_px = s.slot_px_at_1080 * H / 1080.0
        rx0 = int(W * s.gear_area[2]) if s.hide_my_gear else 0
        region = (rx0, int(H * s.ignore_top_frac), W, H)
        small = np.asarray(img.convert("L").reduce(DIFF_SCALE), dtype=np.int16)
        box = self._changed_box(small, region, slot_px)
        self._prev_small = small
        read_ms = 0
        if box is not None:
            t1 = time.perf_counter()
            bx0, by0 = box[0], box[1]
            lines = self._backend.recognize(img.crop(box), s.ocr_upscale)
            for ln in lines:
                for w in ln:
                    w.x += bx0
                    w.y += by0
            self._last_lines = lines
            new = self.matcher.match(lines, slot_px, fuzzy=s.fuzzy_match)
            refine(new, EdgeMap(img), slot_px)   # measure each item's real squares
            keep = [m for m in self._known if not _inside(m.text_rect, box)]
            self._known = keep + new
            read_ms = (time.perf_counter() - t1) * 1000
        matches = self.tracker.filter(self._known, W, H, s, slot_px)
        if self.debug_next:
            self.debug_next = False
            self._save_debug(img, self._last_lines, self._known)
        ms = (time.perf_counter() - t0) * 1000
        what = (f"read {'all' if box == region else 'changed area'} in {read_ms:.0f} ms"
                if box is not None else "no change")
        base = "no baseline yet" if self.tracker.baseline is None else f"baseline {len(self.tracker.baseline)}"
        self.status.emit(f"Scan {ms:.0f} ms ({what}) | {len(self._known)} seen, {len(matches)} shown | {base}")
        self.last_info = (what, read_ms, ms)
        return matches

    # ------------------------------------------------------------------ loop
    def run(self):
        with mss.mss() as sct:
            while self._running:
                s = self.store.settings
                t0 = time.perf_counter()
                try:
                    if self._backend is None or self._backend_pref != s.ocr_backend:
                        self._backend = make_backend(s.ocr_backend)
                        self._backend_pref = s.ocr_backend
                        self.status.emit(f"OCR backend: {self._backend.name}")
                    if not s.scan_enabled:
                        self.msleep(300)
                        continue
                    if s.only_when_tarkov_focused and not tarkov_focused():
                        self._reset_cache()
                        self.results.emit([], (0, 0, 0, 0))
                        self.status.emit("Waiting for Tarkov window focus...")
                        self.msleep(500)
                        continue
                    mon_idx = s.monitor if 0 < s.monitor < len(sct.monitors) else 1
                    mon = sct.monitors[mon_idx]
                    shot = sct.grab(mon)
                    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                    W, H = img.size
                    rect = (mon["left"], mon["top"], W, H)

                    matches = self.process_frame(img, s)
                    if matches is None:          # inventory closed: clear the overlay, idle
                        self.results.emit([], rect)
                        self.msleep(250)
                        continue
                    self.results.emit(matches, rect)
                except Exception as e:
                    self.status.emit(f"Scan error: {e}")
                    self._backend = None if "OCR" in str(e) else self._backend
                    self.msleep(2000)
                    continue
                elapsed = int((time.perf_counter() - t0) * 1000)
                self.msleep(max(30, s.scan_interval_ms - elapsed))


def _inside(rect, box):
    x, y, w, h = rect
    cx, cy = x + w / 2, y + h / 2
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]
