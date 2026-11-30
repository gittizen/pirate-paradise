from __future__ import annotations

import json
import urllib.request
from datetime import date
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
CACHE_PATH = APP_DIR / "data" / "cnb_rates.json"

# ČNB denní kurz: CZK per 1 unit of foreign currency (for amount=1).
# For JPY etc amount can be 100 — we normalize to per-1.


def _http_get(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "PirateParadise-Deals/0.1"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def load_rates(force: bool = False) -> dict[str, float]:
    """Return map currency -> CZK per 1 unit. Always includes CZK=1."""
    today = date.today().isoformat()
    if CACHE_PATH.exists() and not force:
        try:
            data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            if data.get("date") == today and isinstance(data.get("rates"), dict):
                rates = {str(k).upper(): float(v) for k, v in data["rates"].items()}
                rates["CZK"] = 1.0
                return rates
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass

    text = _http_get("https://www.cnb.cz/en/financial_markets/foreign_exchange_market/exchange_rate_fixing/daily.txt")
    rates: dict[str, float] = {"CZK": 1.0}
    for line in text.splitlines():
        # Country|Currency|Amount|Code|Rate
        parts = line.strip().split("|")
        if len(parts) != 5 or parts[0] == "Country":
            continue
        try:
            amount = float(parts[2].replace(",", "."))
            code = parts[3].strip().upper()
            rate = float(parts[4].replace(",", "."))
            if amount <= 0:
                continue
            rates[code] = rate / amount
        except ValueError:
            continue

    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(
        json.dumps({"date": today, "rates": rates}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return rates


def to_czk(amount_major: float, currency: str, rates: dict[str, float] | None = None) -> float | None:
    """Convert major units to CZK. Returns None if currency unknown."""
    code = (currency or "").strip().upper()
    if not code:
        return None
    table = rates or load_rates()
    if code not in table:
        return None
    return float(amount_major) * table[code]


def minor_to_major(minor: int, currency: str) -> float:
    """Steam/Epic often use cents; Rockstar CZK uses major integers already stored as minor*1.
    We treat minor as cents for ISO currencies with 2 decimals (CZK, EUR, USD, GBP...).
    """
    return minor / 100.0


def convert_minor_to_currency(
    minor: int,
    from_currency: str,
    to_currency: str,
    rates: dict[str, float] | None = None,
) -> float | None:
    """Convert price in minor units to major units of to_currency."""
    table = rates or load_rates()
    src = (from_currency or "").strip().upper()
    dst = (to_currency or "").strip().upper()
    if not src or src not in table or dst not in table:
        return None
    major_src = minor_to_major(minor, src)
    czk = major_src * table[src]
    return czk / table[dst]
