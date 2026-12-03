"""User settings + item tags, persisted as JSON in %APPDATA%/TarkovOverlay."""
import json
import threading
from dataclasses import dataclass, field, asdict

from .paths import app_dir

TAGS = ("green", "red")  # manual overrides; purple comes from the Needed list
TAG_COLORS = {
    "green": "#3ddc54",
    "purple": "#b45cff",
    "red": "#ff3b3b",
    None: "#9aa0a6",
    "vendor": "#f2f2ee",   # vendor-price mode: one plain outline for every item
}


@dataclass
class Settings:
    # data
    market: str = "pvp-season"          # "pvp-season" (Seasonal) or "regular" (PvP). No PvE.
    settings_version: int = 0           # bumped by one-time migrations in ConfigStore._load
    no_flea: bool = False               # seasonal "No Flea Market" modifier -> trader prices only
    flea_price_source: str = "lastLow"  # "lastLow" or "avg24h"
    flea_fee_pct: float = 0.0           # rough % to subtract from flea price
    data_max_age_min: int = 15

    # rules
    green_threshold: int = 15000        # green if value per slot >= this, red otherwise
    threshold_per_slot: bool = True
    show_untagged: bool = True          # show untagged ammo (gray)
    needed_items: list = field(default_factory=list)  # item ids from the Needed tab -> purple

    # scanning
    scan_enabled: bool = True
    scan_interval_ms: int = 250
    only_when_tarkov_focused: bool = True
    monitor: int = 0                    # mss monitor index (0 = auto: the screen Tarkov is on, 1 = primary)
    ocr_backend: str = "auto"           # auto (= rapidocr, then windows, tesseract) / rapidocr / windows / tesseract
    ocr_upscale: float = 1.0
    slot_px_at_1080: float = 63.0       # inventory slot size at 1080p, scaled by screen height
    fuzzy_match: bool = True
    ignore_top_frac: float = 0.05       # tab bar / FPS counter: never items, often false matches

    # what to show
    new_items_only: bool = True         # your inventory: only items that weren't there at the baseline
    show_loot_area: bool = True         # always show everything in the container / body you're looting
    show_tooltips: bool = True          # price next to hover tooltips / inspect windows
    # Loot (container) panel as fractions of the screen: x0, y0, x1, y1. Tarkov puts it on the right.
    loot_area: list = field(default_factory=lambda: [0.655, 0.07, 1.0, 0.97])
    vendor_only: bool = True             # label every item with its best VENDOR (trader) sell price
    show_in_stash: bool = False          # price everything in your stash (out of raid)
    hide_my_gear: bool = True           # never price the gear you brought in (helmet, armor, rig, backpack...)
    # Equipment-slot column on the left (earpiece ... sheath, dogtag, weapons): fractions x0, y0, x1, y1.
    gear_area: list = field(default_factory=lambda: [0.0, 0.05, 0.31, 0.92])

    # overlay
    overlay_visible: bool = True
    label_font_px: int = 11
    outline_px: int = 2
    hotkey_toggle_overlay: str = "<f8>"
    hotkey_toggle_scan: str = "<f9>"
    hotkey_show_panel: str = "<f10>"
    hotkey_reset_baseline: str = "<f7>"

    # tags: item id -> "green" | "purple" | "red"
    tags: dict = field(default_factory=dict)


class ConfigStore:
    def __init__(self):
        self.path = app_dir() / "settings.json"
        self._lock = threading.Lock()
        self.settings = self._load()

    def _load(self) -> Settings:
        s = Settings()
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                for k, v in raw.items():
                    if hasattr(s, k):
                        setattr(s, k, v)
            except Exception as e:  # corrupt file -> keep defaults
                print(f"[config] could not read settings: {e}")
        if s.settings_version < 8:
            # v8: simple mode - every item gets its vendor sell price.
            s.vendor_only, s.new_items_only, s.show_in_stash = True, False, True
        if s.settings_version < 7:
            # v7: find Tarkov's screen automatically.
            if s.monitor == 1:
                s.monitor = 0
        if s.settings_version < 6:
            # v6: green/red for everything at 15k per slot; purple = your Needed list (no hideout).
            s.green_threshold, s.threshold_per_slot, s.scan_interval_ms = 15000, True, 250
            for iid, tag in list(s.tags.items()):
                if tag == "purple" and iid not in s.needed_items:
                    s.needed_items.append(iid)
                if tag not in ("green", "red"):
                    del s.tags[iid]
        if s.settings_version < 5:
            # v5: new OCR engine (RapidOCR) reads best at native size.
            s.ocr_backend, s.ocr_upscale = "auto", 1.0
        if s.settings_version < 4:
            # One-time switch: you asked for the Seasonal market. After this, whatever
            # you pick in Settings -> Market is kept.
            s.market = "pvp-season"
        s.settings_version = 8
        return s

    def save(self):
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(self.settings), indent=2), encoding="utf-8")
            tmp.replace(self.path)

    # tag helpers
    def get_tag(self, item_id):
        return self.settings.tags.get(item_id)

    def set_tag(self, item_id, tag):
        if tag in TAGS:
            self.settings.tags[item_id] = tag
        else:
            self.settings.tags.pop(item_id, None)
