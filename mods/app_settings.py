from __future__ import annotations

from tkinter import messagebox, ttk
import tkinter as tk

from mods.registry import MODS, TILES, available_mods, load_app_config, save_app_config, visible_tiles

# Shared left inset so checkboxes in every section share the same x
_INSET = 8


class AppSettingsUI:
    """Shared app settings. One instance per host window (full or solo mod)."""

    def __init__(self, app: tk.Tk, on_apply, solo_mod: str | None = None):
        self.app = app
        self.on_apply = on_apply
        self.solo_mod = solo_mod  # None = full host; "game" / "multimedia" = solo entry
        self.cfg = load_app_config()
        self.frame = ttk.Frame(app.book)
        self._build()

    def _tile_ids(self) -> list[str]:
        if self.solo_mod is None:
            return list(TILES.keys())
        return [tid for tid, meta in TILES.items() if meta["mod"] in (self.solo_mod, "host")]

    def _build(self) -> None:
        root = self.frame
        ttk.Label(root, text="Pirate Paradise — Nastavení aplikace", font=("Segoe UI", 12)).pack(
            anchor="w", padx=10, pady=(10, 4)
        )

        mods = ttk.LabelFrame(root, text="Mody (rozšíření)")
        mods.pack(fill="x", padx=10, pady=6)
        self.mod_vars = {}
        row = ttk.Frame(mods)
        row.pack(fill="x", padx=_INSET, pady=6)
        for mid in ("multimedia", "game"):
            meta = MODS[mid]
            installed = mid in available_mods()
            var = tk.BooleanVar(value=bool((self.cfg.get("mods") or {}).get(mid, {}).get("enabled", True)) and installed)
            self.mod_vars[mid] = var
            if self.solo_mod and mid != self.solo_mod:
                state = "disabled"
                note = " (jen ve full launcheru)" if installed else " (není nainstalován)"
            else:
                state = "normal" if installed else "disabled"
                note = "" if installed else " (není nainstalován)"
            ttk.Checkbutton(
                row,
                text=f"{meta['short']} v{meta['version']}{note}",
                variable=var,
                state=state,
            ).pack(side="left", padx=(0, 12))

        tiles = ttk.LabelFrame(root, text="Pole (dlaždice) — viditelnost a pořadí (0 = první)")
        tiles.pack(fill="both", expand=True, padx=10, pady=6)
        self.tile_visible = {}
        self.tile_order = {}
        for tid in self._tile_ids():
            meta = TILES[tid]
            r = ttk.Frame(tiles)
            r.pack(fill="x", padx=_INSET, pady=3)
            tcfg = (self.cfg.get("tiles") or {}).get(tid) or {}
            vis = tk.BooleanVar(value=bool(tcfg.get("visible", True)))
            order = tk.IntVar(value=int(tcfg.get("order", 0)))
            self.tile_visible[tid] = vis
            self.tile_order[tid] = order
            ttk.Checkbutton(r, text=meta["label_cs"], variable=vis).pack(side="left", padx=(0, 0))
            ttk.Label(r, text="pořadí").pack(side="left", padx=(12, 4))
            ttk.Spinbox(r, from_=0, to=20, textvariable=order, width=4).pack(side="left")

        look = ttk.LabelFrame(root, text="Vzhled")
        look.pack(fill="x", padx=10, pady=6)
        lr = ttk.Frame(look)
        lr.pack(fill="x", padx=_INSET, pady=6)
        self.dark_var = tk.BooleanVar(value=bool(self.cfg.get("dark")))
        self.lang_var = tk.StringVar(value=str(self.cfg.get("language") or "cs"))
        ttk.Checkbutton(lr, text="Tmavý režim", variable=self.dark_var).pack(side="left", padx=(0, 12))
        ttk.Label(lr, text="Jazyk:").pack(side="left", padx=(0, 4))
        ttk.Combobox(lr, textvariable=self.lang_var, values=["cs", "en"], width=6, state="readonly").pack(side="left")

        btns = ttk.Frame(root)
        btns.pack(fill="x", padx=10, pady=10)
        ttk.Button(btns, text="Použít", command=self.apply).pack(side="left")
        ttk.Label(
            btns,
            text="Změna tabů nepřeruší běžící stahování ani převody.",
            style="Hint.TLabel",
        ).pack(side="left", padx=10)

    def apply(self) -> None:
        cfg = load_app_config()
        for mid, var in self.mod_vars.items():
            if self.solo_mod and mid != self.solo_mod:
                continue
            cfg.setdefault("mods", {}).setdefault(mid, {})["enabled"] = bool(var.get()) and mid in available_mods()
        for tid, vis in self.tile_visible.items():
            cfg.setdefault("tiles", {}).setdefault(tid, {})
            cfg["tiles"][tid]["visible"] = bool(vis.get())
            cfg["tiles"][tid]["order"] = int(self.tile_order[tid].get())
        cfg["dark"] = bool(self.dark_var.get())
        cfg["language"] = self.lang_var.get()
        if not visible_tiles(cfg):
            messagebox.showwarning("Nastavení", "Musí zůstat viditelné alespoň jedno pole.")
            return
        save_app_config(cfg)
        self.on_apply(cfg)
        messagebox.showinfo("Nastavení", "Uloženo.")
