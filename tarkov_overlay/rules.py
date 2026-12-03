"""Decide which color an item gets and what its label says.

  purple : on your Needed list (Needed tab)
  green  : value per slot >= your threshold  (or tagged green by you)
  red    : below the threshold               (or tagged red by you)
Ammo uses the Ammo tab: green / red as you tagged it, gray if untagged.
"""
from .data import Item, fmt_rub


def classify(item: Item, settings) -> str | None:
    """Return 'purple' | 'green' | 'red' | None (None = untagged ammo), or 'vendor'
    (vendor-price mode: same plain outline for everything)."""
    if getattr(settings, "vendor_only", False):
        return "vendor"
    if item.id in settings.needed_items:
        return "purple"
    manual = settings.tags.get(item.id)
    if manual in ("green", "red"):
        return manual
    if item.is_ammo:
        return None
    value = item.per_slot if settings.threshold_per_slot else item.best_price
    return "green" if value >= settings.green_threshold else "red"


def vendor_label(item: Item) -> str:
    if item.trader_price <= 0:
        txt = "no vendor"
    else:
        txt = f"{fmt_rub(item.trader_price)} {item.trader_name}"
    if item.is_ammo:
        a = item.ammo
        dmg = f"{a.damage}x{a.projectiles}" if a.projectiles > 1 else str(a.damage)
        txt += f" P{a.pen} D{dmg}"
    return txt


def label(item: Item, settings, price_range=None) -> str:
    if getattr(settings, "vendor_only", False):
        return vendor_label(item)
    if item.is_ammo:
        a = item.ammo
        dmg = f"{a.damage}x{a.projectiles}" if a.projectiles > 1 else str(a.damage)
        return f"P{a.pen} D{dmg}"
    where = item.best_where
    where = "Flea" if where == "Flea" else where[:5]
    if price_range:
        txt = f"{fmt_rub(price_range[0])}-{fmt_rub(price_range[1])} {where}"
    else:
        txt = f"{fmt_rub(item.best_price)} {where}"
    if item.slots > 1 and settings.threshold_per_slot and not price_range:
        txt += f" ({fmt_rub(item.per_slot)}/s)"
    if item.id in settings.needed_items:
        txt = "NEED " + txt
    return txt
