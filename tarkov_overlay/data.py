"""Item / price / hideout / ammo data from the public tarkov.dev GraphQL API."""
import json
import time
from dataclasses import dataclass, field

import requests

from .paths import app_dir

API_URL = "https://api.tarkov.dev/graphql"

QUERY = """
query Overlay($mode: GameMode) {
  items(lang: en, gameMode: $mode) {
    id
    name
    shortName
    width
    height
    basePrice
    avg24hPrice
    lastLowPrice
    types
    sellFor {
      priceRUB
      vendor { name normalizedName }
    }
    properties {
      __typename
      ... on ItemPropertiesAmmo {
        caliber
        damage
        penetrationPower
        armorDamage
        projectileCount
        fragmentationChance
      }
    }
  }
  hideoutStations(lang: en, gameMode: $mode) {
    name
    levels {
      level
      itemRequirements {
        count
        item { id }
      }
    }
  }
}
"""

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
        self.mode = None  # tarkov.dev's name for the seasonal game mode, found at runtime

    def _cache_path(self):
        return app_dir() / "cache_seasonal.json"

    def load(self, settings, force=False) -> str:
        """Load SEASONAL prices from cache if fresh, else from the API. Returns a status message.
        Never falls back to regular PvP or PvE prices."""
        cache = self._cache_path()
        raw = None
        if not force and cache.exists():
            try:
                blob = json.loads(cache.read_text(encoding="utf-8"))
                age = time.time() - blob["fetched_at"]
                if age < settings.data_max_age_min * 60:
                    raw, self.loaded_at, self.source = blob["data"], blob["fetched_at"], "cache"
            except Exception:
                raw = None
        if raw is None:
            try:
                mode = self.mode or resolve_seasonal_mode()
                self.mode = mode
                raw = _post(QUERY, {"mode": mode})
                self.loaded_at, self.source = time.time(), "tarkov.dev"
                cache.write_text(json.dumps({"fetched_at": self.loaded_at, "mode": mode, "data": raw}),
                                 encoding="utf-8")
            except Exception as e:
                if cache.exists():  # stale seasonal cache is better than nothing
                    blob = json.loads(cache.read_text(encoding="utf-8"))
                    raw, self.loaded_at, self.source = blob["data"], blob["fetched_at"], "OLD cache (API down)"
                else:
                    return f"Could not load seasonal prices: {e}"
        self.items = build_items(raw, settings)
        age_min = (time.time() - self.loaded_at) / 60
        return f"Seasonal market: {len(self.items)} items from {self.source} ({age_min:.0f} min old)"


def _post(query, variables=None):
    r = requests.post(
        API_URL,
        json={"query": query, "variables": variables or {}},
        headers={"Content-Type": "application/json", "User-Agent": "TarkovOverlay/0.2"},
        timeout=60,
    )
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if not body.get("data"):
        errs = body.get("errors") or [f"HTTP {r.status_code}"]
        e = errs[0]
        raise RuntimeError(e.get("message") if isinstance(e, dict) else str(e))
    return body["data"]


def resolve_seasonal_mode() -> str:
    """Find the API's name for the seasonal market. Ask the schema first, then try likely names."""
    try:
        data = _post('{ __type(name: "GameMode") { enumValues { name } } }')
        names = [v["name"] for v in (data.get("__type") or {}).get("enumValues") or []]
        for n in names:
            if "season" in n.lower():
                return n
        if names:
            raise RuntimeError(f"tarkov.dev has no seasonal game mode (modes: {', '.join(names)})")
    except RuntimeError as e:
        if "no seasonal" in str(e):
            raise
    for guess in ("seasonal", "season"):
        try:
            if _post("query($m: GameMode) { items(gameMode: $m, limit: 1) { id } }", {"m": guess}).get("items"):
                return guess
        except Exception:
            pass
    raise RuntimeError("could not find the seasonal market on tarkov.dev")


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
