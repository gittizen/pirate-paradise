from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Deal:
    store: str
    title: str
    url: str
    currency: str
    original_minor: int  # smallest currency unit (haléře/cents), or major*100 when store uses major
    final_minor: int
    discount_percent: int
    timing: str = "now"  # now | upcoming
    start: str | None = None
    end: str | None = None
    original_label: str = ""
    final_label: str = ""
    matched_watch: bool = False
    kind: str = "game"  # game | dlc | bundle | other
    parent_title: str | None = None

    @property
    def is_free(self) -> bool:
        return self.final_minor == 0 and self.original_minor > 0 and self.discount_percent >= 100

    @property
    def key(self) -> str:
        parent = (self.parent_title or "").casefold()
        return f"{self.store.casefold()}|{self.kind}|{parent}|{self.title.casefold()}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


DEFAULT_CONFIG: dict[str, Any] = {
    "times_per_day": 1,
    "notify_hour": 8,
    "sources": {
        "steam": True,
        "epic": True,
        "gog": True,
        "rockstar": True,
        "ubisoft": False,
        "amazon": False,
        "battlenet": False,
    },
    "mode": "free_only",  # free_only | sale_filters
    "min_discount_pct": 0,
    "max_price": None,
    "price_currency": "CZK",
    "show_upcoming": False,
    "notify_free": True,
    "notify_upcoming": False,
    "notify_sale": False,
    "notify_watch": True,
    "notify_max_items": 4,
    "notify_show_store": True,
    "notify_show_price": True,
    "notify_show_discount": True,
    "notify_watch_sale_only": False,
    "notify_include_dlc": True,
    "watch_include_dlc": True,
    "sort": "free_then_discount",  # free_then_discount | discount | price | start
    "watchlist": [],  # [{title, min_discount_pct?, max_price?, price_currency?}]
}
