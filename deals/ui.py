from __future__ import annotations

import threading
import webbrowser
from tkinter import messagebox, ttk
import tkinter as tk

from deals.config import load_config, save_config
from deals.filter import apply_filters, for_toast
from deals.models import Deal
from deals.notify import format_body, show_toast
from deals.scheduler import apply_schedule
from deals.stores import fetch_all

_INSET = 8


class DealsUI:
    """Builds Hry ve slevě + Nastavení her tabs into an existing App."""

    def __init__(self, app: tk.Tk, attach: bool = True):
        self.app = app
        self.cfg = load_config()
        self.deals: list[Deal] = []
        self._busy = False
        self._sort_col = "price"
        self._sort_asc = True

        self.deals_tab = ttk.Frame(app.book)
        self.settings_tab = ttk.Frame(app.book)
        if attach:
            app.book.add(self.deals_tab, text="Hry ve slevě")
            app.book.add(self.settings_tab, text="Nastavení her")

        self._build_deals()
        self._build_settings()

    def _build_deals(self) -> None:
        top = ttk.Frame(self.deals_tab)
        top.pack(fill="x", padx=10, pady=8)
        ttk.Button(top, text="Zkontrolovat teď", command=self.refresh).pack(side="left")
        ttk.Button(top, text="Otevřít odkaz", command=self.open_selected).pack(side="left", padx=6)
        self.summary = tk.StringVar(value="Zatím nenačteno.")
        ttk.Label(top, textvariable=self.summary).pack(side="left", padx=10)

        cols = ("store", "title", "discount", "price", "when", "start", "watch")
        self._col_labels = {
            "store": "Obchod",
            "title": "Hra",
            "discount": "Sleva",
            "price": "Cena",
            "when": "Kdy",
            "start": "Od",
            "watch": "Sled.",
        }
        self.tree = ttk.Treeview(self.deals_tab, columns=cols, show="headings", height=18)
        widths = {"store": 80, "title": 260, "discount": 60, "price": 120, "when": 70, "start": 130, "watch": 50}
        for c in cols:
            self.tree.heading(c, text=self._col_labels[c], command=lambda col=c: self._sort_by(col))
            self.tree.column(c, width=widths[c], anchor="w")
        self.tree.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.tree.bind("<Double-1>", lambda _e: self.open_selected())
        self._refresh_headings()

    def _build_settings(self) -> None:
        root = self.settings_tab
        pad = {"padx": 10, "pady": 4}

        frq = ttk.LabelFrame(root, text="Oznámení")
        frq.pack(fill="x", **pad)
        self.times_var = tk.IntVar(value=int(self.cfg.get("times_per_day") or 1))
        self.hour_var = tk.IntVar(value=int(self.cfg.get("notify_hour") or 8))
        row = ttk.Frame(frq)
        row.pack(fill="x", padx=_INSET, pady=6)
        ttk.Label(row, text="Krát denně (0=vypnuto, max 24):").pack(side="left")
        ttk.Spinbox(row, from_=0, to=24, textvariable=self.times_var, width=5).pack(side="left", padx=(6, 0))
        ttk.Label(row, text="První hodina:").pack(side="left", padx=(12, 0))
        ttk.Spinbox(row, from_=0, to=23, textvariable=self.hour_var, width=5).pack(side="left", padx=(6, 0))
        ttk.Button(row, text="Oznámit", command=self.send_notify_now).pack(side="right")

        chan = ttk.Frame(frq)
        chan.pack(fill="x", padx=_INSET, pady=(0, 4))
        self.notify_free = tk.BooleanVar(value=bool(self.cfg.get("notify_free", True)))
        self.notify_upcoming = tk.BooleanVar(value=bool(self.cfg.get("notify_upcoming", False)))
        self.notify_sale = tk.BooleanVar(value=bool(self.cfg.get("notify_sale", False)))
        self.notify_watch = tk.BooleanVar(value=bool(self.cfg.get("notify_watch", True)))
        for text, var in (
            ("Toast: zdarma teď", self.notify_free),
            ("Toast: plánované", self.notify_upcoming),
            ("Toast: slevy", self.notify_sale),
            ("Toast: sledované", self.notify_watch),
        ):
            ttk.Checkbutton(chan, text=text, variable=var).pack(side="left", padx=(0, 12))

        detail = ttk.Frame(frq)
        detail.pack(fill="x", padx=_INSET, pady=(0, 6))
        self.notify_max_items = tk.IntVar(value=int(self.cfg.get("notify_max_items") or 4))
        self.notify_show_store = tk.BooleanVar(value=bool(self.cfg.get("notify_show_store", True)))
        self.notify_show_price = tk.BooleanVar(value=bool(self.cfg.get("notify_show_price", True)))
        self.notify_show_discount = tk.BooleanVar(value=bool(self.cfg.get("notify_show_discount", True)))
        self.notify_watch_sale_only = tk.BooleanVar(value=bool(self.cfg.get("notify_watch_sale_only", False)))
        self.notify_include_dlc = tk.BooleanVar(value=bool(self.cfg.get("notify_include_dlc", True)))
        ttk.Label(detail, text="Max. položek:").pack(side="left")
        ttk.Spinbox(detail, from_=1, to=12, textvariable=self.notify_max_items, width=4).pack(
            side="left", padx=(4, 10)
        )
        for text, var in (
            ("Obchod", self.notify_show_store),
            ("Cena", self.notify_show_price),
            ("Sleva %", self.notify_show_discount),
            ("Sledované jen ve slevě", self.notify_watch_sale_only),
            ("Včetně DLC v toastu", self.notify_include_dlc),
        ):
            ttk.Checkbutton(detail, text=text, variable=var).pack(side="left", padx=(0, 10))

        src = ttk.LabelFrame(root, text="Zdroje")
        src.pack(fill="x", **pad)
        self.source_vars = {}
        srow = ttk.Frame(src)
        srow.pack(fill="x", padx=_INSET, pady=6)
        for key, label in (
            ("steam", "Steam"),
            ("epic", "Epic"),
            ("gog", "GOG"),
            ("rockstar", "Rockstar"),
            ("ubisoft", "Ubisoft"),
            ("amazon", "Amazon"),
            ("battlenet", "Battle.net"),
        ):
            var = tk.BooleanVar(value=bool((self.cfg.get("sources") or {}).get(key, False)))
            self.source_vars[key] = var
            ttk.Checkbutton(srow, text=label, variable=var).pack(side="left", padx=(0, 12))

        filt = ttk.LabelFrame(root, text="Filtry")
        filt.pack(fill="x", **pad)
        self.mode_var = tk.StringVar(value=str(self.cfg.get("mode") or "free_only"))
        self.show_upcoming = tk.BooleanVar(value=bool(self.cfg.get("show_upcoming")))
        self.min_pct = tk.IntVar(value=int(self.cfg.get("min_discount_pct") or 0))
        max_p = self.cfg.get("max_price")
        self.max_price_var = tk.StringVar(value="" if max_p is None else str(max_p))
        self.price_cur = tk.StringVar(value=str(self.cfg.get("price_currency") or "CZK"))
        self.sort_var = tk.StringVar(value=str(self.cfg.get("sort") or "free_then_discount"))

        r1 = ttk.Frame(filt)
        r1.pack(fill="x", padx=_INSET, pady=4)
        ttk.Radiobutton(r1, text="Jen zdarma (default)", variable=self.mode_var, value="free_only").pack(
            side="left", padx=(0, 12)
        )
        ttk.Radiobutton(r1, text="Podle slevy / ceny", variable=self.mode_var, value="sale_filters").pack(
            side="left", padx=(0, 12)
        )
        ttk.Checkbutton(r1, text="Zobrazit plánované akce", variable=self.show_upcoming).pack(side="left")

        r2 = ttk.Frame(filt)
        r2.pack(fill="x", padx=_INSET, pady=4)
        ttk.Label(r2, text="Min. sleva %:").pack(side="left")
        ttk.Spinbox(r2, from_=0, to=100, textvariable=self.min_pct, width=5).pack(side="left", padx=(4, 0))
        ttk.Label(r2, text="Max. cena:").pack(side="left", padx=(12, 0))
        ttk.Entry(r2, textvariable=self.max_price_var, width=8).pack(side="left", padx=(4, 0))
        ttk.Combobox(r2, textvariable=self.price_cur, values=["CZK", "EUR", "USD"], width=6, state="readonly").pack(
            side="left", padx=(4, 0)
        )
        ttk.Label(r2, text="Řazení:").pack(side="left", padx=(12, 0))
        ttk.Combobox(
            r2,
            textvariable=self.sort_var,
            values=["free_then_discount", "discount", "price", "start"],
            width=18,
            state="readonly",
        ).pack(side="left", padx=(4, 0))

        watch = ttk.LabelFrame(root, text="Sledované hry (název ságy / titul; volitelně ;min%)")
        watch.pack(fill="both", expand=True, **pad)
        hint = ttk.Label(
            watch,
            text="Hledá Steam/GOG/Rockstar/Epic/Battle.net (+ Amazon/Ubisoft best-effort). DLC pod rodičem.",
            style="Hint.TLabel",
        )
        hint.pack(anchor="w", padx=_INSET, pady=(6, 0))
        wopts = ttk.Frame(watch)
        wopts.pack(fill="x", padx=_INSET, pady=(4, 0))
        self.watch_include_dlc = tk.BooleanVar(value=bool(self.cfg.get("watch_include_dlc", True)))
        ttk.Checkbutton(
            wopts,
            text="Hledat i DLC / datadisky pod sledovanou hrou",
            variable=self.watch_include_dlc,
        ).pack(side="left")
        self.watch_text = tk.Text(watch, height=6, wrap="word")
        self.watch_text.pack(fill="both", expand=True, padx=_INSET, pady=6)
        lines = []
        for w in self.cfg.get("watchlist") or []:
            title = w.get("title") or ""
            pct = w.get("min_discount_pct")
            lines.append(f"{title};{pct}" if pct is not None else title)
        if lines:
            self.watch_text.insert("1.0", "\n".join(lines))

        btns = ttk.Frame(root)
        btns.pack(fill="x", **pad)
        ttk.Button(btns, text="Uložit nastavení", command=self.save_settings).pack(side="left")
        ttk.Label(
            btns,
            text="Battle.net = katalog (ceny list); Ubisoft/Amazon best-effort.",
        ).pack(side="left", padx=10)

    def collect_config(self) -> dict:
        cfg = load_config()
        cfg["times_per_day"] = int(self.times_var.get())
        cfg["notify_hour"] = int(self.hour_var.get())
        cfg["notify_free"] = bool(self.notify_free.get())
        cfg["notify_upcoming"] = bool(self.notify_upcoming.get())
        cfg["notify_sale"] = bool(self.notify_sale.get())
        cfg["notify_watch"] = bool(self.notify_watch.get())
        cfg["notify_max_items"] = max(1, min(12, int(self.notify_max_items.get())))
        cfg["notify_show_store"] = bool(self.notify_show_store.get())
        cfg["notify_show_price"] = bool(self.notify_show_price.get())
        cfg["notify_show_discount"] = bool(self.notify_show_discount.get())
        cfg["notify_watch_sale_only"] = bool(self.notify_watch_sale_only.get())
        cfg["notify_include_dlc"] = bool(self.notify_include_dlc.get())
        cfg["watch_include_dlc"] = bool(self.watch_include_dlc.get())
        cfg["sources"] = {k: bool(v.get()) for k, v in self.source_vars.items()}
        cfg["mode"] = self.mode_var.get()
        cfg["show_upcoming"] = bool(self.show_upcoming.get())
        cfg["min_discount_pct"] = int(self.min_pct.get())
        raw_max = self.max_price_var.get().strip()
        cfg["max_price"] = float(raw_max.replace(",", ".")) if raw_max else None
        cfg["price_currency"] = self.price_cur.get()
        cfg["sort"] = self.sort_var.get()
        watchlist = []
        for line in self.watch_text.get("1.0", "end").splitlines():
            line = line.strip()
            if not line:
                continue
            if ";" in line:
                title, pct = line.split(";", 1)
                item = {"title": title.strip()}
                try:
                    item["min_discount_pct"] = int(pct.strip())
                except ValueError:
                    pass
                watchlist.append(item)
            else:
                watchlist.append({"title": line})
        cfg["watchlist"] = watchlist
        return cfg

    def save_settings(self) -> None:
        cfg = self.collect_config()
        save_config(cfg)
        self.cfg = cfg
        try:
            apply_schedule(int(cfg["times_per_day"]), int(cfg["notify_hour"]))
        except Exception as exc:  # noqa: BLE001
            messagebox.showwarning("Plánovač", f"Nastavení uloženo, ale úloha selhala:\n{exc}")
            return
        messagebox.showinfo("Uloženo", "Nastavení her uloženo a plánovač aktualizován.")

    def send_notify_now(self) -> None:
        """Push a Windows toast into the notification center from current filters."""
        self.cfg = self.collect_config()
        save_config(self.cfg)

        def work():
            try:
                deals = self.deals
                if not deals:
                    raw, _errors = fetch_all(
                        self.cfg.get("sources") or {},
                        watchlist=self.cfg.get("watchlist") or [],
                        include_dlc=bool(self.cfg.get("watch_include_dlc", True)),
                    )
                    deals = apply_filters(raw, self.cfg)
                    self.deals = deals
                toastable = for_toast(deals, self.cfg)
                if toastable:
                    free_n = sum(1 for d in toastable if d.is_free)
                    title = f"Hry ve slevě — {len(toastable)}"
                    if free_n:
                        title = f"Hry zdarma / slevy — {len(toastable)}"
                    show_toast(title, format_body(toastable, cfg=self.cfg))
                    self.app.after(0, lambda: self.summary.set(f"Oznámeno: {len(toastable)}"))
                else:
                    show_toast("Pirate Paradise — Hry", "Žádné hry k oznámení podle zapnutých kanálů.")
                    self.app.after(0, lambda: self.summary.set("Oznámeno: 0 (prázdné)"))
            except Exception as exc:  # noqa: BLE001
                self.app.after(0, lambda: messagebox.showerror("Oznámení", str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def refresh(self) -> None:
        if self._busy:
            return
        self._busy = True
        self.summary.set("Načítám…")
        self.cfg = self.collect_config()
        save_config(self.cfg)

        def work():
            try:
                raw, errors = fetch_all(
                    self.cfg.get("sources") or {},
                    watchlist=self.cfg.get("watchlist") or [],
                    include_dlc=bool(self.cfg.get("watch_include_dlc", True)),
                )
                filtered = apply_filters(raw, self.cfg)
                self.app.after(0, lambda: self._show(filtered, errors))
            except Exception as exc:  # noqa: BLE001
                self.app.after(0, lambda: self._fail(str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def _fail(self, msg: str) -> None:
        self._busy = False
        self.summary.set("Chyba")
        messagebox.showerror("Hry ve slevě", msg)

    def _sort_by(self, col: str) -> None:
        if self._sort_col == col:
            self._sort_asc = not self._sort_asc
        else:
            self._sort_col = col
            self._sort_asc = col in {"store", "title", "when", "start", "watch"}
        self._refresh_headings()
        if self.deals:
            self._fill_tree(self.deals)

    def _refresh_headings(self) -> None:
        for c, label in self._col_labels.items():
            mark = ""
            if c == self._sort_col:
                mark = " ▲" if self._sort_asc else " ▼"
            self.tree.heading(c, text=label + mark)

    def _sorted_deals(self, deals: list[Deal]) -> list[Deal]:
        col = self._sort_col
        reverse = not self._sort_asc

        def key(d: Deal):
            if col == "store":
                return d.store.casefold()
            if col == "title":
                return d.title.casefold()
            if col == "discount":
                return d.discount_percent
            if col == "price":
                return (0 if d.is_free else 1, d.final_minor, d.currency)
            if col == "when":
                return 0 if d.timing == "now" else 1
            if col == "start":
                return d.start or ""
            if col == "watch":
                return 0 if d.matched_watch else 1
            return d.title.casefold()

        return sorted(deals, key=key, reverse=reverse)

    def _display_title(self, d: Deal) -> str:
        if d.kind in {"dlc", "bundle"}:
            mark = "DLC" if d.kind == "dlc" else "balíček"
            if d.parent_title:
                return f"  └ [{mark}] {d.title}"
            return f"[{mark}] {d.title}"
        return d.title

    def _fill_tree(self, deals: list[Deal]) -> None:
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        # Keep DLC under their parent when not actively sorting by an unrelated column
        ordered = self._sorted_deals(deals)
        if self._sort_col in {"price", "discount", "watch"} and any(d.kind != "game" for d in deals):
            games = [d for d in ordered if d.kind == "game"]
            children = [d for d in ordered if d.kind != "game"]
            attached: list[Deal] = []
            used: set[str] = set()
            for g in games:
                attached.append(g)
                for c in children:
                    if c.key in used:
                        continue
                    parent = (c.parent_title or "").casefold()
                    if parent and (
                        parent == g.title.casefold()
                        or parent in g.title.casefold()
                        or g.title.casefold() in parent
                    ):
                        attached.append(c)
                        used.add(c.key)
            for c in children:
                if c.key not in used:
                    attached.append(c)
            ordered = attached
        for d in ordered:
            price = d.final_label or f"{d.final_minor/100:.2f} {d.currency}"
            when = "brzy" if d.timing == "upcoming" else "teď"
            mark = "★" if d.matched_watch else ""
            self.tree.insert(
                "",
                "end",
                values=(
                    d.store,
                    self._display_title(d),
                    f"-{d.discount_percent}%",
                    price,
                    when,
                    d.start or "",
                    mark,
                ),
            )

    def _show(self, deals: list[Deal], errors: list[str]) -> None:
        self._busy = False
        self.deals = deals
        self._fill_tree(deals)
        watched = [d for d in deals if d.matched_watch]
        msg = f"Nalezeno: {len(deals)}"
        if watched:
            cheapest = min(watched, key=lambda d: (0 if d.is_free else 1, d.final_minor))
            cprice = cheapest.final_label or f"{cheapest.final_minor/100:.2f} {cheapest.currency}"
            msg += f" | sledované: {len(watched)} (nejlevnější: {cheapest.store} {cprice})"
        if errors:
            msg += f" | chyby: {len(errors)}"
        self.summary.set(msg)

    def open_selected(self) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        vals = self.tree.item(sel[0], "values")
        display = str(vals[1] or "")
        # Strip DLC indent / tags for matching
        bare = display
        for prefix in ("  └ [DLC] ", "  └ [balíček] ", "[DLC] ", "[balíček] "):
            if bare.startswith(prefix):
                bare = bare[len(prefix) :]
                break
        store = str(vals[0] or "").casefold()
        for d in self.deals:
            if d.store.casefold() == store and d.title == bare:
                webbrowser.open(d.url)
                return
        for d in self.deals:
            if d.title == bare or self._display_title(d) == display:
                webbrowser.open(d.url)
                return
