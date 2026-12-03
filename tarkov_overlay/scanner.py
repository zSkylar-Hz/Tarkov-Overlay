"""Background loop: capture screen -> OCR -> match -> emit results to the overlay."""
import time

import mss
from PIL import Image
from PyQt6.QtCore import QThread, pyqtSignal

from .matcher import Matcher
from .ocr import make_backend
from .tiles import EdgeMap, refine
from .tracker import Tracker
from .winutil import tarkov_focused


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

    def rebuild_matcher(self):
        self.matcher = Matcher(self.data.items)

    def _save_debug(self, img, lines, matches):
        from .paths import app_dir
        d = app_dir() / "debug"
        d.mkdir(exist_ok=True)
        img.save(d / "capture.png")
        with open(d / "ocr.txt", "w", encoding="utf-8") as f:
            f.write(f"backend={self._backend.name}\n\n# OCR lines (x,y,w,h)\n")
            for ln in lines:
                f.write(" | ".join(f"{w.text}@{w.x:.0f},{w.y:.0f},{w.w:.0f},{w.h:.0f}" for w in ln) + "\n")
            f.write("\n# Matches\n")
            for m in matches:
                f.write(f"{m.item.short!r:20} -> {m.item.name}  tile={m.tile_rect}\n")
        self.status.emit(f"Debug snapshot saved to {d}")

    def stop(self):
        self._running = False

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
                        self.results.emit([], (0, 0, 0, 0))
                        self.status.emit("Waiting for Tarkov window focus...")
                        self.msleep(500)
                        continue
                    mon_idx = s.monitor if 0 < s.monitor < len(sct.monitors) else 1
                    mon = sct.monitors[mon_idx]
                    shot = sct.grab(mon)
                    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                    lines = self._backend.recognize(img, s.ocr_upscale)
                    slot_px = s.slot_px_at_1080 * mon["height"] / 1080.0
                    top = mon["height"] * s.ignore_top_frac
                    lines = [[w for w in ln if w.y > top] for ln in lines]
                    all_matches = self.matcher.match([ln for ln in lines if ln], slot_px, fuzzy=s.fuzzy_match)
                    refine(all_matches, EdgeMap(img), slot_px)   # measure each item's real squares
                    matches = self.tracker.filter(all_matches, mon["width"], mon["height"], s, slot_px)
                    if self.debug_next:
                        self.debug_next = False
                        self._save_debug(img, lines, all_matches)
                    rect = (mon["left"], mon["top"], mon["width"], mon["height"])
                    self.results.emit(matches, rect)
                    ms = (time.perf_counter() - t0) * 1000
                    nwords = sum(len(l) for l in lines)
                    base = "no baseline yet" if self.tracker.baseline is None else f"baseline {len(self.tracker.baseline)}"
                    self.status.emit(f"Scan {ms:.0f} ms | {nwords} words | {len(all_matches)} seen, "
                                     f"{len(matches)} shown | {base}")
                except Exception as e:
                    self.status.emit(f"Scan error: {e}")
                    self._backend = None if "OCR" in str(e) else self._backend
                    self.msleep(2000)
                    continue
                elapsed = int((time.perf_counter() - t0) * 1000)
                self.msleep(max(50, s.scan_interval_ms - elapsed))
