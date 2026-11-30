from __future__ import annotations

from deals.models import Deal


def fetch() -> list[Deal]:
    """No reliable free-game feed — empty for daily sweep."""
    return []


def search(query: str, limit: int = 30) -> list[Deal]:
    """Best-effort catalog via CheapShark Amazon (when listed)."""
    from deals.stores.cheapshark import STORE_AMAZON, search_store

    return search_store(STORE_AMAZON, "amazon", query, limit=limit)
