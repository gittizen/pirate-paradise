from __future__ import annotations

from deals.models import Deal


def fetch_all(
    enabled: dict[str, bool],
    watchlist: list[dict] | None = None,
    *,
    include_dlc: bool = False,
) -> tuple[list[Deal], list[str]]:
    deals: list[Deal] = []
    errors: list[str] = []
    mapping = {
        "steam": ("deals.stores.steam", "fetch"),
        "epic": ("deals.stores.epic", "fetch"),
        "gog": ("deals.stores.gog", "fetch"),
        "rockstar": ("deals.stores.rockstar", "fetch"),
        "ubisoft": ("deals.stores.ubisoft", "fetch"),
        "amazon": ("deals.stores.amazon", "fetch"),
        "battlenet": ("deals.stores.battlenet", "fetch"),
    }
    for key, (mod_name, fn_name) in mapping.items():
        if not enabled.get(key, False):
            continue
        try:
            mod = __import__(mod_name, fromlist=[fn_name])
            fn = getattr(mod, fn_name)
            deals.extend(fn())
        except Exception as exc:  # noqa: BLE001 — collect per-store errors
            errors.append(f"{key}: {exc}")

    # Watchlist: search each enabled store by title (full price + sale)
    queries = []
    for w in watchlist or []:
        title = str((w or {}).get("title") or "").strip()
        if title and title.casefold() not in {q.casefold() for q in queries}:
            queries.append(title)

    search_map = {
        "steam": ("deals.stores.steam", "search"),
        "gog": ("deals.stores.gog", "search"),
        "rockstar": ("deals.stores.rockstar", "search"),
        "epic": ("deals.stores.epic", "search"),
        "amazon": ("deals.stores.amazon", "search"),
        "ubisoft": ("deals.stores.ubisoft", "search"),
        "battlenet": ("deals.stores.battlenet", "search"),
    }
    if queries:
        for key, (mod_name, fn_name) in search_map.items():
            if not enabled.get(key, False):
                continue
            for q in queries:
                try:
                    mod = __import__(mod_name, fromlist=[fn_name])
                    fn = getattr(mod, fn_name)
                    try:
                        found = fn(q, include_dlc=include_dlc)
                    except TypeError:
                        found = fn(q)
                    deals.extend(found)
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{key}/search:{q}: {exc}")

    # Deduplicate by store|kind|parent|title (prefer higher discount / lower price)
    by_key: dict[str, Deal] = {}
    for d in deals:
        prev = by_key.get(d.key)
        if prev is None:
            by_key[d.key] = d
            continue
        # Prefer discounted / cheaper / keep upcoming if other is now-only duplicate title
        if d.timing == "upcoming" and prev.timing != "upcoming":
            # keep both via slightly different key? merge: keep upcoming separate
            by_key[d.key + "|up"] = d
            continue
        if d.final_minor < prev.final_minor or d.discount_percent > prev.discount_percent:
            by_key[d.key] = d
    return list(by_key.values()), errors
