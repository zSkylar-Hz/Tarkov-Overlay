"""Decide which recognized items are worth showing.

* Anything in the LOOT AREA (the container / body panel Tarkov opens on the right
  side of the screen) is shown.
* YOUR GEAR is never shown: anything in the equipment slots on the left (helmet,
  armor, dogtag, weapons, ...) and any worn-gear item (helmets, armor, rigs,
  backpacks, headsets, secure container).
* Items in YOUR inventory are shown only if you LOOTED them: the item was seen in a
  container / body this raid and wasn't already in your inventory before that.
  Everything you brought into the raid is learned as "mine" the moment it's seen
  (also when you scroll your backpack into view later), so it never lights up.
* The "this raid" memory is cleared when you're back in your stash (out of raid) or
  when you press F7.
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


def key(m):
    """Identity of an item on screen: its short name (stable even when several items
    share it and the size measurement picks a different one between reads)."""
    return m.item.short.lower()


class Tracker:
    def __init__(self):
        self.reset()
        self.reset_requested = False

    def reset(self):
        self.mine = Counter()     # how many of each item you had before looting it
        self.looted = set()       # items seen in a container / body this raid
        self.baseline = self.mine  # (status display)

    def request_reset(self):
        self.reset_requested = True

    @staticmethod
    def in_area(rect, mon_w, mon_h, area):
        x, y, w, h = rect
        cx, cy = (x + w / 2) / mon_w, (y + h / 2) / mon_h
        x0, y0, x1, y1 = area
        return x0 <= cx <= x1 and y0 <= cy <= y1

    def split(self, matches, mon_w, mon_h, settings):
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
        return loot, inv, tips

    def filter(self, matches, mon_w, mon_h, settings, slot_px=None):
        if self.reset_requested:
            self.reset()
            self.reset_requested = False
        loot, inv, tips = self.split(matches, mon_w, mon_h, settings)

        count = Counter(key(m) for m in inv)
        for k, n in count.items():
            if k not in self.looted and n > self.mine[k]:
                self.mine[k] = n           # brought into the raid: yours
        for m in loot:
            self.looted.add(key(m))        # (after: what's already in your bag stays yours)

        out = []
        if settings.show_loot_area:
            out += loot
        if settings.show_tooltips:
            out += tips
        if not settings.new_items_only:
            return out + inv
        # Looted items: show as many of each as you have beyond what you already had.
        left = {k: n - self.mine[k] for k, n in count.items() if k in self.looted}
        for m in sorted(inv, key=lambda m: (m.tile_rect[1], m.tile_rect[0]), reverse=True):
            k = key(m)
            if left.get(k, 0) > 0:
                left[k] -= 1
                out.append(m)
        return out
