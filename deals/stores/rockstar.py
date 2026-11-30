from __future__ import annotations

import re

from deals.models import Deal
from deals.stores._http import get


def _parse_skus(include_full_price: bool = False) -> list[Deal]:
    try:
        html = get("https://store.rockstargames.com/view-all-games", timeout=35)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Rockstar fetch failed: {exc}") from exc
    m = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        html,
        re.S,
    )
    if not m:
        return []
    json_text = m.group(1)
    pattern = re.compile(
        r'\{\s*"itemId"\s*:\s*".*?"\s*,\s*"externalId"\s*:\s*"(?P<ext>[^"]*)"\s*,'
        r'\s*"productId"\s*:\s*"[^"]*"\s*,\s*"skuId"\s*:\s*"[^"]*"\s*,'
        r'\s*"itemTitle"\s*:\s*"(?P<title>[^"]*)".*?'
        r'"currency"\s*:\s*"(?P<currency>[^"]*)"\s*,'
        r'\s*"originalPrice"\s*:\s*(?P<original>[0-9.]+)\s*,'
        r'\s*"salePrice"\s*:\s*(?P<sale>[0-9.]+)\s*,'
        r'\s*"drm"\s*:\s*"(?P<drm>[^"]*)"',
        re.S,
    )
    deals: list[Deal] = []
    seen: set[str] = set()
    for sku in pattern.finditer(json_text):
        if sku.group("drm") != "Rockstar Games Launcher":
            continue
        original_n = float(sku.group("original"))
        sale_n = float(sku.group("sale"))
        if original_n <= 0:
            continue
        currency = (sku.group("currency") or "CZK").strip() or "CZK"
        title = re.sub(
            r"\s*(PC SKU.*|SKU \[.*|\[New Item.*|PC$)",
            "",
            sku.group("title"),
            flags=re.I,
        ).strip() or sku.group("ext") or "Rockstar hra"
        orig_minor = int(round(original_n * 100))
        sale_minor = int(round(sale_n * 100))
        if sale_minor > orig_minor:
            continue
        disc = int(round(100 * (1 - sale_n / original_n))) if sale_n < original_n else 0
        if sale_minor == 0:
            disc = 100
        if disc <= 0 and not include_full_price:
            continue
        deal = Deal(
            store="rockstar",
            title=title,
            url="https://store.rockstargames.com/view-all-games",
            currency=currency.upper(),
            original_minor=orig_minor,
            final_minor=sale_minor,
            discount_percent=disc,
            timing="now",
            original_label=f"{int(original_n) if original_n.is_integer() else original_n} {currency}",
            final_label=f"{int(sale_n) if sale_n.is_integer() else sale_n} {currency}",
        )
        if deal.key in seen:
            continue
        seen.add(deal.key)
        deals.append(deal)
    return deals


def fetch() -> list[Deal]:
    return _parse_skus(include_full_price=False)


def search(query: str, limit: int = 40) -> list[Deal]:
    q = (query or "").strip().casefold()
    if not q:
        return []
    tokens = [t for t in "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in q).split() if t]
    out: list[Deal] = []
    for deal in _parse_skus(include_full_price=True):
        hay = deal.title.casefold()
        if q in hay or (tokens and all(t in hay for t in tokens)):
            out.append(deal)
        if len(out) >= limit:
            break
    return out
