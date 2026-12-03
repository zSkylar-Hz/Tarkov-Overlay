"""Turn OCR words into known items + screen rectangles.

Tarkov draws each item's short name in the top-right corner of its tile, so a
matched short name gives us the tile's top-right corner; the item's width/height
(in slots) from tarkov.dev gives the rest of the rectangle. Hover tooltips and
the inspect window show the *full* name, which we also match (no tile then).
"""
import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz, process

from .data import Item
from .ocr import Word

_norm_re = re.compile(r"[^a-z0-9]+")

# UI words that should never be treated as items.
STOPWORDS = {
    "stash", "backpack", "tacticalrig", "pockets", "secure", "securedcontainer", "earpiece",
    "headwear", "facecover", "armband", "bodyarmor", "eyewear", "onsling", "holster", "onback",
    "scabbard", "search", "filter", "sort", "weight", "overall", "health", "skills", "trading",
    "hideout", "character", "messenger", "flea", "market", "traders", "handbook", "inventory",
    "loot", "x", "ok", "back", "next", "ready", "examine", "use", "discard", "fold", "unload",
    # tabs / slot labels / dogtag faction text seen on the real gear screen
    "map", "gear", "tasks", "achievements", "overall", "sling", "onsling", "onback", "dogtag",
    "usec", "bear", "spec", "pouch", "quickuse", "specialslots", "pmcbody", "scavbody",
    "eyewear", "sheath", "earpiece", "armband", "headwear", "pmc", "scav", "body",
}

MAX_SPAN = 4


def norm(s: str) -> str:
    return _norm_re.sub("", s.lower())


_LOOSE = str.maketrans({"i": "l", "1": "l", "0": "o"})


def loose(key: str) -> str:
    """Collapse characters OCR commonly confuses (l/i/1, o/0)."""
    return key.translate(_LOOSE)


@dataclass
class Match:
    item: Item
    ambiguous: bool
    text_rect: tuple       # x, y, w, h  (screen px of the monitor)
    tile_rect: tuple | None
    full_name: bool = False
    candidates: list = field(default_factory=list)  # every item sharing this short name
    price_range: tuple | None = None                # (low, high) when candidates differ in price


def _make(hit, text_rect, tile_rect, full_name=False):
    m = Match(hit[0], _ambiguous(hit), text_rect, tile_rect, full_name, candidates=list(hit))
    resolve(m)
    return m


def resolve(m: Match, measured=None, slot=None):
    """Pick the item to show among candidates sharing a short name. With a measured tile
    size, keep only candidates of that size; if prices still differ, show the range."""
    cands = m.candidates or [m.item]
    if m.item.is_ammo or (cands and cands[0].is_ammo):
        cands = [c for c in cands if c.is_ammo] or cands   # loose rounds, not ammo packs
    if measured and slot:
        mw, mh = round(measured[0] / slot), round(measured[1] / slot)
        exact = [c for c in cands if (c.width, c.height) == (mw, mh)]
        rotated = [c for c in cands if (c.height, c.width) == (mw, mh)]
        if exact or rotated:
            cands = exact or rotated   # normal orientation first, rotated only if nothing else fits
    priced = [c for c in cands if c.best_price > 0]
    if priced:
        cands = priced     # unsellable look-alikes (quest items...) don't count
    cands = sorted(cands, key=lambda c: c.best_price, reverse=True)
    m.item = cands[0]
    lo, hi = cands[-1].best_price, cands[0].best_price
    m.price_range = (lo, hi) if len(cands) > 1 and hi > lo * 1.1 else None
    m.ambiguous = len(cands) > 1 and m.price_range is None and len({c.name for c in cands}) > 1


def _ambiguous(hit):
    """Loose rounds share a short name with their ammo pack; that isn't a real ambiguity."""
    if hit[0].is_ammo:
        return sum(1 for i in hit if i.is_ammo) > 1
    return len(hit) > 1


class Matcher:
    def __init__(self, items: dict[str, Item]):
        self.short_idx: dict[str, list[Item]] = {}
        self.name_idx: dict[str, list[Item]] = {}
        for it in items.values():
            if "preset" in (it.types or ()):
                continue  # pre-built gun listings, never an item you find in raid
            k = norm(it.short)
            if len(k) >= 2 and k not in STOPWORDS:
                self.short_idx.setdefault(k, []).append(it)
            n = norm(it.name)
            if len(n) >= 6:
                self.name_idx.setdefault(n, []).append(it)
        for idx in (self.short_idx, self.name_idx):
            for lst in idx.values():
                # loose ammo rounds first (packs share their short name), then most valuable
                lst.sort(key=lambda i: (i.is_ammo, i.best_price), reverse=True)
        self.loose_idx: dict[str, list[Item]] = {}
        for k, lst in self.short_idx.items():
            self.loose_idx.setdefault(loose(k), []).extend(lst)
        self._fuzzy_keys = [k for k in self.short_idx if len(k) >= 5]

    def _lookup_short(self, key: str, fuzzy: bool):
        if key in STOPWORDS:
            return None
        hit = self.short_idx.get(key)
        if hit:
            return hit
        if len(key) >= 3:
            hit = self.loose_idx.get(loose(key))
            if hit:
                return hit
        if fuzzy and len(key) >= 5 and not key.isdigit():
            r = process.extractOne(key, self._fuzzy_keys, scorer=fuzz.ratio, score_cutoff=88)
            if r:
                return self.short_idx[r[0]]
        return None

    def match(self, lines: list[list[Word]], slot_px: float, fuzzy=True) -> list[Match]:
        out: list[Match] = []
        for line in lines:
            for cluster in _clusters(line):
                # 1) whole cluster == full item name (tooltip / inspect window)
                full = norm(" ".join(w.text for w in cluster))
                hit = self.name_idx.get(full)
                if hit and len(cluster) >= 2:
                    out.append(_make(hit, _union(cluster), None, full_name=True))
                    continue
                # 2) short names, longest span first
                i = 0
                while i < len(cluster):
                    matched = False
                    for span in range(min(MAX_SPAN, len(cluster) - i), 0, -1):
                        ws = cluster[i:i + span]
                        key = norm("".join(w.text for w in ws))
                        if len(key) < 2:
                            continue
                        hit = self._lookup_short(key, fuzzy and span == 1)
                        if hit:
                            tr = _union(ws)
                            out.append(_make(hit, tr, _tile(tr, hit[0], slot_px)))
                            i += span
                            matched = True
                            break
                    if not matched:
                        i += 1
        return out


def _clusters(line: list[Word]):
    """Split an OCR line where the horizontal gap is big (different item tiles)."""
    line = sorted(line, key=lambda w: w.x)
    if not line:
        return []
    groups, cur = [], [line[0]]
    for w in line[1:]:
        prev = cur[-1]
        gap = w.x - prev.right
        if gap > max(prev.h, w.h) * 1.2:
            groups.append(cur)
            cur = [w]
        else:
            cur.append(w)
    groups.append(cur)
    return groups


def _union(ws):
    x0 = min(w.x for w in ws)
    y0 = min(w.y for w in ws)
    x1 = max(w.right for w in ws)
    y1 = max(w.bottom for w in ws)
    return (x0, y0, x1 - x0, y1 - y0)


def _tile(text_rect, item: Item, slot: float):
    x, y, w, h = text_rect
    pad = slot * 0.05
    right = x + w + pad
    top = y - pad
    tw, th = item.width * slot, item.height * slot
    return (right - tw, top, tw, th)
