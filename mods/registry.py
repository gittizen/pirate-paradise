from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent.parent
APP_CONFIG_PATH = APP_DIR / "data" / "app_config.json"

# Extensible mod + tile registry. New mods register here / drop a marker file.
MODS = {
    "multimedia": {
        "id": "multimedia",
        "title": "Pirate Paradise - Multimedia mod - v0.0.8",
        "short": "Multimedia",
        "version": "0.0.8",
        "marker": None,  # always part of host package
        "tiles": ["download", "local"],
    },
    "game": {
        "id": "game",
        "title": "Pirate Paradise - Game mod - v0.0.3",
        "short": "Game",
        "version": "0.0.3",
        "marker": "deals",  # folder/package name
        "tiles": ["deals", "deals_settings"],
    },
}

TILES = {
    "download": {"id": "download", "mod": "multimedia", "label_cs": "Stáhnout", "label_en": "Download"},
    "local": {"id": "local", "mod": "multimedia", "label_cs": "Lokální média", "label_en": "Local media"},
    "deals": {"id": "deals", "mod": "game", "label_cs": "Hry ve slevě", "label_en": "Games on sale"},
    "deals_settings": {
        "id": "deals_settings",
        "mod": "game",
        "label_cs": "Nastavení her",
        "label_en": "Game alerts",
    },
    "app_settings": {
        "id": "app_settings",
        "mod": "host",
        "label_cs": "Nastavení aplikace",
        "label_en": "App settings",
    },
}

DEFAULT_APP_CONFIG: dict[str, Any] = {
    "mods": {
        "multimedia": {"enabled": True},
        "game": {"enabled": True},
    },
    "tiles": {
        "download": {"visible": True, "order": 0},
        "local": {"visible": True, "order": 1},
        "deals": {"visible": True, "order": 2},
        "deals_settings": {"visible": True, "order": 3},
        "app_settings": {"visible": True, "order": 4},
    },
    "dark": False,
    "language": "cs",
    "geometry": "900x600",
}


def mod_installed(mod_id: str) -> bool:
    meta = MODS.get(mod_id)
    if not meta:
        return False
    marker = meta.get("marker")
    if marker is None:
        return True
    return (APP_DIR / marker).exists() or (APP_DIR / f"{marker}.py").exists()


def available_mods() -> list[str]:
    return [mid for mid in MODS if mod_installed(mid)]


def load_app_config() -> dict[str, Any]:
    cfg = deepcopy(DEFAULT_APP_CONFIG)
    if APP_CONFIG_PATH.exists():
        try:
            raw = json.loads(APP_CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                if isinstance(raw.get("mods"), dict):
                    for k, v in raw["mods"].items():
                        cfg["mods"].setdefault(k, {"enabled": True})
                        if isinstance(v, dict):
                            cfg["mods"][k].update(v)
                if isinstance(raw.get("tiles"), dict):
                    for k, v in raw["tiles"].items():
                        cfg["tiles"].setdefault(k, {"visible": True, "order": 99})
                        if isinstance(v, dict):
                            cfg["tiles"][k].update(v)
                for key in ("dark", "language", "geometry"):
                    if key in raw:
                        cfg[key] = raw[key]
        except (OSError, json.JSONDecodeError, TypeError):
            pass
    # Force-disable mods that are not installed
    for mid in list(cfg["mods"]):
        if mid not in available_mods() and mid in cfg["mods"]:
            cfg["mods"][mid]["enabled"] = False
            cfg["mods"][mid]["installed"] = False
        else:
            cfg["mods"].setdefault(mid, {"enabled": True})["installed"] = True
    return cfg


def save_app_config(cfg: dict[str, Any]) -> None:
    APP_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    APP_CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def visible_tiles(cfg: dict[str, Any] | None = None) -> list[str]:
    cfg = cfg or load_app_config()
    enabled_mods = {
        mid for mid, meta in (cfg.get("mods") or {}).items() if meta.get("enabled") and mod_installed(mid)
    }
    enabled_mods.add("host")
    tiles_cfg = cfg.get("tiles") or {}
    ordered = []
    for tid, meta in TILES.items():
        if meta["mod"] not in enabled_mods:
            continue
        t = tiles_cfg.get(tid) or {"visible": True, "order": 99}
        if not t.get("visible", True):
            continue
        ordered.append((int(t.get("order", 99)), tid))
    ordered.sort()
    return [tid for _, tid in ordered]
