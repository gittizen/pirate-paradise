from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from deals.scheduler import unregister_old

OLD_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "FreeGamesNotifier"


def migrate_and_cleanup() -> str:
    """Remove legacy Free Games Notifier install/task. Returns status message."""
    unregister_old()
    notes = []
    if OLD_DIR.exists():
        try:
            # Keep a tiny backup of last_result if present
            src = OLD_DIR / "last_result.txt"
            backup = Path(__file__).resolve().parent.parent / "data" / "legacy_last_result.txt"
            if src.exists():
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, backup)
            shutil.rmtree(OLD_DIR, ignore_errors=True)
            notes.append(f"Smazáno {OLD_DIR}")
        except OSError as exc:
            notes.append(f"Nelze smazat starou složku: {exc}")
    else:
        notes.append("Stará složka FreeGamesNotifier už není.")

    # Desktop / Start shortcuts pointing at old VBS
    desktop = Path.home() / "Desktop"
    for name in ("Free Games Notifier.lnk",):
        p = desktop / name
        if p.exists():
            try:
                p.unlink()
                notes.append(f"Smazán zástupce {p.name}")
            except OSError:
                pass
    start = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Free Games Notifier.lnk"
    if start.exists():
        try:
            start.unlink()
            notes.append("Smazán Start Menu zástupce")
        except OSError:
            pass

    subprocess.run(
        ["schtasks", "/Delete", "/TN", "FreeGamesNotifierMorning", "/F"],
        check=False,
        capture_output=True,
    )
    return " | ".join(notes) if notes else "OK"
