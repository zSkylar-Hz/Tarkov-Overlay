"""Background loop: capture screen -> OCR -> match -> emit results to the overlay.

Built to be fast and light on the game:
  * Does nothing unless Tarkov's inventory screen is open. The first time, it reads the
    tab bar (OVERALL / GEAR / HEALTH ...) to know; then it remembers what that tab bar
    looks like, so later checks are a ~2 ms picture comparison and labels vanish as
    soon as the inventory closes.
  * Reads the loot panel first and shows it right away, then your inventory.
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
from .winutil import tarkov_focused, tarkov_window_rect

TAB_WORDS = ("overall", "gear", "health", "skil", "map", "tasks")
DIFF_SCALE = 8        # change detection runs on a 1/8-size copy of the screen
DIFF_LEVEL = 12       # brightness change (0-255) that counts as "changed"
FP_SIZE = (160, 12)   # tab bar fingerprint size
FP_MATCH = 9          # mean brightness difference that still counts as "same tab bar"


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
        self._gate_prev = None
        self._tab_box = None      # where the tab bar was last found (if not the usual spot)
        self._fps = None          # learned tab bar fingerprints (per resolution)
        self._fps_res = None
        self._in_stash = False
        self._rect = (0, 0, 0, 0)
        self._reset_cache()

    def _reset_cache(self):
        self._known = []          # every Match currently on screen (screen coords)
        self._prev_small = None
        self._last_lines = []
        self._open_until = 0.0
        self._next_deep = 0.0
        self._next_items = 0.0
        self.gate_text = ""

    def rebuild_matcher(self):
        self.matcher = Matcher(self.data.items)
        self._reset_cache()       # prices changed: re-read everything

    def stop(self):
        self._running = False

    # ------------------------------------------------------------------ helpers
    def _inventory_open(self, img):
        """Is Tarkov's inventory/loot screen up? Tries, cheapest first:
          1. a quick read of the tab bar (OVERALL GEAR HEALTH SKILLS ...) at the usual spot,
             or where it was last found;
          2. now and then, a full text search of the top of the screen for the tab bar
             (other resolutions / UI layouts);
          3. now and then, a full read of the screen: 3+ known items = inventory.
        Remembers a positive answer for a moment so one bad read doesn't blank the overlay."""
        W, H = img.size
        now = time.monotonic()
        self.gate_text = ""
        fp = self._fingerprint(img)
        if self._fp_known(fp, (W, H)):
            self._open_until = now + 0.3
            return True
        crops = [self._tab_box] if self._tab_box else []
        crops.append((0, int(H * 0.008), int(W * 0.33), int(H * 0.042)))
        for box in crops:
            txt = self._backend.read_line(img.crop(box))
            if txt is None:
                return True   # backend can't do quick reads: always scan
            self.gate_text = txt.strip()
            if _tab_hits(txt) >= 2:
                self._learn(fp)
                self._open_until = now + 0.3
                return True
        if now < self._open_until and not self._fps:   # (a known tab bar gone = closed, right now)
            return True
        # The slower checks below only run while the picture is still: an open inventory
        # doesn't move, the raid view usually does - so they cost nothing while you play.
        small = np.asarray(img.convert("L").reduce(16), dtype=np.int16)
        prev, self._gate_prev = self._gate_prev, small
        if prev is None or prev.shape != small.shape or (np.abs(small - prev) > DIFF_LEVEL).mean() > 0.03:
            return False
        if now >= self._next_deep:
            self._next_deep = now + 2.0
            strip = img.crop((0, 0, W, int(H * 0.25)))   # very thin strips confuse text detection
            lines = self._backend.recognize(strip, 1.0)
            tab_words = [w for ln in lines for w in ln if _tab_hits(w.text) >= 1]
            if sum(_tab_hits(w.text) for w in tab_words) >= 2:
                x0 = min(w.x for w in tab_words); x1 = max(w.right for w in tab_words)
                y0 = min(w.y for w in tab_words); y1 = max(w.bottom for w in tab_words)
                pad = (y1 - y0) * 0.6
                self._tab_box = (max(0, int(x0 - pad)), max(0, int(y0 - pad)),
                                 min(W, int(x1 + pad)), min(H, int(y1 + pad)))
                self._learn(fp)
                self._open_until = now + 0.3
                return True
            self.gate_text = " ".join(w.text for ln in lines for w in ln)[:60] or self.gate_text
        if now >= self._next_items:
            self._next_items = now + 4.0
            # No tab bar found anywhere: is it an inventory anyway (items on screen)?
            if self._items_visible(img):
                self._learn(fp)               # from now on the quick picture check knows it
                self._open_until = now + 0.3
                return True
        return False

    # ---- tab bar fingerprints: "does the top-left look like the inventory's tab bar?"
    @staticmethod
    def _fingerprint(img):
        W, H = img.size
        g = img.crop((0, 0, int(W * 0.33), int(H * 0.05))).convert("L").resize(FP_SIZE, Image.Resampling.BOX)
        return np.asarray(g, dtype=np.int16)

    def _load_fps(self, res):
        if self._fps_res == res:
            return
        self._fps_res, self._fps = res, []
        try:
            from .paths import app_dir
            f = app_dir() / f"tabbar_{res[0]}x{res[1]}.npy"
            if f.exists():
                self._fps = list(np.load(f))
        except Exception:
            self._fps = []

    def _fp_known(self, fp, res):
        self._load_fps(res)
        if fp.std() < 6:
            return False   # flat / dark picture: not a tab bar
        return any(float(np.abs(fp - k).mean()) < FP_MATCH for k in self._fps)

    def _learn(self, fp):
        if self._fps is None or fp.std() < 6 or any(float(np.abs(fp - k).mean()) < FP_MATCH / 2 for k in self._fps):
            return
        self._fps = (self._fps + [fp])[-8:]    # e.g. a different tab highlighted
        try:
            from .paths import app_dir
            np.save(app_dir() / f"tabbar_{self._fps_res[0]}x{self._fps_res[1]}.npy", np.stack(self._fps))
        except Exception:
            pass

    def _items_visible(self, img):
        W, H = img.size
        s = self.store.settings
        slot_px = s.slot_px_at_1080 * H / 1080.0
        crop = img.crop((int(W * 0.33), int(H * 0.05), W, H))
        lines = self._backend.recognize(crop, s.ocr_upscale)
        found = [m for m in self.matcher.match(lines, slot_px, fuzzy=False) if not m.full_name]
        return len({m.item.short for m in found}) >= 3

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

    def _visible(self, W, H, s, slot_px):
        matches = self.tracker.filter(self._known, W, H, s, slot_px)
        if self._in_stash and not s.show_in_stash:
            return []
        return matches

    def _check_stash(self, lines, W, H, s):
        """The STASH panel means you're out of raid: start a fresh raid memory."""
        lx = W * s.loot_area[0]
        for ln in lines:
            for w in ln:
                if w.x >= lx and w.y < H * 0.2 and re.sub(r"[^a-z]", "", w.text.lower()) == "stash":
                    if not self._in_stash:
                        self.tracker.request_reset()
                    self._in_stash = True
                    return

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
        if img.convert("L").reduce(16).getextrema()[1] < 8:
            self._reset_cache()
            self.status.emit("Screen capture is black - set Tarkov to Borderless "
                             "(Settings > Graphics > Screen mode)")
            if self.debug_next:
                self.debug_next = False
                self._save_debug(img, [], [])
            return None
        if not self._inventory_open(img):
            # Keep what we know: if the inventory looks the same when it reopens, the
            # labels come back instantly and only what changed is read again.
            seen = f" | top of screen reads: '{self.gate_text[:50]}'" if self.gate_text else ""
            self.status.emit(f"Inventory closed - idle ({W}x{H}){seen}")
            if self.debug_next:
                self.debug_next = False
                self._save_debug(img, [], [])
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
            edges = None
            self._known = [m for m in self._known if not _inside(m.text_rect, box)]
            self._last_lines = []
            chunks = _split_loot_first(box, int(W * s.loot_area[0]), int(slot_px))
            for n, chunk in enumerate(chunks):
                bx0, by0 = chunk[0], chunk[1]
                lines = self._backend.recognize(img.crop(chunk), s.ocr_upscale)
                for ln in lines:
                    for w in ln:
                        w.x += bx0
                        w.y += by0
                self._last_lines += lines
                self._check_stash(lines, W, H, s)
                new = self.matcher.match(lines, slot_px, fuzzy=s.fuzzy_match)
                if edges is None:
                    edges = EdgeMap(img)
                refine(new, edges, slot_px)   # measure each item's real squares
                self._known = _dedupe(self._known + new, slot_px)
                if n < len(chunks) - 1 and new:   # show the loot panel while the rest is read
                    self.results.emit(self._visible(W, H, s, slot_px), self._rect)
            read_ms = (time.perf_counter() - t1) * 1000
        matches = self._visible(W, H, s, slot_px)
        if self.debug_next:
            self.debug_next = False
            self._save_debug(img, self._last_lines, self._known)
        ms = (time.perf_counter() - t0) * 1000
        what = (f"read {'all' if box == region else 'changed area'} in {read_ms:.0f} ms"
                if box is not None else "no change")
        base = ("stash (out of raid): hidden" if self._in_stash else
                f"yours: {sum(self.tracker.mine.values())}, looted: {len(self.tracker.looted)}")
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
                    mon = sct.monitors[_pick_monitor(sct.monitors, s.monitor)]
                    shot = sct.grab(mon)
                    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                    W, H = img.size
                    rect = (mon["left"], mon["top"], W, H)

                    self._rect = rect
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


def _tab_hits(text):
    t = re.sub(r"[^a-z]", "", (text or "").lower())
    return sum(w in t for w in TAB_WORDS)


def _pick_monitor(monitors, setting):
    """Monitor index to capture: the setting, or (0 = auto) the screen Tarkov's window is on."""
    if 0 < setting < len(monitors):
        return setting
    r = tarkov_window_rect()
    if r:
        cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        for i, m in enumerate(monitors[1:], start=1):
            if m["left"] <= cx < m["left"] + m["width"] and m["top"] <= cy < m["top"] + m["height"]:
                return i
    return 1


def _split_loot_first(box, loot_x, slot):
    """Read the loot panel (right side) first, then the rest; overlap by a slot so no
    item text is cut in half."""
    x0, y0, x1, y1 = box
    if not (x0 + slot < loot_x < x1 - slot):
        return [box]
    return [(max(x0, loot_x - slot), y0, x1, y1), (x0, y0, min(x1, loot_x + slot), y1)]


def _dedupe(matches, slot):
    """Drop the second copy of an item read twice (in the overlap of two chunks)."""
    out = []
    for m in matches:
        x, y, w, h = m.text_rect
        if any(o.item.short == m.item.short and abs(o.text_rect[0] - x) < slot * 0.3
               and abs(o.text_rect[1] - y) < slot * 0.3 for o in out):
            continue
        out.append(m)
    return out
