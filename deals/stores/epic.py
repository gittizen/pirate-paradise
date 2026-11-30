from __future__ import annotations

import json
from typing import Any

from deals.models import Deal
from deals.stores._http import get


def _slug(el: dict[str, Any]) -> str | None:
    mappings = ((el.get("catalogNs") or {}).get("mappings")) or []
    for mapping in mappings:
        if mapping.get("pageType") == "productHome" and mapping.get("pageSlug"):
            return str(mapping["pageSlug"])
    slug = el.get("productSlug") or el.get("urlSlug")
    if slug and str(slug).endswith("/home"):
        return str(slug)[: -len("/home")]
    return str(slug) if slug else None


def _free_offer(groups: list | None) -> dict | None:
    for group in groups or []:
        for offer in group.get("promotionalOffers") or []:
            setting = offer.get("discountSetting") or {}
            # Epic: discountPercentage 0 means you pay 0% of price = free
            if int(setting.get("discountPercentage") or -1) == 0:
                return offer
    return None


def fetch() -> list[Deal]:
    url = (
        "https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions"
        "?locale=cs-CZ&country=CZ&allowCountries=CZ"
    )
    data = json.loads(get(url))
    elements = (
        data.get("data", {})
        .get("Catalog", {})
        .get("searchStore", {})
        .get("elements", [])
    )
    deals: list[Deal] = []
    for el in elements:
        title = str(el.get("title") or "").strip()
        if not title or title == "Mystery Game":
            continue
        price = (el.get("price") or {}).get("totalPrice") or {}
        original = int(price.get("originalPrice") or 0)
        discount = int(price.get("discountPrice") or 0)
        fmt = price.get("fmtPrice") or {}
        currency = str(price.get("currencyCode") or "CZK").upper()
        slug = _slug(el)
        store_url = (
            f"https://store.epicgames.com/cs-CZ/p/{slug}"
            if slug
            else "https://store.epicgames.com/cs-CZ/free-games"
        )
        promos = el.get("promotions") or {}
        now_offer = _free_offer(promos.get("promotionalOffers"))
        next_offer = _free_offer(promos.get("upcomingPromotionalOffers"))

        if now_offer and original > 0 and discount == 0:
            deals.append(
                Deal(
                    store="epic",
                    title=title,
                    url=store_url,
                    currency=currency,
                    original_minor=original,
                    final_minor=0,
                    discount_percent=100,
                    timing="now",
                    start=(now_offer.get("startDate") or None),
                    end=(now_offer.get("endDate") or None),
                    original_label=str(fmt.get("originalPrice") or original).replace("\xa0", " "),
                    final_label="0",
                )
            )
        if next_offer:
            # Certain upcoming free — final will be 0
            start = next_offer.get("startDate") or next_offer.get("endDate") or ""
            end = next_offer.get("endDate") or None
            # Always keep a non-empty start string so filters/UI don't drop the row
            if not start:
                start = "soon"
            deals.append(
                Deal(
                    store="epic",
                    title=title,
                    url=store_url,
                    currency=currency or "CZK",
                    original_minor=original if original > 0 else 100,
                    final_minor=0,
                    discount_percent=100,
                    timing="upcoming",
                    start=str(start),
                    end=str(end) if end else None,
                    original_label=str(fmt.get("originalPrice") or original).replace("\xa0", " "),
                    final_label="0",
                )
            )
        elif original > 0 and discount < original and discount >= 0:
            # Active non-free promo on the same feed
            pct = int(round(100 * (1 - (discount / original)))) if original else 0
            if pct > 0:
                deals.append(
                    Deal(
                        store="epic",
                        title=title,
                        url=store_url,
                        currency=currency,
                        original_minor=original,
                        final_minor=discount,
                        discount_percent=pct,
                        timing="now",
                        original_label=str(fmt.get("originalPrice") or "").replace("\xa0", " "),
                        final_label=str(fmt.get("discountPrice") or discount).replace("\xa0", " "),
                    )
                )
    return deals


def search(query: str, limit: int = 30) -> list[Deal]:
    """Catalog search via CheapShark Epic store (full price + sales)."""
    from deals.stores.cheapshark import STORE_EPIC, search_store

    return search_store(STORE_EPIC, "epic", query, limit=limit)
