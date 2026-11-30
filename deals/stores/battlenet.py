from __future__ import annotations

"""
Battle.net / Blizzard shop — best-effort catalog + search.

The official shop.battle.net API is auth-gated (401/406 from plain clients),
so we ship a curated EU catalog with list prices and deep links. Watchlist
search matches titles/families; fetch() surfaces free / known promo rows when
applicable. Live sale % stays 0 unless we detect free (final 0).
"""

from deals.models import Deal

# list_eur is major units (EUR). kind: game | dlc | bundle
_CATALOG: list[dict] = [
    {"title": "Diablo IV", "slug": "diablo-iv", "list_eur": 69.99, "family": "Diablo", "kind": "game"},
    {
        "title": "Diablo IV: Vessel of Hatred",
        "slug": "diablo-iv-vessel-of-hatred",
        "list_eur": 39.99,
        "family": "Diablo",
        "kind": "dlc",
        "parent": "Diablo IV",
    },
    {
        "title": "Diablo IV Ultimate Edition",
        "slug": "diablo-iv",
        "list_eur": 89.99,
        "family": "Diablo",
        "kind": "bundle",
        "parent": "Diablo IV",
    },
    {"title": "Diablo II: Resurrected", "slug": "diablo-ii-resurrected", "list_eur": 39.99, "family": "Diablo", "kind": "game"},
    {"title": "Diablo III", "slug": "diablo-iii", "list_eur": 19.99, "family": "Diablo", "kind": "game"},
    {
        "title": "Diablo III: Eternal Collection",
        "slug": "diablo-iii",
        "list_eur": 29.99,
        "family": "Diablo",
        "kind": "bundle",
        "parent": "Diablo III",
    },
    {"title": "World of Warcraft", "slug": "world-of-warcraft", "list_eur": 0.0, "family": "World of Warcraft", "kind": "game"},
    {
        "title": "World of Warcraft: The War Within",
        "slug": "world-of-warcraft-the-war-within",
        "list_eur": 39.99,
        "family": "World of Warcraft",
        "kind": "dlc",
        "parent": "World of Warcraft",
    },
    {
        "title": "World of Warcraft: Midnight",
        "slug": "world-of-warcraft",
        "list_eur": 49.99,
        "family": "World of Warcraft",
        "kind": "dlc",
        "parent": "World of Warcraft",
    },
    {"title": "Overwatch 2", "slug": "overwatch", "list_eur": 0.0, "family": "Overwatch", "kind": "game"},
    {
        "title": "Overwatch 2: Season Pass",
        "slug": "overwatch",
        "list_eur": 14.99,
        "family": "Overwatch",
        "kind": "dlc",
        "parent": "Overwatch 2",
    },
    {"title": "Hearthstone", "slug": "hearthstone", "list_eur": 0.0, "family": "Hearthstone", "kind": "game"},
    {
        "title": "Hearthstone: Mega Bundle",
        "slug": "hearthstone",
        "list_eur": 49.99,
        "family": "Hearthstone",
        "kind": "bundle",
        "parent": "Hearthstone",
    },
    {"title": "StarCraft II", "slug": "starcraft-ii", "list_eur": 0.0, "family": "StarCraft", "kind": "game"},
    {
        "title": "StarCraft II: Campaign Collection",
        "slug": "starcraft-ii",
        "list_eur": 29.99,
        "family": "StarCraft",
        "kind": "bundle",
        "parent": "StarCraft II",
    },
    {"title": "StarCraft: Remastered", "slug": "starcraft-remastered", "list_eur": 14.99, "family": "StarCraft", "kind": "game"},
    {"title": "Warcraft III: Reforged", "slug": "warcraft-iii", "list_eur": 29.99, "family": "Warcraft", "kind": "game"},
    {"title": "Call of Duty: Black Ops 6", "slug": "call-of-duty", "list_eur": 79.99, "family": "Call of Duty", "kind": "game"},
    {
        "title": "Call of Duty: Black Ops 6 — Battle Pass",
        "slug": "call-of-duty",
        "list_eur": 14.99,
        "family": "Call of Duty",
        "kind": "dlc",
        "parent": "Call of Duty: Black Ops 6",
    },
    {"title": "Call of Duty: Modern Warfare III", "slug": "call-of-duty", "list_eur": 69.99, "family": "Call of Duty", "kind": "game"},
    {"title": "Call of Duty: Warzone", "slug": "call-of-duty-warzone", "list_eur": 0.0, "family": "Call of Duty", "kind": "game"},
    {"title": "Destiny 2", "slug": "destiny-2", "list_eur": 0.0, "family": "Destiny", "kind": "game"},
    {
        "title": "Destiny 2: The Final Shape",
        "slug": "destiny-2",
        "list_eur": 49.99,
        "family": "Destiny",
        "kind": "dlc",
        "parent": "Destiny 2",
    },
    {"title": "Crash Bandicoot 4", "slug": "crash-bandicoot-4", "list_eur": 39.99, "family": "Crash", "kind": "game"},
    {"title": "Spyro Reignited Trilogy", "slug": "spyro", "list_eur": 29.99, "family": "Spyro", "kind": "game"},
]


def _url(slug: str) -> str:
    return f"https://eu.shop.battle.net/en-us/product/{slug}"


def _deal_from_entry(entry: dict) -> Deal:
    list_eur = float(entry.get("list_eur") or 0)
    # F2P / free-to-play base clients: show as free (100%) so free_only mode can surface them
    is_f2p = list_eur <= 0
    orig = 100 if is_f2p else int(round(list_eur * 100))
    final = 0 if is_f2p else orig
    disc = 100 if is_f2p else 0
    kind = str(entry.get("kind") or "game")
    parent = str(entry.get("parent") or "") or None
    title = str(entry["title"])
    return Deal(
        store="battlenet",
        title=title,
        url=_url(str(entry["slug"])),
        currency="EUR",
        original_minor=orig,
        final_minor=final,
        discount_percent=disc,
        timing="now",
        original_label=("Free" if is_f2p else f"{list_eur:g} EUR"),
        final_label=("0 EUR" if is_f2p else f"{list_eur:g} EUR"),
        kind=kind,
        parent_title=parent,
    )


def _match(entry: dict, query: str) -> bool:
    q = query.casefold().strip()
    if not q:
        return False
    blob = " ".join(
        str(entry.get(k) or "")
        for k in ("title", "family", "parent", "slug")
    ).casefold()
    if q in blob:
        return True
    tokens = [t for t in "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in q).split() if t]
    compact = "".join(ch for ch in blob if ch.isalnum() or ch.isspace())
    return bool(tokens) and all(t in compact for t in tokens)


def search(query: str, limit: int = 40, include_dlc: bool = True) -> list[Deal]:
    q = (query or "").strip()
    if not q:
        return []
    out: list[Deal] = []
    seen: set[str] = set()
    for entry in _CATALOG:
        kind = str(entry.get("kind") or "game")
        if not include_dlc and kind in {"dlc", "bundle"}:
            continue
        if not _match(entry, q):
            continue
        deal = _deal_from_entry(entry)
        if deal.key in seen:
            continue
        seen.add(deal.key)
        out.append(deal)
        if len(out) >= limit:
            break
    return out


def fetch() -> list[Deal]:
    """Surface free-to-play Battle.net titles (and any 100% rows)."""
    deals: list[Deal] = []
    for entry in _CATALOG:
        if float(entry.get("list_eur") or 0) > 0:
            continue
        if str(entry.get("kind") or "game") != "game":
            continue
        deals.append(_deal_from_entry(entry))
    return deals
