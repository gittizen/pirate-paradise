"""CheapShark helpers — used for Epic/Amazon catalog search by title."""
from __future__ import annotations

import json
from urllib.parse import quote

from deals.models import Deal
from deals.stores._http import get

# https://www.cheapshark.com/api/1.0/stores
STORE_EPIC = 25
STORE_AMAZON = 4


def search_store(store_id: int, store_name: str, query: str, limit: int = 30) -> list[Deal]:
    q = (query or "").strip()
    if not q:
        return []
    url = (
        "https://www.cheapshark.com/api/1.0/deals"
        f"?storeID={int(store_id)}&title={quote(q)}&pageSize={int(limit)}&onSale=0"
    )
    data = json.loads(get(url, timeout=25))
    if not isinstance(data, list):
        return []
    deals: list[Deal] = []
    seen: set[str] = set()
    for row in data:
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        try:
            sale = float(row.get("salePrice") or 0)
            retail = float(row.get("normalPrice") or sale or 0)
        except (TypeError, ValueError):
            continue
        if retail <= 0 and sale <= 0:
            continue
        if retail <= 0:
            retail = sale
        final_minor = int(round(sale * 100))
        orig_minor = int(round(retail * 100))
        disc = 0
        if sale < retail and retail > 0:
            disc = int(round(100 * (1 - sale / retail)))
        if final_minor == 0 and orig_minor > 0:
            disc = 100
        deal_id = row.get("dealID") or ""
        link = f"https://www.cheapshark.com/redirect?dealID={deal_id}" if deal_id else "https://store.epicgames.com/"
        deal = Deal(
            store=store_name,
            title=title,
            url=link,
            currency="USD",
            original_minor=orig_minor,
            final_minor=final_minor,
            discount_percent=disc,
            timing="now",
            original_label=f"{retail:.2f} USD",
            final_label=f"{sale:.2f} USD",
        )
        if deal.key in seen:
            continue
        seen.add(deal.key)
        deals.append(deal)
        if len(deals) >= limit:
            break
    return deals
