"""Standalone entry: Pirate Paradise — Game mod only (bez yt-dlp)."""
from __future__ import annotations

import sys
from pathlib import Path
from tkinter import ttk
import tkinter as tk

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import branding
import theme
from deals.migrate import migrate_and_cleanup
from deals.ui import DealsUI
from mods.app_settings import AppSettingsUI
from mods.registry import MODS, load_app_config, visible_tiles

VERSION = MODS["game"]["version"]


class DealsApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.app_cfg = load_app_config()
        # Solo Game defaults: dark + EN unless user saved otherwise
        if "dark" not in self.app_cfg or self.app_cfg.get("language") is None:
            pass
        self.dark = tk.BooleanVar(value=bool(self.app_cfg.get("dark", True)))
        self.lang = self.app_cfg.get("language") or "en"
        self.title(MODS["game"]["title"])
        self.geometry(self.app_cfg.get("geometry") or "900x600")
        self.minsize(700, 460)
        self.option_add("*Font", "{Segoe UI} 11")
        self._theme_colors = theme.apply_ttk(self, self.dark.get())
        self.book = ttk.Notebook(self)
        self.book.pack(fill="both", expand=True, padx=8, pady=8)
        self.status = tk.StringVar(value="Game mod — free / sale alerts.")
        ttk.Label(self, textvariable=self.status, anchor="w").pack(fill="x", padx=12, pady=6)
        self.deals_ui = DealsUI(self, attach=False)
        self.app_settings_ui = AppSettingsUI(self, on_apply=self._on_app_settings_applied, solo_mod="game")
        self._assemble_tabs()
        theme.paint_text_widgets(self, self._theme_colors)
        self._set_icon()
        self.after(400, self._migrate)

    def _assemble_tabs(self) -> None:
        try:
            while self.book.tabs():
                self.book.forget(0)
        except tk.TclError:
            pass
        lang = self.lang
        # Force game mod enabled for visibility of game tiles in solo
        cfg = dict(self.app_cfg)
        cfg.setdefault("mods", {}).setdefault("game", {})["enabled"] = True
        for tid in visible_tiles(cfg):
            if tid == "deals":
                self.book.add(self.deals_ui.deals_tab, text="Games on sale" if lang == "en" else "Hry ve slevě")
            elif tid == "deals_settings":
                self.book.add(self.deals_ui.settings_tab, text="Game alerts" if lang == "en" else "Nastavení her")
            elif tid == "app_settings":
                self.book.add(self.app_settings_ui.frame, text="App settings" if lang == "en" else "Nastavení aplikace")
        if not self.book.tabs():
            self.book.add(self.deals_ui.deals_tab, text="Hry ve slevě")
            self.book.add(self.deals_ui.settings_tab, text="Nastavení her")
            self.book.add(self.app_settings_ui.frame, text="Nastavení aplikace")

    def _on_app_settings_applied(self, cfg: dict) -> None:
        self.app_cfg = cfg
        self.dark.set(bool(cfg.get("dark")))
        self.lang = cfg.get("language") or "en"
        selected = None
        try:
            selected = self.book.tab(self.book.select(), "text")
        except tk.TclError:
            pass
        self._assemble_tabs()
        if selected:
            try:
                for i in range(self.book.index("end")):
                    if self.book.tab(i, "text") == selected:
                        self.book.select(i)
                        break
            except tk.TclError:
                pass
        self._theme_colors = theme.apply_ttk(self, self.dark.get())
        theme.paint_text_widgets(self, self._theme_colors)

    def _set_icon(self) -> None:
        path = ROOT / "icon.ico"
        png = ROOT / "icon.png"
        try:
            branding.write_icon(path, png)
            self._icon = tk.PhotoImage(file=str(png))
            self.iconphoto(True, self._icon)
            self.iconbitmap(default=str(path))
        except Exception:
            pass

    def _migrate(self) -> None:
        try:
            note = migrate_and_cleanup()
            if "Smazáno" in note or "Smazán" in note:
                self.status.set(note)
        except Exception:
            pass


def main() -> None:
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Filip.PirateParadise")
    except Exception:
        pass
    DealsApp().mainloop()


if __name__ == "__main__":
    main()
