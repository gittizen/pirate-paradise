from __future__ import annotations

from typing import Any

from deals.fx import convert_minor_to_currency, load_rates
from deals.models import Deal


def _title_matches(hay: str, needle: str) -> bool:
    hay_cf = hay.casefold()
    needle_cf = needle.casefold().strip()
    if not needle_cf:
        return False
    if needle_cf in hay_cf:
        return True
    compact_n = "".join(ch for ch in needle_cf if ch.isalnum() or ch.isspace()).split()
    compact_h = "".join(ch for ch in hay_cf if ch.isalnum() or ch.isspace())
    return bool(compact_n) and all(part in compact_h for part in compact_n)


def _watch_match(deal: Deal, watch: dict[str, Any]) -> bool:
    needle = str(watch.get("title") or "").strip()
    if not needle:
        return False
    if _title_matches(deal.title, needle):
        return True
    # DLC / expansion under a watched parent game
    if deal.kind in {"dlc", "bundle"} and deal.parent_title:
        if _title_matches(deal.parent_title, needle):
            return True
    return False


def _price_sort_key(deal: Deal, rates: dict, currency: str) -> tuple:
    """Lower = cheaper. Free first, then converted major units, then raw minor."""
    if deal.is_free:
        return (0, 0.0, 0)
    converted = None
    if deal.currency:
        converted = convert_minor_to_currency(deal.final_minor, deal.currency, currency, rates)
    if converted is not None:
        return (1, float(converted), deal.final_minor)
    return (1, float(deal.final_minor), deal.final_minor)


def _all_watch_hits(deals: list[Deal], cfg: dict[str, Any], rates: dict) -> list[Deal]:
    """
    For each watchlist entry, include ALL matching titles (whole saga / DLC),
    sorted cheapest-first within that entry. Optional per-line min% / max price
    still apply when set; otherwise every match is kept so you see the full set.
    """
    sources = cfg.get("sources") or {}
    watchlist = cfg.get("watchlist") or []
    show_upcoming = bool(cfg.get("show_upcoming"))
    price_currency = str(cfg.get("price_currency") or "CZK").upper()
    global_min = int(cfg.get("min_discount_pct") or 0)
    global_max = cfg.get("max_price")
    hits: list[Deal] = []
    seen_keys: set[str] = set()

    for w in watchlist:
        # Per-line thresholds only if user set them on that line; else show all matches
        line_has_pct = w.get("min_discount_pct") is not None
        line_has_max = w.get("max_price") is not None
        w_pct = int(w["min_discount_pct"]) if line_has_pct else 0
        w_max = w.get("max_price") if line_has_max else None
        # If line has no own filters, don't inherit global min/max — user wants the saga listing
        if not line_has_pct and not line_has_max:
            w_pct = 0
            w_max = None
        else:
            if not line_has_pct:
                w_pct = global_min
            if not line_has_max:
                w_max = global_max
        w_cur = str(w.get("price_currency") or price_currency).upper()

        candidates: list[Deal] = []
        for deal in deals:
            if not sources.get(deal.store.casefold(), False):
                continue
            if deal.timing == "upcoming" and not show_upcoming:
                continue
            if not _watch_match(deal, w):
                continue
            if deal.discount_percent < w_pct:
                continue
            if w_max is not None and deal.currency:
                converted = convert_minor_to_currency(deal.final_minor, deal.currency, w_cur, rates)
                if converted is None or converted > float(w_max):
                    continue
            candidates.append(deal)

        candidates.sort(
            key=lambda d: (
                # Parents (games) before their DLC/bundles, then cheapest
                0 if d.kind == "game" else 1 if d.kind == "bundle" else 2,
                _price_sort_key(d, rates, price_currency),
                -d.discount_percent,
                d.title.casefold(),
            )
        )
        for deal in candidates:
            if deal.key in seen_keys:
                continue
            seen_keys.add(deal.key)
            deal.matched_watch = True
            hits.append(deal)
    return hits


def apply_filters(deals: list[Deal], cfg: dict[str, Any]) -> list[Deal]:
    rates = load_rates()
    sources = cfg.get("sources") or {}
    mode = cfg.get("mode") or "free_only"
    min_pct = int(cfg.get("min_discount_pct") or 0)
    max_price = cfg.get("max_price")
    price_currency = str(cfg.get("price_currency") or "CZK").upper()
    show_upcoming = bool(cfg.get("show_upcoming"))

    # All matches for each watched title (saga), cheapest first within each entry
    watch_hits = _all_watch_hits(deals, cfg, rates)
    watch_keys = {d.key for d in watch_hits}
    out: list[Deal] = list(watch_hits)

    for deal in deals:
        if deal.key in watch_keys:
            continue
        store_key = deal.store.casefold()
        if not sources.get(store_key, False):
            continue
        if deal.timing == "upcoming" and not show_upcoming:
            continue
        # Upcoming without a start date is still valid when user asked for planned deals
        if not deal.currency:
            if mode == "free_only" and deal.is_free:
                out.append(deal)
            continue

        if mode == "free_only":
            # Planned free games when enabled; otherwise only free-now
            if deal.is_free:
                out.append(deal)
            continue

        if deal.discount_percent < min_pct:
            continue
        if max_price is not None:
            converted = convert_minor_to_currency(deal.final_minor, deal.currency, price_currency, rates)
            if converted is None:
                continue
            if converted > float(max_price):
                continue
        if deal.original_minor <= 0:
            continue
        out.append(deal)

    watched = [d for d in out if d.matched_watch]
    rest = [d for d in out if not d.matched_watch]
    # Keep watch order from _all_watch_hits (already cheapest-first per saga)
    return watched + sort_deals(rest, str(cfg.get("sort") or "free_then_discount"))


def sort_deals(deals: list[Deal], sort_key: str) -> list[Deal]:
    key = (sort_key or "free_then_discount").strip()

    def free_rank(d: Deal) -> int:
        return 0 if d.is_free else 1

    if key == "discount":
        return sorted(deals, key=lambda d: (-d.discount_percent, free_rank(d), d.title.casefold()))
    if key == "price":
        return sorted(deals, key=lambda d: (d.final_minor, -d.discount_percent, d.title.casefold()))
    if key == "start":
        return sorted(deals, key=lambda d: (d.start or "", free_rank(d), d.title.casefold()))
    return sorted(deals, key=lambda d: (free_rank(d), -d.discount_percent, d.start or "", d.title.casefold()))


def for_toast(deals: list[Deal], cfg: dict[str, Any]) -> list[Deal]:
    """Filter deals by notification channel flags."""
    include_dlc = bool(cfg.get("notify_include_dlc", True))
    watch_sale_only = bool(cfg.get("notify_watch_sale_only", False))
    out: list[Deal] = []
    for d in deals:
        if d.kind in {"dlc", "bundle"} and not include_dlc:
            # Still allow free base games; skip DLC/bundles in toast when disabled
            if d.matched_watch:
                continue
        if d.matched_watch and cfg.get("notify_watch", True):
            if watch_sale_only and d.discount_percent <= 0 and not d.is_free:
                continue
            out.append(d)
            continue
        if d.timing == "upcoming":
            if cfg.get("notify_upcoming"):
                out.append(d)
            continue
        if d.is_free and cfg.get("notify_free", True):
            out.append(d)
            continue
        if (not d.is_free) and cfg.get("notify_sale"):
            out.append(d)
    return out
