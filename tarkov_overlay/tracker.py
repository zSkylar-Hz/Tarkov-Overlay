"""Decide which recognized items are worth showing.

* Anything inside the LOOT AREA (the container / body panel Tarkov opens on the
  right side of the screen) is always shown.
* YOUR GEAR is never shown: anything in the equipment slots on the left (helmet,
  armor, dogtag, weapons, ...) and any worn-gear item (helmets, armor, rigs,
  backpacks, headsets, secure container) in your inventory.
* Other items in YOUR inventory (everything outside the loot area) are shown only if
  they are NEW, meaning they weren't there when the baseline was taken. The
  baseline is taken automatically on the first scan that sees your inventory,
  and again whenever you press the reset hotkey (F7), e.g. at the start of a raid.
* An item that only moved inside your inventory is not "new": if you have no
  more of that item than at the baseline, it counts as one you already had.
"""
from collections import Counter

# Things you wear / carry as equipment. In YOUR inventory these never get a price;
# in the container or body you're looting they still do (that's when you decide).
WORN_TYPES = {"armor", "helmet", "rig", "backpack", "headphones", "glasses", "armorPlate"}


def is_my_gear_type(item) -> bool:
    t = set(item.types or ())
    if t & WORN_TYPES:
        return True
    if "wearable" in t and not t & {"gun", "mods"}:   # face covers, armbands, melee (not NVGs/parts)
        return True
    return item.name.lower().startswith("secure container")


class Tracker:
    def __init__(self):
        self.baseline = None      # list of (item_id, cx, cy) in screen px, or None
        self.reset_requested = False

    def request_reset(self):
        self.reset_requested = True

    @staticmethod
    def in_area(rect, mon_w, mon_h, area):
        x, y, w, h = rect
        cx, cy = (x + w / 2) / mon_w, (y + h / 2) / mon_h
        x0, y0, x1, y1 = area
        return x0 <= cx <= x1 and y0 <= cy <= y1

    def filter(self, matches, mon_w, mon_h, settings, slot_px):
        loot, inv, tips = [], [], []
        for m in matches:
            if m.tile_rect is None:
                tips.append(m)
            elif self.in_area(m.tile_rect, mon_w, mon_h, settings.loot_area):
                loot.append(m)
            elif settings.hide_my_gear and (self.in_area(m.text_rect, mon_w, mon_h, settings.gear_area)
                                            or is_my_gear_type(m.item)):
                continue   # your equipped gear: never priced
            else:
                inv.append(m)

        if self.reset_requested or (self.baseline is None and len(inv) >= 3):
            self.baseline = [(m.item.id, *_centre(m.tile_rect)) for m in inv]
            self.reset_requested = False

        out = []
        if settings.show_loot_area:
            out += loot
        if settings.show_tooltips:
            out += tips
        if not settings.new_items_only:
            return out + inv
        if self.baseline is None:
            return out

        base_count = Counter(i for i, _, _ in self.baseline)
        now_count = Counter(m.item.id for m in inv)
        tol = slot_px * 0.5
        for m in inv:
            iid = m.item.id
            cx, cy = _centre(m.tile_rect)
            at_same_spot = any(b == iid and abs(bx - cx) < tol and abs(by - cy) < tol
                               for b, bx, by in self.baseline)
            if at_same_spot:
                continue
            if now_count[iid] <= base_count[iid]:
                continue  # just moved around, not new
            out.append(m)
        return out


def _centre(rect):
    x, y, w, h = rect
    return x + w / 2, y + h / 2
