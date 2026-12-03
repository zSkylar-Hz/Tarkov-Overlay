"""Item / price / hideout / ammo data from tarkov.dev's JSON data service (json.tarkov.dev).

tarkov.dev moved its data off the old GraphQL API (api.tarkov.dev/graphql). The JSON
service serves one file per game mode (regular = PvP, pvp-season = seasonal), with names
stored as translation keys that are resolved from the matching *_en files.
"""
import json
import time
from dataclasses import dataclass, field

import requests

from .paths import app_dir

JSON_URL = "https://json.tarkov.dev"
MARKETS = {"regular": "Regular PvP", "pvp-season": "Seasonal"}

# Hideout requirements that are generic currency are not worth flagging.
CURRENCY_IDS = {
    "5449016a4bdc2d6f028b456f",  # roubles
    "5696686a4bdc2da3298b456a",  # dollars
    "569668774bdc2da2298b4568",  # euros
}


@dataclass
class Ammo:
    caliber: str
    damage: int
    pen: int
    armor_damage: int
    projectiles: int
    frag: float

    @property
    def caliber_name(self) -> str:
        # "Caliber556x45NATO" -> "556x45NATO"
        c = self.caliber or "?"
        return c[7:] if c.startswith("Caliber") else c


@dataclass
class Item:
    id: str
    name: str
    short: str
    width: int
    height: int
    flea_price: int          # after optional fee, 0 if not sellable on flea
    trader_price: int
    trader_name: str
    types: list
    ammo: Ammo | None = None
    hideout_need: int = 0    # total count needed across all hideout upgrades
    hideout_uses: list = field(default_factory=list)  # ["Lavatory 2", ...]

    @property
    def slots(self) -> int:
        return max(1, self.width * self.height)

    @property
    def best_price(self) -> int:
        return max(self.flea_price, self.trader_price)

    @property
    def best_where(self) -> str:
        if self.flea_price <= 0 and self.trader_price <= 0:
            return "-"
        return "Flea" if self.flea_price > self.trader_price else self.trader_name

    @property
    def per_slot(self) -> int:
        return self.best_price // self.slots

    @property
    def is_ammo(self) -> bool:
        return self.ammo is not None


class DataStore:
    def __init__(self):
        self.items: dict[str, Item] = {}
        self.loaded_at = 0.0
        self.source = ""

    def _cache_path(self, market):
        return app_dir() / f"cache_{market}.json"

    def load(self, settings, force=False) -> str:
        """Load prices for the chosen market from cache if fresh, else from tarkov.dev.
        Returns a status message for the panel."""
        market = settings.market if settings.market in MARKETS else "regular"
        label = MARKETS[market]
        cache = self._cache_path(market)
        raw = None
        if not force and cache.exists():
            try:
                blob = json.loads(cache.read_text(encoding="utf-8"))
                if time.time() - blob["fetched_at"] < settings.data_max_age_min * 60:
                    raw, self.loaded_at, self.source = blob["data"], blob["fetched_at"], "cache"
            except Exception:
                raw = None
        if raw is None:
            try:
                raw = fetch_market(market)
                self.loaded_at, self.source = time.time(), "tarkov.dev"
                cache.write_text(json.dumps({"fetched_at": self.loaded_at, "data": raw}), encoding="utf-8")
            except Exception as e:
                if cache.exists():  # old prices are better than none
                    blob = json.loads(cache.read_text(encoding="utf-8"))
                    raw, self.loaded_at, self.source = blob["data"], blob["fetched_at"], "OLD cache (tarkov.dev down)"
                else:
                    return f"Could not load {label} prices: {e}"
        self.items = build_items(raw, settings)
        age_min = (time.time() - self.loaded_at) / 60
        return f"{label} market: {len(self.items)} items from {self.source} ({age_min:.0f} min old)"


def _get_json(path):
    r = requests.get(f"{JSON_URL}/{path}", timeout=90,
                     headers={"User-Agent": "TarkovOverlay/0.3", "Accept-Encoding": "gzip"})
    r.raise_for_status()
    return r.json()["data"]


def fetch_market(market: str) -> dict:
    """Download one market and convert it to the compact shape build_items() reads."""
    items = _get_json(f"{market}/items")["items"]
    tr = _get_json(f"{market}/items_en")
    traders = _get_json(f"{market}/traders")
    trader_tr = _get_json(f"{market}/traders_en")
    hideout = _get_json(f"{market}/hideout")
    hideout_tr = _get_json(f"{market}/hideout_en")

    def t(table, key):
        return table.get(key, key) if isinstance(key, str) else key

    trader_names = {tid: t(trader_tr, tv.get("name")) for tid, tv in traders.items()}
    trader_slug = {tid: tv.get("normalizedName", "") for tid, tv in traders.items()}

    out_items = []
    for it in items.values():
        props = it.get("properties") or {}
        ammo = None
        if props.get("propertiesType") == "ItemPropertiesAmmo":
            ammo = {
                "__typename": "ItemPropertiesAmmo",
                "caliber": props.get("caliber"),
                "damage": props.get("damage", it.get("damage")),
                "penetrationPower": props.get("penetrationPower", it.get("penetrationPower")),
                "armorDamage": props.get("armorDamage", it.get("armorDamage")),
                "projectileCount": props.get("projectileCount", it.get("projectileCount")),
                "fragmentationChance": props.get("fragmentationChance", it.get("fragmentationChance")),
            }
        out_items.append({
            "id": it["id"],
            "name": t(tr, it.get("name")),
            "shortName": t(tr, it.get("shortName")),
            "width": it.get("width"), "height": it.get("height"),
            "avg24hPrice": it.get("avg24hPrice"), "lastLowPrice": it.get("lastLowPrice"),
            "types": it.get("types") or [],
            "sellFor": [{"priceRUB": s.get("priceRUB") or 0,
                         "vendor": {"name": trader_names.get(s.get("trader"), "?"),
                                    "normalizedName": trader_slug.get(s.get("trader"), "")}}
                        for s in it.get("sellToTrader") or []],
            "properties": ammo,
        })

    stations = hideout.values() if isinstance(hideout, dict) else hideout
    out_hideout = [{
        "name": t(hideout_tr, st.get("name")),
        "levels": [{"level": lv.get("level"),
                    "itemRequirements": [{"count": r.get("count"), "item": {"id": r.get("item")}}
                                         for r in lv.get("itemRequirements") or []]}
                   for lv in st.get("levels") or []],
    } for st in stations]
    return {"items": out_items, "hideoutStations": out_hideout}


def build_items(raw, settings) -> dict[str, Item]:
    fee = max(0.0, min(100.0, float(settings.flea_fee_pct))) / 100.0
    items: dict[str, Item] = {}
    for it in raw.get("items") or []:
        if not it or not it.get("shortName"):
            continue
        types = it.get("types") or []
        flea = 0
        if "noFlea" not in types and not getattr(settings, "no_flea", False):
            if settings.flea_price_source == "avg24h":
                flea = it.get("avg24hPrice") or it.get("lastLowPrice") or 0
            else:
                flea = it.get("lastLowPrice") or it.get("avg24hPrice") or 0
            flea = int(flea * (1 - fee))
        t_price, t_name = 0, "-"
        for s in it.get("sellFor") or []:
            v = s.get("vendor") or {}
            if v.get("normalizedName") == "flea-market":
                continue
            p = s.get("priceRUB") or 0
            if p > t_price:
                t_price, t_name = p, v.get("name", "?")
        ammo = None
        props = it.get("properties") or {}
        if props.get("__typename") == "ItemPropertiesAmmo":
            ammo = Ammo(
                caliber=props.get("caliber") or "",
                damage=props.get("damage") or 0,
                pen=props.get("penetrationPower") or 0,
                armor_damage=props.get("armorDamage") or 0,
                projectiles=props.get("projectileCount") or 1,
                frag=props.get("fragmentationChance") or 0.0,
            )
        items[it["id"]] = Item(
            id=it["id"], name=it["name"], short=it["shortName"],
            width=it.get("width") or 1, height=it.get("height") or 1,
            flea_price=flea, trader_price=t_price, trader_name=t_name,
            types=types, ammo=ammo,
        )
    for st in raw.get("hideoutStations") or []:
        for lvl in st.get("levels") or []:
            for req in lvl.get("itemRequirements") or []:
                iid = (req.get("item") or {}).get("id")
                if iid in items and iid not in CURRENCY_IDS:
                    items[iid].hideout_need += req.get("count") or 1
                    items[iid].hideout_uses.append(f"{st['name']} {lvl['level']}")
    return items


def fmt_rub(v: int) -> str:
    if v >= 1_000_000:
        return f"{v / 1_000_000:.1f}M"
    if v >= 10_000:
        return f"{v / 1000:.0f}k"
    if v >= 1000:
        return f"{v / 1000:.1f}k"
    return str(v)
