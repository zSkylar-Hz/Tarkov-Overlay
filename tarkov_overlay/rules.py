"""Decide which color an item gets and what its label says."""
from .data import Item, fmt_rub


def classify(item: Item, settings) -> str | None:
    """Return 'red' | 'purple' | 'green' | None. Manual tags always win."""
    manual = settings.tags.get(item.id)
    if manual == "plain":
        return None
    if manual:
        return manual
    if item.is_ammo:
        return None  # ammo is manual-only
    if settings.auto_purple_hideout and item.hideout_need > 0:
        return "purple"
    value = item.per_slot if settings.threshold_per_slot else item.best_price
    if settings.green_threshold > 0 and value >= settings.green_threshold:
        return "green"
    return None


def label(item: Item, settings) -> str:
    if item.is_ammo:
        a = item.ammo
        dmg = f"{a.damage}x{a.projectiles}" if a.projectiles > 1 else str(a.damage)
        return f"P{a.pen} D{dmg}"
    where = item.best_where
    where = "Flea" if where == "Flea" else where[:5]
    txt = f"{fmt_rub(item.best_price)} {where}"
    if item.slots > 1 and settings.threshold_per_slot:
        txt += f" ({fmt_rub(item.per_slot)}/s)"
    return txt
