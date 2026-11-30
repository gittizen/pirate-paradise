from __future__ import annotations

import json
from urllib.parse import quote

from deals.models import Deal
from deals.stores._http import get


def _deal_from_catalog_product(p: dict) -> Deal | None:
    title = str(p.get("title") or "").strip()
    if not title:
        return None
    price = p.get("price") or {}
    if not isinstance(price, dict):
        return None
    final_money = price.get("finalMoney") or {}
    base_money = price.get("baseMoney") or {}
    try:
        final = float(str(final_money.get("amount") or price.get("final") or "0").replace(",", ".").replace("\xa0", ""))
        base = float(str(base_money.get("amount") or price.get("base") or final).replace(",", ".").replace("\xa0", ""))
    except ValueError:
        return None
    # Strip currency text leftovers
    currency = str(
        final_money.get("currency") or base_money.get("currency") or "CZK"
    ).upper()
    if base <= 0 and final <= 0:
        return None
    if base <= 0:
        base = final
    disc = 0
    raw_disc = price.get("discount")
    if isinstance(raw_disc, str) and raw_disc.strip().startswith("-"):
        try:
            disc = abs(int(raw_disc.strip().replace("%", "").replace("-", "")))
        except ValueError:
            disc = 0
    elif final < base:
        disc = int(round(100 * (1 - final / base)))
    if final == 0 and base > 0:
        disc = 100
    slug = p.get("slug") or p.get("storeLink") or p.get("id")
    if isinstance(slug, str) and slug.startswith("http"):
        store_url = slug
    elif slug:
        store_url = f"https://www.gog.com/en/game/{slug}"
    else:
        store_url = "https://www.gog.com"
    product_type = str(p.get("productType") or p.get("type") or "game").casefold()
    kind = "game"
    parent_title = None
    if product_type in {"dlc", "pack", "expansion"}:
        kind = "dlc" if product_type != "pack" else "bundle"
        # GOG sometimes nests parent in developers/publishers only — use title heuristic later
        parent = p.get("parent") or p.get("baseProduct") or {}
        if isinstance(parent, dict):
            parent_title = str(parent.get("title") or parent.get("name") or "") or None
        elif isinstance(parent, str) and parent.strip():
            parent_title = parent.strip()
    return Deal(
        store="gog",
        title=title,
        url=store_url,
        currency=currency,
        original_minor=int(round(base * 100)),
        final_minor=int(round(final * 100)),
        discount_percent=disc,
        timing="now",
        original_label=f"{base:g} {currency}",
        final_label=f"{final:g} {currency}",
        kind=kind,
        parent_title=parent_title,
    )


def search(query: str, limit: int = 40, include_dlc: bool = False) -> list[Deal]:
    """GOG catalog search — full price + discounts."""
    q = (query or "").strip()
    if not q:
        return []
    product_type = "game,dlc,pack" if include_dlc else "game"
    url = (
        "https://catalog.gog.com/v1/catalog"
        f"?limit={limit}&query={quote(q)}&order=desc:score"
        f"&productType={product_type}&page=1&countryCode=CZ&locale=en-US&currencyCode=CZK"
    )
    data = json.loads(get(url, timeout=25))
    deals: list[Deal] = []
    seen: set[str] = set()
    for p in data.get("products") or []:
        deal = _deal_from_catalog_product(p)
        if deal is None or deal.key in seen:
            continue
        # If DLC has no parent, assume query title is the parent saga
        if deal.kind in {"dlc", "bundle"} and not deal.parent_title:
            deal.parent_title = q
        seen.add(deal.key)
        deals.append(deal)
        if len(deals) >= limit:
            break
    return deals


def fetch() -> list[Deal]:
    deals: list[Deal] = []
    for page in range(1, 4):
        url = (
            "https://embed.gog.com/games/ajax/filtered"
            f"?mediaType=game&sort=popularity&page={page}"
        )
        data = json.loads(get(url))
        products = data.get("products") or []
        if not products:
            break
        for p in products:
            title = str(p.get("title") or "").strip()
            if not title:
                continue
            price = p.get("price") or {}
            if not isinstance(price, dict):
                continue
            try:
                base = float(str(price.get("baseAmount") or "0").replace(",", "."))
                final = float(str(price.get("finalAmount") or price.get("amount") or "0").replace(",", "."))
            except ValueError:
                continue
            if base <= 0:
                continue
            disc = int(price.get("discountPercentage") or price.get("discount") or 0)
            is_free = bool(price.get("isFree")) or final == 0
            if is_free:
                disc = 100
                final = 0
            if disc <= 0 and not is_free:
                continue
            currency = str(price.get("currency") or "CZK").upper()
            orig_minor = int(round(base * 100))
            final_minor = int(round(final * 100))
            slug = p.get("slug") or p.get("url")
            if isinstance(slug, str) and slug.startswith("http"):
                store_url = slug
            elif slug:
                store_url = f"https://www.gog.com/en/game/{slug}"
            else:
                store_url = f"https://www.gog.com/en/game/{p.get('id')}"
            deals.append(
                Deal(
                    store="gog",
                    title=title,
                    url=store_url,
                    currency=currency,
                    original_minor=orig_minor,
                    final_minor=final_minor,
                    discount_percent=disc,
                    timing="now",
                    original_label=f"{base:g} {currency}",
                    final_label=f"{final:g} {currency}",
                )
            )
    return deals
