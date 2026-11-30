from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

# Allow `python -m deals.worker` from Pirate Paradise root
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from deals.config import load_config, load_state, save_state
from deals.filter import apply_filters, for_toast
from deals.notify import format_body, show_toast
from deals.stores import fetch_all


def run(notify: bool = True) -> dict:
    cfg = load_config()
    enabled = cfg.get("sources") or {}
    raw, errors = fetch_all(
        enabled,
        watchlist=cfg.get("watchlist") or [],
        include_dlc=bool(cfg.get("watch_include_dlc", True)),
    )
    # Upcoming must enter the filter pipeline when toast channel is on
    cfg_for_filter = dict(cfg)
    if cfg.get("notify_upcoming"):
        cfg_for_filter["show_upcoming"] = True
    filtered = apply_filters(raw, cfg_for_filter)
    toastable = for_toast(filtered, cfg)

    state = load_state()
    today = date.today().isoformat()
    if state.get("day") != today:
        state = {"day": today, "counts": {}, "active": [], "last_deals": []}
    counts: dict = state.get("counts") or {}
    max_per_day = 2

    to_notify = []
    for d in toastable:
        key = d.key
        n = int(counts.get(key) or 0)
        if n >= max_per_day:
            continue
        to_notify.append(d)
        counts[key] = n + 1

    state["day"] = today
    state["counts"] = counts
    state["active"] = [d.key for d in filtered]
    state["last_deals"] = [d.to_dict() for d in filtered]
    state["checked_at"] = datetime.now().isoformat(timespec="seconds")
    state["errors"] = errors
    save_state(state)

    result = {
        "checked_at": state["checked_at"],
        "raw": len(raw),
        "filtered": len(filtered),
        "notified": len(to_notify) if notify else 0,
        "errors": errors,
        "deals": [d.to_dict() for d in filtered],
    }

    if notify and to_notify:
        free_n = sum(1 for d in to_notify if d.is_free)
        title = f"Hry ve slevě — {len(to_notify)}"
        if free_n:
            title = f"Hry zdarma / slevy — {len(to_notify)}"
        show_toast(title, format_body(to_notify, cfg=cfg))
    elif notify and errors and not filtered:
        show_toast("Hry ve slevě", "Kontrola selhala: " + "; ".join(errors[:3]))

    out_path = ROOT / "data" / "deals_last.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main() -> None:
    force = "--force" in sys.argv or "--notify-always" in sys.argv
    quiet = "--quiet" in sys.argv
    result = run(notify=not quiet)
    if force and result["filtered"] and quiet is False:
        # already notified in run(); force just ensures notify path
        pass
    print(
        f"checked={result['checked_at']} raw={result['raw']} "
        f"filtered={result['filtered']} notified={result['notified']}"
    )
    for err in result["errors"]:
        print(f"ERR {err}", file=sys.stderr)
    for d in result["deals"][:20]:
        print(
            f"  [{d['store']}] {d['title']} -{d['discount_percent']}% "
            f"{d['timing']} {d.get('final_label')}"
        )


if __name__ == "__main__":
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Filip.PirateParadise")
    except Exception:
        pass
    main()
