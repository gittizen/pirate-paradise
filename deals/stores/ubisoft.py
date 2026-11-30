from __future__ import annotations

from deals.models import Deal


def fetch() -> list[Deal]:
    """No reliable public free/sale feed yet."""
    return []


def search(query: str, limit: int = 30) -> list[Deal]:
    """Ubisoft Store has no stable public search API — empty for now."""
    return []
