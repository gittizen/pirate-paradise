from __future__ import annotations

import json
import re
from html import unescape
from urllib.parse import quote

from deals.models import Deal
from deals.stores._http import get


def _is_full_game(appid: str) -> bool:
    try:
        raw = get(f"https://store.steampowered.com/api/appdetails?appids={appid}&cc=cz&l=english", timeout=15)
        data = json.loads(raw)
        entry = data.get(str(appid)) or {}
        if not entry.get("success"):
            return False
        info = entry.get("data") or {}
        if info.get("type") != "game":
            return False
        if info.get("is_free") is True:
            return False
        fullgame = info.get("fullgame")
        if isinstance(fullgame, dict) and fullgame.get("appid"):
            return False
        return True
    except Exception:
        return True


def _deal_from_storesearch_item(item: dict, *, allow_dlc: bool = False) -> Deal | None:
    name = str(item.get("name") or "").strip()
    appid = item.get("id")
    if not name or appid is None:
        return None
    # Skip non-apps when type is present
    raw_type = str(item.get("type") or "app").casefold()
    if raw_type in {"app", "game", ""}:
        kind = "game"
    elif allow_dlc and raw_type in {"dlc", "music", "demo"}:
        if raw_type != "dlc":
            return None
        kind = "dlc"
    else:
        return None
    price = item.get("price")
    currency = "EUR"
    orig = 0
    final = 0
    disc = 0
    if isinstance(price, dict):
        currency = str(price.get("currency") or "EUR").upper()
        orig = int(price.get("initial") or 0)
        final = int(price.get("final") or 0)
        disc = int(price.get("discount_percent") or 0)
        if orig <= 0 and final > 0:
            orig = final
        if final == 0 and orig > 0:
            disc = 100
        elif orig > 0 and final < orig and disc <= 0:
            disc = int(round(100 * (1 - final / orig)))
    else:
        # No price block (e.g. unreleased) — skip unless we still want visibility
        return None
    if orig <= 0 and final <= 0:
        return None
    return Deal(
        store="steam",
        title=name,
        url=f"https://store.steampowered.com/app/{appid}/",
        currency=currency,
        original_minor=orig if orig > 0 else max(final, 1),
        final_minor=final,
        discount_percent=disc,
        timing="now",
        original_label=f"{orig/100:.2f} {currency}",
        final_label=f"{final/100:.2f} {currency}",
        kind=kind,
    )


def _appid_from_url(url: str) -> str | None:
    m = re.search(r"/app/(\d+)/", url or "")
    return m.group(1) if m else None


def _deal_from_appdetails(appid: str, info: dict, *, parent_title: str | None = None) -> Deal | None:
    name = str(info.get("name") or "").strip()
    if not name:
        return None
    price = info.get("price_overview")
    if not isinstance(price, dict):
        if info.get("is_free"):
            return Deal(
                store="steam",
                title=name,
                url=f"https://store.steampowered.com/app/{appid}/",
                currency="EUR",
                original_minor=100,
                final_minor=0,
                discount_percent=100,
                timing="now",
                original_label="Free",
                final_label="0",
                kind="dlc" if parent_title else "game",
                parent_title=parent_title,
            )
        return None
    currency = str(price.get("currency") or "EUR").upper()
    orig = int(price.get("initial") or 0)
    final = int(price.get("final") or 0)
    disc = int(price.get("discount_percent") or 0)
    if orig <= 0 and final > 0:
        orig = final
    if final == 0 and orig > 0:
        disc = 100
    elif orig > 0 and final < orig and disc <= 0:
        disc = int(round(100 * (1 - final / orig)))
    if orig <= 0 and final <= 0:
        return None
    raw_type = str(info.get("type") or "game").casefold()
    kind = "dlc" if raw_type == "dlc" or parent_title else "game"
    full = info.get("fullgame")
    if isinstance(full, dict) and full.get("name") and not parent_title:
        parent_title = str(full.get("name"))
        kind = "dlc"
    return Deal(
        store="steam",
        title=name,
        url=f"https://store.steampowered.com/app/{appid}/",
        currency=currency,
        original_minor=orig if orig > 0 else max(final, 1),
        final_minor=final,
        discount_percent=disc,
        timing="now",
        original_label=f"{orig/100:.2f} {currency}",
        final_label=f"{final/100:.2f} {currency}",
        kind=kind,
        parent_title=parent_title,
    )


def _expand_dlc(games: list[Deal], *, per_game: int = 12, max_parents: int = 6) -> list[Deal]:
    """Fetch DLC listed under matched parent games via appdetails."""
    extra: list[Deal] = []
    seen_ids: set[str] = set()
    parents = 0
    for g in games:
        if g.kind != "game":
            continue
        appid = _appid_from_url(g.url)
        if not appid or appid in seen_ids:
            continue
        seen_ids.add(appid)
        parents += 1
        if parents > max_parents:
            break
        try:
            raw = get(
                f"https://store.steampowered.com/api/appdetails?appids={appid}&cc=cz&l=english",
                timeout=18,
            )
            entry = json.loads(raw).get(str(appid)) or {}
            if not entry.get("success"):
                continue
            info = entry.get("data") or {}
            dlc_ids = [str(x) for x in (info.get("dlc") or [])][:per_game]
            if not dlc_ids:
                continue
            # Steam often 400s on multi-appid batches — fetch one by one
            for did in dlc_ids:
                try:
                    raw2 = get(
                        f"https://store.steampowered.com/api/appdetails?appids={did}&cc=cz&l=english",
                        timeout=18,
                    )
                    block = json.loads(raw2).get(str(did)) or {}
                except Exception:
                    continue
                if not block.get("success"):
                    continue
                deal = _deal_from_appdetails(did, block.get("data") or {}, parent_title=g.title)
                if deal is not None:
                    extra.append(deal)
        except Exception:
            continue
    return extra


def search(query: str, limit: int = 40, include_dlc: bool = False) -> list[Deal]:
    """Search Steam catalog by name — includes full price and discounts."""
    q = (query or "").strip()
    if not q:
        return []
    url = f"https://store.steampowered.com/api/storesearch/?term={quote(q)}&l=english&cc=CZ"
    data = json.loads(get(url, timeout=25))
    deals: list[Deal] = []
    seen: set[str] = set()
    for item in data.get("items") or []:
        deal = _deal_from_storesearch_item(item, allow_dlc=include_dlc)
        if deal is None or deal.key in seen:
            continue
        seen.add(deal.key)
        deals.append(deal)
        if len(deals) >= limit:
            break
    if include_dlc:
        for dlc in _expand_dlc([d for d in deals if d.kind == "game"]):
            if dlc.key in seen:
                continue
            seen.add(dlc.key)
            deals.append(dlc)
            if len(deals) >= limit + 40:
                break
    return deals


def fetch() -> list[Deal]:
    # Free 100% specials, games only
    url = (
        "https://store.steampowered.com/search/"
        "?maxprice=free&specials=1&category1=998&cc=cz&l=english"
    )
    html = get(
        url,
        extra_headers={"Cookie": "birthtime=0; mature_content=1; wants_mature_content=1"},
    )
    pattern = re.compile(
        r'<a href="(?P<href>https://store\.steampowered\.com/app/(?P<id>\d+)/[^"?]+)'
        r'[^"]*"[^>]*?data-ds-appid="(?P=id)"'
        r'.*?<span class="title">(?P<title>[^<]+)</span>'
        r'.*?<div class="discount_block[^"]*"[^>]*data-price-final="(?P<final>\d+)"'
        r'[^>]*data-discount="(?P<discount>\d+)"'
        r'.*?<div class="discount_original_price">(?P<original>[^<]+)</div>'
        r'.*?<div class="discount_final_price">(?P<final_fmt>[^<]+)</div>',
        re.S,
    )
    deals: list[Deal] = []
    for m in pattern.finditer(html):
        discount = int(m.group("discount"))
        final = int(m.group("final"))
        if discount < 100 or final != 0:
            continue
        title = unescape(m.group("title")).strip()
        original = unescape(m.group("original")).strip()
        final_fmt = unescape(m.group("final_fmt")).strip()
        href = m.group("href").rstrip("/") + "/"
        appid = m.group("id")
        if not original or original.casefold() in {"free", "free to play"}:
            continue
        if not _is_full_game(appid):
            continue
        currency = "EUR" if "€" in original or "€" in final_fmt else "CZK" if "Kč" in original else "USD"
        deals.append(
            Deal(
                store="steam",
                title=title,
                url=href,
                currency=currency,
                original_minor=100,
                final_minor=0,
                discount_percent=100,
                timing="now",
                original_label=original,
                final_label=final_fmt or "0",
            )
        )

    # Featured specials (any discount)
    try:
        featured = json.loads(get("https://store.steampowered.com/api/featuredcategories?cc=cz&l=english"))
        for cat in featured.values():
            if not isinstance(cat, dict) or "items" not in cat:
                continue
            for item in cat["items"]:
                disc = int(item.get("discount_percent") or 0)
                final_p = int(item.get("final_price") or 0)
                orig_p = int(item.get("original_price") or 0)
                if disc <= 0 or orig_p <= 0:
                    continue
                if item.get("id") is None:
                    continue
                name = str(item.get("name") or "").strip()
                if not name:
                    continue
                appid = str(item["id"])
                if final_p == 0 and any(d.title == name and d.store == "steam" for d in deals):
                    continue
                cur = str(item.get("currency") or "EUR").upper()
                deals.append(
                    Deal(
                        store="steam",
                        title=name,
                        url=f"https://store.steampowered.com/app/{appid}/",
                        currency=cur,
                        original_minor=orig_p,
                        final_minor=final_p,
                        discount_percent=disc,
                        timing="now",
                        original_label=f"{orig_p/100:.2f} {cur}",
                        final_label=f"{final_p/100:.2f} {cur}",
                    )
                )
    except Exception:
        pass

    return deals
