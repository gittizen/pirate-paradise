from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from deals.models import DEFAULT_CONFIG

APP_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = APP_DIR / "data" / "deals_config.json"
STATE_PATH = APP_DIR / "data" / "deals_state.json"


def default_config() -> dict[str, Any]:
    return deepcopy(DEFAULT_CONFIG)


def load_config() -> dict[str, Any]:
    cfg = default_config()
    if not CONFIG_PATH.exists():
        save_config(cfg)
        return cfg
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return cfg
    if not isinstance(raw, dict):
        return cfg
    cfg.update({k: v for k, v in raw.items() if k != "sources"})
    if isinstance(raw.get("sources"), dict):
        cfg["sources"].update(raw["sources"])
    if not isinstance(cfg.get("watchlist"), list):
        cfg["watchlist"] = []
    cfg["times_per_day"] = max(0, min(24, int(cfg.get("times_per_day") or 0)))
    cfg["notify_hour"] = max(0, min(23, int(cfg.get("notify_hour") or 8)))
    try:
        cfg["notify_max_items"] = max(1, min(12, int(cfg.get("notify_max_items") or 4)))
    except (TypeError, ValueError):
        cfg["notify_max_items"] = 4
    if "battlenet" not in (cfg.get("sources") or {}):
        cfg.setdefault("sources", {})["battlenet"] = False
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def load_state() -> dict[str, Any]:
    if not STATE_PATH.exists():
        return {"day": "", "counts": {}, "active": [], "last_deals": []}
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"day": "", "counts": {}, "active": [], "last_deals": []}
    except (OSError, json.JSONDecodeError):
        return {"day": "", "counts": {}, "active": [], "last_deals": []}


def save_state(state: dict[str, Any]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
