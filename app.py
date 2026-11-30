import argparse
import copy
import json
import os
import shutil
import threading
import time
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

import branding
import engine
import library
import taskbar
import theme
from engine import Item, Listing, Offer, Paused, Stopped, default_offers
from library import AUDIO_EXT
from mods.registry import MODS, TILES, load_app_config, save_app_config, visible_tiles
from names import detect_disc, format_duration, format_eta, format_size, sanitize, unique_path

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "data" / "config.json"
FORMAT_IDS = []
CACHE = APP_DIR / "data" / "cache"
VERSION = MODS["multimedia"]["version"]
APP_MODE = "full"  # full | deals


class Bar(tk.Canvas):
    def __init__(self, parent, height=14):
        super().__init__(parent, height=height, highlightthickness=0, bd=0)
        self.fraction = 0.0
        self.pulse = False
        self.pulse_at = 0.0
        self.trough = "#e4e7eb"
        self.fill = "#5f6e7d"
        self.bind("<Configure>", lambda _event: self.redraw())

    def set_value(self, fraction: float) -> None:
        self.pulse = False
        self.fraction = max(0.0, min(1.0, fraction))
        self.redraw()

    def set_pulse(self, active: bool) -> None:
        self.pulse = active
        if not active:
            self.redraw()

    def tick_pulse(self) -> None:
        if not self.pulse:
            return
        self.pulse_at = (self.pulse_at + 0.04) % 1.0
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        width = max(self.winfo_width(), 1)
        height = max(self.winfo_height(), 1)
        self.create_rectangle(0, 0, width, height, fill=self.trough, outline="")
        if self.pulse:
            chunk = max(24, int(width * 0.2))
            left = int((width + chunk) * self.pulse_at) - chunk
            self.create_rectangle(left, 0, left + chunk, height, fill=self.fill, outline="")
            return
        self.create_rectangle(0, 0, int(width * self.fraction), height, fill=self.fill, outline="")


class HoverTip:
    def __init__(self, widget, text_at, colors, min_length=14):
        self.widget = widget
        self.text_at = text_at
        self.colors = colors
        self.min_length = min_length
        self.tip = None
        self._shown = ""
        widget.bind("<Motion>", self._motion, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _motion(self, event):
        try:
            text = (self.text_at(event) or "").strip()
        except tk.TclError:
            text = ""
        if len(text) < self.min_length:
            self._hide()
            return
        if self.tip is not None and text == self._shown:
            return
        self._hide()
        background, foreground = self.colors()
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tip.wm_geometry(f"+{self.widget.winfo_rootx() + event.x + 14}+{self.widget.winfo_rooty() + event.y + 18}")
        tk.Label(
            tip, text=text, justify="left", background=background, foreground=foreground,
            relief="solid", borderwidth=1, padx=6, pady=3, wraplength=420,
        ).pack()
        self.tip = tip
        self._shown = text

    def _hide(self, _event=None):
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None
            self._shown = ""


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.app_cfg = load_app_config()
        self.config_data = _load_config()
        self.config_data["dark"] = bool(self.app_cfg.get("dark", self.config_data.get("dark")))
        self.config_data["language"] = self.app_cfg.get("language") or self.config_data.get("language", "cs")
        geo = self.app_cfg.get("geometry") or self.config_data.get("geometry") or "900x600"
        self.geometry(geo)
        self.minsize(700, 460)
        self.resizable(True, True)
        if self.config_data.get("zoomed"):
            self.state("zoomed")
        self.option_add("*Font", "{Segoe UI} 11")

        self.cancel = threading.Event()
        self.stop_job = threading.Event()
        self.stop_all = threading.Event()
        self.pause = threading.Event()
        self.queue: list[dict] = []
        self.downloading = False
        self._file_fraction = 0.0
        self._file_cap = 0.08
        self._file_token = 0
        self._file_token_ui = 0
        self._fraction_live = False
        self._creep_job = None
        self._measure_cancel = None
        self._loud_token = 0
        self._taskbar = taskbar.Taskbar()
        self.running = False
        self._filling = False
        self._editor = None
        self.listing: Listing | None = None
        self.items: list[Item] = []
        self.local_files: list[dict] = []
        self.library_root: Path | None = None
        self.cover_file = ""
        self.files_cover = ""
        self.auto_album = ""
        self.auto_artist = ""
        self.auto_album_artist = ""
        self.offers: list[Offer] = default_offers()
        self.dark = tk.BooleanVar(value=bool(self.config_data.get("dark")))
        self.lang = self.config_data.get("language", "cs")
        self.square_var = tk.BooleanVar(value=bool(self.config_data.get("square")))
        self._cover_photo = None
        self._icon_image = None
        self._job_seq = 0
        self.bound_job = None
        self._draft_snapshot = None
        self._viewing_readonly = False
        self._wheel_installed = False
        self.deals_ui = None
        self.app_settings_ui = None
        self.compose_panel = None
        self._theme_colors = {}
        self._bars_ticking = False

        book = ttk.Notebook(self)
        self.book = book
        book.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        self.download_tab = ttk.Frame(book)
        self.files_tab = ttk.Frame(book)
        self.status = tk.StringVar(value=self._tool_status())
        ttk.Label(self, textvariable=self.status, anchor="w").pack(fill="x", padx=12, pady=8)

        mm_on = bool((self.app_cfg.get("mods") or {}).get("multimedia", {}).get("enabled", True))
        if APP_MODE == "full" and mm_on:
            self._build_download()
            self._build_files()

        try:
            from deals.ui import DealsUI
            from deals.migrate import migrate_and_cleanup
            from mods.app_settings import AppSettingsUI

            game_on = bool((self.app_cfg.get("mods") or {}).get("game", {}).get("enabled", True))
            if game_on or APP_MODE == "deals":
                self.deals_ui = DealsUI(self, attach=False)

                def _migrate_once():
                    try:
                        note = migrate_and_cleanup()
                        if "Smazáno" in note or "Smazán" in note:
                            self.status.set(note)
                    except Exception:
                        _log_error()

                self.after(500, _migrate_once)
            self.app_settings_ui = AppSettingsUI(self, on_apply=self._on_app_settings_applied)
        except Exception:
            _log_error()

        self._assemble_tabs()
        self._set_window_title()
        self._apply_theme()
        self._set_icon()
        if self.lang == "en":
            self._apply_language()
        self.protocol("WM_DELETE_WINDOW", self.close)
        if APP_MODE == "full" and mm_on:
            self.after(200, self._check_tools)
            self._bars_ticking = True
            self.after(90, self._tick_bars)
        self.after(120, self._set_title_bar)

    def _apply_theme(self) -> None:
        colors = theme.apply_ttk(self, self.dark.get())
        self._theme_colors = colors
        style = ttk.Style(self)
        bg, fg, field, button, border, hint = (
            colors["bg"], colors["fg"], colors["field"], colors["button"], colors["border"], colors["hint"],
        )
        style.configure("TPanedwindow", background=bg)
        style.configure("Sash", background=border, sashthickness=6)
        style.configure("Album.TLabel", background=bg, foreground=fg, font=("Segoe UI", 12))
        style.configure("Album.TEntry", fieldbackground=field, foreground=fg, bordercolor=border, font=("Segoe UI", 13), padding=(6, 6))
        style.configure(
            "Album.TCombobox",
            fieldbackground=field, background=button, foreground=fg, bordercolor=border, arrowcolor=fg,
            font=("Segoe UI", 13), padding=(6, 6),
        )
        style.map("Album.TCombobox", fieldbackground=[("readonly", field)], foreground=[("readonly", fg)])
        self._color_queue(field, fg, colors["selected"])
        self._color_form(bg)
        self._bar_colors = (colors["trough"], colors["fill"])
        self._paint_bars()
        for tree in (getattr(self, "tree", None), getattr(self, "files_tree", None)):
            if tree is not None:
                tree.tag_configure("bad", foreground=hint)
        theme.paint_text_widgets(self, colors)
        canvas = getattr(self, "files_scroll", None)
        if canvas is not None:
            try:
                canvas.configure(background=colors["bg"])
            except tk.TclError:
                pass
        self._set_title_bar()

    def _set_window_title(self) -> None:
        mods = (self.app_cfg.get("mods") or {})
        parts = []
        if APP_MODE == "deals" or (mods.get("game") or {}).get("enabled"):
            if APP_MODE == "deals" or not (mods.get("multimedia") or {}).get("enabled"):
                self.title(MODS["game"]["title"])
                return
        if (mods.get("multimedia") or {}).get("enabled", True) and APP_MODE == "full":
            parts.append(f"Multimedia v{MODS['multimedia']['version']}")
        if (mods.get("game") or {}).get("enabled") and self.deals_ui is not None:
            parts.append(f"Game v{MODS['game']['version']}")
        if parts:
            self.title("Pirate Paradise — " + " + ".join(parts))
        else:
            self.title(f"Pirate Paradise {VERSION}")

    def _assemble_tabs(self) -> None:
        book = self.book
        try:
            while book.tabs():
                book.forget(0)
        except tk.TclError:
            pass
        lang = self.lang
        for tid in visible_tiles(self.app_cfg):
            if APP_MODE == "deals" and tid in ("download", "local"):
                continue
            if tid == "download":
                if self.download_tab.winfo_children():
                    book.add(self.download_tab, text="Download" if lang == "en" else "Stáhnout")
            elif tid == "local":
                if self.files_tab.winfo_children():
                    book.add(self.files_tab, text="Local media" if lang == "en" else "Lokální média")
            elif tid == "deals" and self.deals_ui is not None:
                book.add(self.deals_ui.deals_tab, text="Games on sale" if lang == "en" else "Hry ve slevě")
            elif tid == "deals_settings" and self.deals_ui is not None:
                book.add(self.deals_ui.settings_tab, text="Game alerts" if lang == "en" else "Nastavení her")
            elif tid == "app_settings" and self.app_settings_ui is not None:
                book.add(self.app_settings_ui.frame, text="App settings" if lang == "en" else "Nastavení aplikace")
        if APP_MODE == "deals" and self.deals_ui is not None and not book.tabs():
            book.add(self.deals_ui.deals_tab, text="Hry ve slevě")
            book.add(self.deals_ui.settings_tab, text="Nastavení her")

    def _on_app_settings_applied(self, cfg: dict) -> None:
        """Rebuild tab order/visibility + look. Never stop downloads / compose jobs."""
        prev_lang = self.lang
        self.app_cfg = cfg
        self.dark.set(bool(cfg.get("dark")))
        self.lang = cfg.get("language") or "cs"
        mm_on = bool((cfg.get("mods") or {}).get("multimedia", {}).get("enabled", True))
        game_on = bool((cfg.get("mods") or {}).get("game", {}).get("enabled", True))
        # Lazy-create missing UIs only — never rebuild existing (keeps queue/state)
        if APP_MODE == "full" and mm_on and not self.download_tab.winfo_children():
            self._build_download()
            self._build_files()
            self.after(200, self._check_tools)
            if not getattr(self, "_bars_ticking", False):
                self._bars_ticking = True
                self.after(90, self._tick_bars)
        if game_on and self.deals_ui is None:
            try:
                from deals.ui import DealsUI

                self.deals_ui = DealsUI(self, attach=False)
            except Exception:
                _log_error()
        # Remember selected tab text if possible
        selected_text = None
        try:
            selected_text = self.book.tab(self.book.select(), "text")
        except tk.TclError:
            pass
        self._assemble_tabs()
        if selected_text:
            try:
                for index in range(self.book.index("end")):
                    if self.book.tab(index, "text") == selected_text:
                        self.book.select(index)
                        break
            except tk.TclError:
                pass
        self._set_window_title()
        self._apply_theme()
        if self.lang != prev_lang or self.lang == "en":
            self._apply_language()

    def _set_title_bar(self) -> None:
        try:
            import ctypes
            hwnd = taskbar.root_hwnd(self)
            if not hwnd:
                return
            dwm = ctypes.windll.dwmapi
            dark = ctypes.c_int(1 if self.dark.get() else 0)
            for attribute in (20, 19):
                dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(dark), ctypes.sizeof(dark))
            if self.dark.get():
                caption = ctypes.c_int(0x00141210)
                text = ctypes.c_int(0x00E8EAED)
                dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption), ctypes.sizeof(caption))
                dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(caption), ctypes.sizeof(caption))
                dwm.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(text), ctypes.sizeof(text))
        except Exception:
            _log_error()

    def _color_queue(self, background: str, foreground: str, selected: str) -> None:
        queue = getattr(self, "queue_list", None)
        if queue is None:
            return
        queue.configure(background=background, foreground=foreground, selectbackground=selected, selectforeground=foreground)

    def _color_form(self, background: str) -> None:
        canvas = getattr(self, "form_canvas", None)
        if canvas is not None:
            canvas.configure(background=background)

    def _paint_bars(self) -> None:
        trough, fill = getattr(self, "_bar_colors", ("#b7bcc2", "#5c656e"))
        for bar in (getattr(self, "file_bar", None), getattr(self, "queue_bar", None)):
            if bar is None:
                continue
            bar.trough = trough
            bar.fill = fill
            bar.configure(bg=trough)
            bar.redraw()

    def _tick_bars(self) -> None:
        bar = getattr(self, "file_bar", None)
        if bar is not None and bar.pulse:
            bar.tick_pulse()
        self.after(90, self._tick_bars)

    def _set_icon(self) -> None:
        path = APP_DIR / "icon.ico"
        png = APP_DIR / "icon.png"
        branding.write_icon(path, png)
        self._icon_image = tk.PhotoImage(file=str(png))
        try:
            self.iconphoto(True, self._icon_image)
        except Exception:
            _log_error()
        self.after(50, self._set_hwnd_icon)

    def _set_hwnd_icon(self) -> None:
        path = APP_DIR / "icon.ico"
        if not path.exists():
            return
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = taskbar.root_hwnd(self)
            if not hwnd:
                return
            big = user32.LoadImageW(None, str(path), 1, 32, 32, 0x10)
            small = user32.LoadImageW(None, str(path), 1, 16, 16, 0x10)
            if big:
                user32.SendMessageW(hwnd, 0x80, 1, big)
            if small:
                user32.SendMessageW(hwnd, 0x80, 0, small)
        except Exception:
            _log_error()
        try:
            self.iconbitmap(default=str(path))
        except Exception:
            try:
                self.iconbitmap(str(path))
            except Exception:
                _log_error()

    def _refresh_cover_preview(self) -> None:
        if not self.cover_file:
            self.cover_preview.configure(image="")
            self._cover_photo = None
            return
        try:
            from PIL import Image, ImageTk

            image = library.fit_cover(Image.open(self.cover_file).convert("RGB"), self.square_var.get())
            image.thumbnail((72, 72))
            self._cover_photo = ImageTk.PhotoImage(image)
            self.cover_preview.configure(image=self._cover_photo)
        except Exception:
            _log_error()

    def _apply_language(self) -> None:
        table = CS_EN if self.lang == "en" else {value: key for key, value in CS_EN.items()}

        def walk(widget) -> None:
            for child in widget.winfo_children():
                try:
                    text = child.cget("text")
                except tk.TclError:
                    text = ""
                if text in table:
                    child.configure(text=table[text])
                walk(child)

        walk(self)
        self._set_window_title()
        if APP_MODE == "full" and getattr(self, "tree", None) is not None:
            self._refresh_queue_label()
            self._show_offer_labels()
            self._show_release_values()
            self.on_format()
            for tree in (getattr(self, "tree", None), getattr(self, "files_tree", None)):
                if tree is None:
                    continue
                for column in tree["columns"]:
                    current = tree.heading(column, "text")
                    if current in table:
                        tree.heading(column, text=table[current])
        try:
            for index in range(self.book.index("end")):
                current = self.book.tab(index, "text")
                if current in table:
                    self.book.tab(index, text=table[current])
        except tk.TclError:
            pass

    def _tool_status(self) -> str:
        if APP_MODE == "deals":
            return "Režim Hry ve slevě."
        if engine.find_ffmpeg():
            return "Připraveno."
        return "Chybí ffmpeg. Bez něj nepůjde MP3, MP4 ani 4K. winget install Gyan.FFmpeg"

    def _check_tools(self) -> None:
        if engine.find_ffmpeg():
            engine.ensure_ffmpeg_on_path(engine.find_ffmpeg())
            return
        self.status.set("Instaluji ffmpeg…")
        threading.Thread(target=self._install_ffmpeg, daemon=True).start()

    def _install_ffmpeg(self) -> None:
        try:
            subprocess_install()
        except Exception:
            _log_error()
        ffmpeg = engine.find_ffmpeg()
        engine.ensure_ffmpeg_on_path(ffmpeg)

        def done():
            if ffmpeg:
                self.status.set("ffmpeg je nainstalovaný.")
            else:
                self.status.set("ffmpeg se nepodařilo doinstalovat. Příkaz: winget install Gyan.FFmpeg")

        self.after(0, done)

    def close(self) -> None:
        if self.downloading or self.running:
            stay = messagebox.askyesno("Pirate Paradise", "Stahování ještě běží. Přerušit a zavřít?")
            if not stay:
                return
        self.stop_all.set()
        self.stop_job.set()
        self.pause.clear()
        if self._measure_cancel is not None:
            self._measure_cancel.set()
        self._taskbar_progress(None, taskbar.TBPF_NOPROGRESS)
        self._save_config()
        self.destroy()

    def _build_download(self) -> None:
        tab = self.download_tab
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)

        top = ttk.Frame(tab)
        top.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 4))
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="Odkaz").grid(row=0, column=0, padx=(0, 6))
        self.url_var = tk.StringVar()
        url = ttk.Entry(top, textvariable=self.url_var)
        url.grid(row=0, column=1, sticky="ew")
        url.bind("<Return>", lambda _event: self.load_url())
        self.load_button = ttk.Button(top, text="Načíst", command=self.load_url)
        self.load_button.grid(row=0, column=2, padx=(6, 0))

        line = ttk.Frame(tab)
        line.grid(row=1, column=0, sticky="ew", padx=8)
        self.playlist_var = tk.BooleanVar(value=self.config_data.get("playlist", True))
        ttk.Checkbutton(line, text="Celý playlist", variable=self.playlist_var).pack(side="left")
        ttk.Button(line, text="Vše", width=6, command=lambda: self.set_checks(True)).pack(side="left", padx=(12, 4))
        ttk.Button(line, text="Nic", width=6, command=lambda: self.set_checks(False)).pack(side="left")
        ttk.Label(line, text="Hledat").pack(side="left", padx=(12, 4))
        self.filter_var = tk.StringVar()
        search = ttk.Entry(line, textvariable=self.filter_var, width=22)
        search.pack(side="left")
        self.filter_var.trace_add("write", lambda *_args: self._apply_filter())
        self.warning_var = tk.StringVar()
        ttk.Label(line, textvariable=self.warning_var, style="Hint.TLabel").pack(side="left", padx=12)

        self.panes = ttk.Panedwindow(tab, orient=tk.VERTICAL)
        self.panes.grid(row=2, column=0, sticky="nsew", padx=8, pady=6)
        table = ttk.Frame(self.panes)
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        columns = ("poradi", "vyber", "nazev", "interpret", "delka", "velikost", "disk", "stav")
        self.tree = ttk.Treeview(table, columns=columns, show="headings", selectmode="browse", height=8)
        headers = {
            "poradi": "#", "vyber": "", "nazev": "Název", "interpret": "Interpret",
            "delka": "Délka", "velikost": "Odhad", "disk": "Disk", "stav": "Stav",
        }
        widths = {"poradi": 36, "vyber": 28, "nazev": 220, "interpret": 110, "delka": 58, "velikost": 64, "disk": 42, "stav": 90}
        for key, heading in headers.items():
            self.tree.heading(key, text=heading)
            self.tree.column(key, width=widths[key], minwidth=28, stretch=key == "nazev", anchor="w")
        self.tree.tag_configure("bad", foreground="#6e6e6e")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<Button-1>", self.on_tree_click)
        self.tree.bind("<Double-1>", self.on_tree_edit)
        self.tree.bind("<space>", self.on_space)
        self.panes.add(table, weight=4)

        holder = ttk.Frame(self.panes)
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        self.form_canvas = tk.Canvas(holder, height=210, highlightthickness=0, bd=0)
        form_scroll = ttk.Scrollbar(holder, orient="vertical", command=self.form_canvas.yview)
        self.form_canvas.configure(yscrollcommand=form_scroll.set)
        self.form_canvas.grid(row=0, column=0, sticky="nsew")
        form_scroll.grid(row=0, column=1, sticky="ns")
        form = ttk.Frame(self.form_canvas)
        self._form_window = self.form_canvas.create_window((0, 0), window=form, anchor="nw")
        form.bind("<Configure>", lambda _event: self.form_canvas.configure(scrollregion=self.form_canvas.bbox("all")))
        self.form_canvas.bind("<Configure>", lambda event: self.form_canvas.itemconfigure(self._form_window, width=event.width))
        self._form_inner = form
        form.columnconfigure(0, weight=1)
        form.columnconfigure(1, weight=1)
        self.after(50, self._install_wheel_scroll)

        file_box = ttk.LabelFrame(form, text="Soubor")
        file_box.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 6))
        kind = ttk.Frame(file_box)
        kind.pack(fill="x", padx=8, pady=(6, 2))
        self.kind_var = tk.StringVar(value=self.config_data.get("kind", "tracks"))
        for value, label in (("tracks", "Skladby"), ("album", "Album"), ("audiobook", "Audiokniha")):
            ttk.Radiobutton(kind, text=label, value=value, variable=self.kind_var, command=self.on_kind).pack(side="left", padx=(0, 10))
        pick = ttk.Frame(file_box)
        pick.pack(fill="x", padx=8, pady=2)
        pick.columnconfigure(1, weight=1)
        ttk.Label(pick, text="Formát").grid(row=0, column=0, sticky="w")
        self.format_box = ttk.Combobox(pick, state="readonly", values=self._offer_labels())
        self.format_box.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        self.format_box.bind("<<ComboboxSelected>>", lambda _event: self.on_format())
        # Kept for config compatibility; UI radios removed (formát se volí přímo)
        self.player_var = tk.StringVar(value=_saved_player(self.config_data))
        self.loud_var = tk.BooleanVar(value=self.config_data.get("loudness", True))
        self.denoise_var = tk.BooleanVar(value=_denoise_enabled(self.config_data.get("denoise", False)))
        self.gain = tk.DoubleVar(value=float(self.config_data.get("gain", 0)))
        self.gain_var = tk.StringVar(value=_gain_text(self.gain.get()))
        self.source_loud_var = tk.StringVar(value="")
        self._denoise_checks: list[ttk.Checkbutton] = []
        sound = self._build_audio_fx_block(file_box, primary=True, show_lufs=True)
        sound.pack(fill="x", padx=8, pady=(4, 2))
        # Under convert/loudness so they stay visible when the window is narrow
        opts = ttk.Frame(file_box)
        opts.pack(fill="x", padx=8, pady=(0, 6))
        self.numbers_var = tk.BooleanVar(value=self.config_data.get("numbers", True))
        ttk.Checkbutton(opts, text="Číslovat", variable=self.numbers_var, command=self.refresh_sizes).pack(side="left")
        self.skip_var = tk.BooleanVar(value=self.config_data.get("skip", True))
        ttk.Checkbutton(opts, text="Přeskočit hotové", variable=self.skip_var).pack(side="left", padx=(12, 0))

        meta = ttk.LabelFrame(form, text="Údaje alba")
        meta.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=(0, 6))
        meta.columnconfigure(1, weight=1)
        meta.columnconfigure(3, weight=1)
        self.album_var = tk.StringVar()
        self.artist_var = tk.StringVar()
        self.album_artist_var = tk.StringVar()
        self.year_var = tk.StringVar()
        self.genre_var = tk.StringVar()
        self.narrator_var = tk.StringVar()
        self.release_var = tk.StringVar()
        self.label_var = tk.StringVar()
        self.subgenre_var = tk.StringVar()
        self.language_var = tk.StringVar()
        self.disc_hint = tk.StringVar()
        # Same field order as Lokální média
        self._field(meta, "Album", self.album_var, 0, 0)
        self._field(meta, "Hlavní interpret", self.album_artist_var, 0, 2)
        self._field(meta, "Datum", self.year_var, 1, 0)
        self._field(meta, "Žánr", self.genre_var, 1, 2)
        self._field(meta, "Subžánr", self.subgenre_var, 2, 0)
        self._field(meta, "Vydavatelství", self.label_var, 2, 2)
        self._field(meta, "Jazyk", self.language_var, 3, 0)
        self.release_label = ttk.Label(meta, text="Typ vydání", style="Album.TLabel")
        self.release_label.grid(row=3, column=2, sticky="w", padx=(8, 4), pady=3)
        self.release_box = ttk.Combobox(
            meta, textvariable=self.release_var, state="readonly", style="Album.TCombobox",
            values=self._release_values(),
        )
        self.release_box.grid(row=3, column=3, sticky="ew", padx=(0, 8), pady=3)
        self._field(meta, "Interpret skladby", self.artist_var, 4, 0)
        self._field(meta, "Vypravěč", self.narrator_var, 4, 2)
        ttk.Label(meta, textvariable=self.disc_hint).grid(row=5, column=0, columnspan=4, sticky="w", padx=8)
        cover = ttk.Frame(meta)
        cover.grid(row=6, column=0, columnspan=4, sticky="ew", padx=8, pady=(2, 8))
        self.cover_mode = tk.StringVar(value="one")
        ttk.Radiobutton(cover, text="Jeden obal", value="one", variable=self.cover_mode).pack(side="left")
        ttk.Radiobutton(cover, text="Miniatura videa", value="each", variable=self.cover_mode).pack(side="left", padx=(8, 0))
        ttk.Checkbutton(cover, text="Oříznout na čtverec", variable=self.square_var, command=self._refresh_cover_preview).pack(side="left", padx=(8, 0))
        ttk.Button(cover, text="Ze souboru…", command=self.pick_cover).pack(side="left", padx=(8, 0))
        self.cover_var = tk.StringVar()
        ttk.Label(cover, textvariable=self.cover_var).pack(side="left", padx=6)
        self.cover_preview = ttk.Label(cover)
        self.cover_preview.pack(side="left")
        link = ttk.Frame(meta)
        link.grid(row=7, column=0, columnspan=4, sticky="ew", padx=8, pady=(0, 8))
        link.columnconfigure(1, weight=1)
        ttk.Label(link, text="Obal z odkazu").grid(row=0, column=0, padx=(0, 6))
        self.cover_url = tk.StringVar()
        ttk.Entry(link, textvariable=self.cover_url).grid(row=0, column=1, sticky="ew")
        ttk.Button(link, text="Vložit", command=self.cover_from_url).grid(row=0, column=2, padx=(6, 0))

        place = ttk.Frame(form)
        place.grid(row=1, column=0, columnspan=2, sticky="ew")
        place.columnconfigure(1, weight=1)
        ttk.Label(place, text="Složka").grid(row=0, column=0, padx=(0, 6))
        self.folder_var = tk.StringVar(value=self.config_data.get("folder") or r"C:\Music")
        self.folder_entry = ttk.Entry(place, textvariable=self.folder_var)
        self.folder_entry.grid(row=0, column=1, sticky="ew")
        ttk.Button(place, text="Vybrat", command=self.pick_folder).grid(row=0, column=2, padx=(6, 0))
        ttk.Button(place, text="Otevřít složku", command=self.open_folder).grid(row=0, column=3, padx=(6, 0))
        self.estimate_var = tk.StringVar(value="Nejdřív načti odkaz.")
        ttk.Label(place, textvariable=self.estimate_var).grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 2))
        self.hint_var = tk.StringVar()
        self.hint_label = ttk.Label(place, textvariable=self.hint_var, wraplength=520, justify="left")
        self.hint_label.grid(row=2, column=0, columnspan=3, sticky="ew")
        self.count_var = tk.StringVar(value="0 / 0")
        ttk.Label(place, textvariable=self.count_var).grid(row=3, column=0, columnspan=3, sticky="w", pady=(2, 0))
        self.file_bar = Bar(place)
        self.file_bar.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(4, 3))
        self.queue_bar = Bar(place)
        self.queue_bar.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(0, 6))
        buttons = ttk.Frame(place)
        buttons.grid(row=6, column=0, columnspan=3, sticky="w")
        self.download_button = ttk.Button(buttons, text="Stáhnout", command=self.start_download)
        self.download_button.pack(side="left")
        self.queue_button = ttk.Button(buttons, text="Do fronty", command=self.add_to_queue)
        self.queue_button.pack(side="left", padx=(6, 0))
        self.pause_button = ttk.Button(buttons, text="Pozastavit", command=self.toggle_pause)
        self.pause_button.pack(side="left", padx=(6, 0))
        self.cancel_button = ttk.Button(buttons, text="Zrušit", command=self.stop_current)
        self.cancel_button.pack(side="left", padx=(6, 0))
        self.retry_button = ttk.Button(buttons, text="Znovu nepovedené", command=self.retry_failed)
        self.retry_button.pack(side="left", padx=(6, 0))
        self.queue_list = tk.Listbox(place, height=3, activestyle="none")
        self.queue_list.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        self.queue_list.bind("<<ListboxSelect>>", self._on_queue_select)
        qnav = ttk.Frame(place)
        qnav.grid(row=7, column=3, sticky="ns", padx=(6, 0), pady=(6, 0))
        place.bind("<Configure>", self._on_place_resize, add="+")
        ttk.Button(qnav, text="▲", width=3, command=self.queue_move_up).pack(pady=(0, 2))
        ttk.Button(qnav, text="▼", width=3, command=self.queue_move_down).pack(pady=(0, 2))
        ttk.Button(qnav, text="Zpět", width=5, command=self.return_to_draft).pack()
        self.cancel_button.state(["disabled"])
        self.pause_button.state(["disabled"])
        self.retry_button.state(["disabled"])
        self.download_button.state(["disabled"])
        self.queue_button.state(["disabled"])
        self._select_saved_offer()
        self.on_format()
        self._attach_tips()
        self.panes.add(holder, weight=2)
        self.after(250, self._place_sash)

    def _field(self, parent, label: str, var: tk.StringVar, row: int, column: int) -> None:
        ttk.Label(parent, text=label, style="Album.TLabel").grid(row=row, column=column, sticky="w", padx=(8, 4), pady=4)
        ttk.Entry(parent, textvariable=var, style="Album.TEntry").grid(row=row, column=column + 1, sticky="ew", padx=(0, 8), pady=4)

    def _build_audio_fx_block(self, parent, *, primary: bool, show_lufs: bool) -> ttk.Frame:
        """Stacked rows so controls stay visible in narrow windows; shared vars with download."""
        wrap = ttk.Frame(parent)
        row1 = ttk.Frame(wrap)
        row1.pack(fill="x")
        loud = ttk.Checkbutton(row1, text="Srovnat hlasitost", variable=self.loud_var, command=self.on_format)
        loud.pack(side="left")
        denoise = ttk.Checkbutton(row1, text="Odšumit", variable=self.denoise_var, command=self.on_format)
        denoise.pack(side="left", padx=(12, 0))
        self._denoise_checks.append(denoise)

        row2 = ttk.Frame(wrap)
        row2.pack(fill="x", pady=(4, 0))
        ttk.Label(row2, text="Hlasitost").pack(side="left")
        gain = ttk.Scale(row2, from_=-12, to=12, variable=self.gain, command=self.on_gain, length=130)
        gain.pack(side="left", padx=(6, 4), fill="x", expand=True)
        ttk.Label(row2, textvariable=self.gain_var, width=7).pack(side="left")
        if show_lufs:
            ttk.Label(row2, textvariable=self.source_loud_var).pack(side="left", padx=(8, 0))

        if primary:
            self.loud_check = loud
            self.denoise_check = denoise
            self.gain_scale = gain
        return wrap

    def _on_place_resize(self, event=None) -> None:
        label = getattr(self, "hint_label", None)
        place = event.widget if event is not None else None
        if label is None or place is None:
            return
        width = max(200, place.winfo_width() - 16)
        try:
            label.configure(wraplength=width)
        except tk.TclError:
            pass

    def _build_files(self) -> None:
        tab = self.files_tab
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(1, weight=1)
        bar = ttk.Frame(tab)
        bar.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 4))
        ttk.Button(bar, text="Vybrat soubory", command=self.pick_audio_files).pack(side="left")
        ttk.Button(bar, text="Vybrat složku", command=self.pick_audio_folder).pack(side="left", padx=6)
        self.files_info = tk.StringVar(value="Vyber soubory nebo složku.")
        ttk.Label(bar, textvariable=self.files_info).pack(side="left", padx=8)

        panes = ttk.Panedwindow(tab, orient=tk.VERTICAL)
        panes.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self.files_panes = panes

        table = ttk.Frame(panes)
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        columns = ("soubor", "nazev", "interpret", "album", "stopa", "format")
        self.files_tree = ttk.Treeview(table, columns=columns, show="headings", selectmode="browse", height=8)
        headers = {
            "soubor": "Soubor", "nazev": "Název", "interpret": "Interpret",
            "album": "Album", "stopa": "Stopa", "format": "Formát",
        }
        widths = {"soubor": 150, "nazev": 220, "interpret": 130, "album": 130, "stopa": 52, "format": 180}
        for key, heading in headers.items():
            self.files_tree.heading(key, text=heading)
            self.files_tree.column(key, width=widths[key], stretch=key in {"nazev", "format"}, anchor="w")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.files_tree.yview)
        self.files_tree.configure(yscrollcommand=scroll.set)
        self.files_tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.files_tree.bind("<Double-1>", self.on_files_edit)
        panes.add(table, weight=1)

        # Bottom: scrollable area so metadata + compose buttons stay reachable
        bottom = ttk.Frame(panes)
        bottom.columnconfigure(0, weight=1)
        bottom.rowconfigure(0, weight=1)
        canvas = tk.Canvas(bottom, highlightthickness=0, bd=0)
        vscroll = ttk.Scrollbar(bottom, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vscroll.set)
        canvas.grid(row=0, column=0, sticky="nsew")
        vscroll.grid(row=0, column=1, sticky="ns")
        inner = ttk.Frame(canvas)
        inner_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.columnconfigure(0, weight=1)

        def _sync_scroll(_event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _sync_width(event):
            canvas.itemconfigure(inner_id, width=event.width)

        inner.bind("<Configure>", _sync_scroll)
        canvas.bind("<Configure>", _sync_width)

        self.files_scroll = canvas
        panes.add(bottom, weight=2)
        self.after(50, self._install_wheel_scroll)

        box = ttk.LabelFrame(inner, text="Společné údaje")
        box.grid(row=0, column=0, sticky="ew", pady=(4, 8))
        box.columnconfigure(1, weight=1)
        box.columnconfigure(3, weight=1)
        self.f_album = tk.StringVar()
        self.f_artist = tk.StringVar()
        self.f_year = tk.StringVar()
        self.f_genre = tk.StringVar()
        self.f_narrator = tk.StringVar()
        self.f_release = tk.StringVar()
        self.f_label = tk.StringVar()
        self.f_subgenre = tk.StringVar()
        self.f_language = tk.StringVar()
        self.f_disc = tk.StringVar()
        self.f_album_hint = tk.StringVar()
        self.f_artist_hint = tk.StringVar()
        self.f_year_hint = tk.StringVar()
        self.f_genre_hint = tk.StringVar()
        self.f_narrator_hint = tk.StringVar()
        self.f_release_hint = tk.StringVar()
        self.f_label_hint = tk.StringVar()
        self.f_subgenre_hint = tk.StringVar()
        self.f_language_hint = tk.StringVar()
        self.f_disc_hint = tk.StringVar()
        self.album_dirty = False
        self.artist_dirty = False
        self.year_dirty = False
        self.genre_dirty = False
        self.narrator_dirty = False
        self.release_dirty = False
        self.label_dirty = False
        self.subgenre_dirty = False
        self.language_dirty = False
        self.disc_dirty = False
        self._watch(self.f_album, "album_dirty")
        self._watch(self.f_artist, "artist_dirty")
        self._watch(self.f_year, "year_dirty")
        self._watch(self.f_genre, "genre_dirty")
        self._watch(self.f_narrator, "narrator_dirty")
        self._watch(self.f_release, "release_dirty")
        self._watch(self.f_label, "label_dirty")
        self._watch(self.f_subgenre, "subgenre_dirty")
        self._watch(self.f_language, "language_dirty")
        self._watch(self.f_disc, "disc_dirty")
        self._shared_field(box, "Album", self.f_album, self.f_album_hint, 0, 0)
        self._shared_field(box, "Hlavní interpret", self.f_artist, self.f_artist_hint, 0, 2)
        self._shared_field(box, "Datum", self.f_year, self.f_year_hint, 1, 0)
        self._shared_field(box, "Žánr", self.f_genre, self.f_genre_hint, 1, 2)
        self._shared_field(box, "Subžánr", self.f_subgenre, self.f_subgenre_hint, 2, 0)
        self._shared_field(box, "Vydavatelství", self.f_label, self.f_label_hint, 2, 2)
        self._shared_field(box, "Jazyk", self.f_language, self.f_language_hint, 3, 0)
        self._shared_field(box, "Typ vydání", self.f_release, self.f_release_hint, 3, 2)
        self._shared_field(box, "Disk", self.f_disc, self.f_disc_hint, 4, 0)
        self._shared_field(box, "Vypravěč", self.f_narrator, self.f_narrator_hint, 4, 2)

        fx = ttk.LabelFrame(inner, text="Úprava zvuku")
        fx.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self._build_audio_fx_block(fx, primary=False, show_lufs=False).pack(fill="x", padx=8, pady=6)

        actions = ttk.Frame(box)
        actions.grid(row=5, column=0, columnspan=4, sticky="ew", padx=8, pady=(2, 8))
        ttk.Button(actions, text="Obal…", command=self.pick_files_cover).pack(side="left")
        self.files_cover_var = tk.StringVar()
        ttk.Label(actions, textvariable=self.files_cover_var).pack(side="left", padx=6)
        self.rename_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(actions, text="Přejmenovat i soubory", variable=self.rename_var).pack(side="left", padx=(12, 0))
        ttk.Checkbutton(actions, text="Oříznout obal na čtverec", variable=self.square_var).pack(side="left", padx=(8, 0))
        self.write_button = ttk.Button(actions, text="Zapsat do souborů", command=self.write_files)
        self.write_button.pack(side="right")
        self.restore_button = ttk.Button(actions, text="Vrátit poslední zálohu", command=self.restore_files)
        self.restore_button.pack(side="right", padx=(0, 6))
        HoverTip(self.files_tree, lambda event: self._cell_text(self.files_tree, event), self._tip_colors)

        try:
            from compose_ui import ComposePanel

            self.compose_panel = ComposePanel(inner, self)
            self.compose_panel.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        except Exception:
            _log_error()
        self.after(100, _sync_scroll)

    def _tip_colors(self) -> tuple[str, str]:
        if self.dark.get():
            return "#2a3036", "#e8eaed"
        return "#e4e6e9", "#1c1e21"

    def _attach_tips(self) -> None:
        colors = self._tip_colors
        HoverTip(self.tree, lambda event: self._cell_text(self.tree, event), colors)
        HoverTip(self.format_box, lambda _event: self.format_box.get(), colors, 8)
        HoverTip(self.release_box, lambda _event: self.release_box.get(), colors, 4)
        HoverTip(self.queue_list, self._queue_tip, colors, 8)
        HoverTip(self.folder_entry, lambda _event: self.folder_var.get(), colors, 8)
        HoverTip(self.cover_preview, lambda _event: self.cover_var.get(), colors, 8)

    def _cell_text(self, tree, event) -> str:
        row = tree.identify_row(event.y)
        column = tree.identify_column(event.x)
        if not row or not column or not column.startswith("#"):
            return ""
        values = tree.item(row, "values")
        index = int(column[1:]) - 1
        if index < 0 or index >= len(values):
            return ""
        return str(values[index])

    def _queue_tip(self, event) -> str:
        index = self.queue_list.nearest(event.y)
        if index < 0 or index >= self.queue_list.size():
            return ""
        box = self.queue_list.bbox(index)
        if not box or event.y < box[1] or event.y > box[1] + box[3]:
            return ""
        return self.queue_list.get(index)

    def _shared_field(self, parent, label, var, hint, row, column) -> None:
        ttk.Label(parent, text=label, style="Album.TLabel").grid(row=row, column=column, sticky="w", padx=(8, 4), pady=4)
        holder = ttk.Frame(parent)
        holder.grid(row=row, column=column + 1, sticky="ew", padx=(0, 8), pady=4)
        holder.columnconfigure(0, weight=1)
        ttk.Entry(holder, textvariable=var, style="Album.TEntry").grid(row=0, column=0, sticky="ew")
        ttk.Label(holder, textvariable=hint, style="Hint.TLabel", width=8).grid(row=0, column=1, padx=(6, 0))

    def _watch(self, var: tk.StringVar, flag: str) -> None:
        def changed(*_args):
            if not self._filling:
                setattr(self, flag, True)

        var.trace_add("write", changed)

    def current_offer(self) -> Offer:
        index = self.format_box.current()
        if index < 0 or index >= len(self.offers):
            return self.offers[0]
        return self.offers[index]

    def _select_saved_offer(self) -> None:
        saved = self.config_data.get("format", "mp3")
        index = next((i for i, offer in enumerate(self.offers) if offer.key == saved), None)
        if index is None:
            index = next((i for i, offer in enumerate(self.offers) if offer.key == "mp3"), 0)
        self.format_box.current(index)

    def set_offers(self, offers: list[Offer]) -> None:
        if not offers:
            offers = default_offers()
        self.offers = offers
        self._show_offer_labels()
        self._apply_player()

    def _apply_player(self) -> None:
        if not getattr(self, "offers", None) or not hasattr(self, "format_box"):
            return
        offer = engine.choose_for_player(self.offers, self.player_var.get(), self.kind_var.get())
        index = next((i for i, item in enumerate(self.offers) if item.key == offer.key), 0)
        self.format_box.current(index)
        self.on_format()

    def on_format(self) -> None:
        offer = self.current_offer()
        # Audio downloads (incl. beze změny): loudness / denoise / gain available
        audio = not offer.video
        state = "!disabled" if audio else "disabled"
        self.loud_check.state([state])
        for check in getattr(self, "_denoise_checks", []) or [getattr(self, "denoise_check", None)]:
            if check is not None:
                check.state([state])
        self.gain_scale.state([state])
        text = self._phrase(offer.hint)
        height = self.listing.source_height if self.listing else None
        if height and offer.video:
            text += f" Na serveru je až {height}p."
        self.hint_var.set(text)
        self.refresh_sizes()

    def on_kind(self) -> None:
        if self.kind_var.get() in ("album", "audiobook"):
            self.numbers_var.set(True)
        if not self._filling:
            self._apply_player()
        else:
            self.refresh_sizes()

    def on_gain(self, value) -> None:
        self.gain_var.set(_gain_text(float(value)))

    def pick_folder(self) -> None:
        current = self.folder_var.get().strip() or r"C:\Music"
        chosen = filedialog.askdirectory(initialdir=current if Path(current).exists() else str(Path.home()))
        if chosen:
            self.folder_var.set(chosen)
            self.refresh_sizes()

    def pick_cover(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Obal",
            filetypes=[("Obrázky", "*.jpg *.jpeg *.png *.webp"), ("Vše", "*.*")],
        )
        if not chosen:
            return
        self.cover_file = chosen
        self.cover_mode.set("one")
        self.cover_var.set(Path(chosen).name)
        self._refresh_cover_preview()

    def cover_from_url(self) -> None:
        url = self.cover_url.get().strip()
        if not url.startswith(("http://", "https://")):
            self.status.set(self._tr("Odkaz na obal má začínat na http.", "The cover link has to start with http."))
            return
        self.status.set(self._tr("Stahuji obal…", "Downloading the cover…"))

        def work() -> None:
            saved = engine.fetch_thumbnail(url, CACHE)
            if saved is None:
                self.after(0, lambda: self.status.set(self._tr("Obal z odkazu se nepodařilo stáhnout.", "The cover link could not be downloaded.")))
                return
            target = CACHE / "obal-odkaz.jpg"
            try:
                data = library.prepare_cover(saved, False)
                target.write_bytes(data)
            except Exception:
                _log_error()
                self.after(0, lambda: self.status.set(self._tr("Soubor z odkazu není obrázek.", "The link is not an image.")))
                return
            finally:
                if saved.resolve() != target.resolve():
                    saved.unlink(missing_ok=True)

            def done() -> None:
                self.cover_file = str(target)
                self.cover_mode.set("one")
                self.cover_var.set(self._tr("obal z odkazu", "cover from link"))
                self._refresh_cover_preview()
                self.status.set(self._tr("Obal je připravený.", "The cover is ready."))

            self.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    def load_url(self) -> None:
        if self.running:
            return
        url = self.url_var.get().strip()
        if not url:
            self.status.set("Vlož odkaz.")
            return
        self._finish_editor()
        self.running = True
        self.load_button.state(["disabled"])
        self.status.set("Načítám seznam…")
        whole = self.playlist_var.get()
        threading.Thread(target=self._load_thread, args=(url, whole), daemon=True).start()

    def _load_thread(self, url: str, whole: bool) -> None:
        try:
            listing = engine.list_url(url, whole)
        except Exception as error:
            _log_error()
            self.after(0, lambda: self._load_failed(str(error)))
            return
        self.after(0, lambda: self._show_listing(listing))

    def _load_failed(self, message: str) -> None:
        self.running = False
        self.load_button.state(["!disabled"])
        self.status.set(message)
        messagebox.showerror("Stahování", message)

    def _show_listing(self, listing: Listing) -> None:
        self.running = False
        self.load_button.state(["!disabled"])
        self.bound_job = None
        self._draft_snapshot = None
        self._viewing_readonly = False
        self.listing = listing
        self.items = listing.items
        self.warning_var.set(listing.warning)
        self._fill_auto(self.album_var, "auto_album", listing.album or "")
        self._fill_auto(self.artist_var, "auto_artist", listing.artist or "")
        self._fill_auto(self.album_artist_var, "auto_album_artist", listing.artist or "")
        self.tree.delete(*self.tree.get_children())
        for index, item in enumerate(self.items, start=1):
            if not item.disc:
                item.disc = detect_disc(item.display) or detect_disc(item.title)
            tag = () if item.ok else ("bad",)
            mark = "✓" if item.checked else ""
            self.tree.insert(
                "",
                "end",
                iid=str(index - 1),
                tags=tag,
                values=(index, mark, item.display, item.artist, format_duration(item.duration), "—", item.disc, item.reason or ""),
            )
        self._refresh_disc_hint()
        self._apply_filter()
        self.set_offers(listing.offers or default_offers())
        ok = sum(1 for item in self.items if item.ok)
        self.status.set(f"Načteno {len(self.items)}, ke stažení {ok}.")
        self._start_loudness()

    def _start_loudness(self) -> None:
        if self._measure_cancel is not None:
            self._measure_cancel.set()
        self._loud_token += 1
        token = self._loud_token
        first = next((item for item in self.items if item.ok and item.url), None)
        if first is None or engine.find_ffmpeg() is None:
            self.source_loud_var.set("")
            return
        self.source_loud_var.set(self._tr("měřím hlasitost…", "measuring loudness…"))
        cancel = threading.Event()
        self._measure_cancel = cancel
        threading.Thread(target=self._loud_thread, args=(first.url, token, cancel), daemon=True).start()

    def _loud_thread(self, url: str, token: int, cancel) -> None:
        try:
            value = engine.measure_lufs(url, cancel)
        except Exception:
            _log_error()
            value = None
        self.after(0, lambda: self._show_lufs(value, token))

    def _show_lufs(self, value: float | None, token: int) -> None:
        if token != self._loud_token:
            return
        if value is None:
            self.source_loud_var.set(self._tr("hlasitost odkazu nejde změřit", "the link loudness could not be measured"))
            return
        shown = f"{value:.0f}".replace("-", "−")
        self.source_loud_var.set(self._tr(f"odkaz {shown} LUFS", f"link {shown} LUFS"))

    def _fill_auto(self, var: tk.StringVar, memory: str, value: str) -> None:
        current = var.get().strip()
        previous = getattr(self, memory)
        if current and current != previous:
            return
        self._filling = True
        var.set(value)
        self._filling = False
        setattr(self, memory, value)

    def set_checks(self, selected: bool) -> None:
        for index, item in enumerate(self.items):
            if not item.ok:
                continue
            item.checked = selected
            self.tree.set(str(index), "vyber", "✓" if selected else "")
        self.refresh_sizes()

    def on_tree_click(self, event):
        self._finish_editor()
        row = self.tree.identify_row(event.y)
        column = self.tree.identify_column(event.x)
        if row and column == "#2":
            self._toggle(int(row))
            return "break"

    def on_space(self, _event):
        row = self.tree.focus()
        if row:
            self._toggle(int(row))
        return "break"

    def _toggle(self, index: int) -> None:
        item = self.items[index]
        if not item.ok:
            return
        item.checked = not item.checked
        self.tree.set(str(index), "vyber", "✓" if item.checked else "")
        self.refresh_sizes()

    def on_tree_edit(self, event):
        row = self.tree.identify_row(event.y)
        column = self.tree.identify_column(event.x)
        if not row or column not in {"#3", "#4", "#7"}:
            return
        item = self.items[int(row)]
        if not item.ok:
            return
        if column == "#3":
            self._begin_edit(self.tree, row, "nazev", lambda text: self._rename_item(int(row), text))
        elif column == "#4":
            self._begin_edit(self.tree, row, "interpret", lambda text: self._set_item_artist(int(row), text))
        else:
            self._begin_edit(self.tree, row, "disk", lambda text: self._set_item_disc(int(row), text))

    def _rename_item(self, index: int, text: str) -> None:
        self.items[index].display = text or self.items[index].display

    def _set_item_artist(self, index: int, text: str) -> None:
        self.items[index].artist = text

    def _set_item_disc(self, index: int, text: str) -> None:
        cleaned = "".join(char for char in text if char.isdigit())
        self.items[index].disc = cleaned
        self.tree.set(str(index), "disk", cleaned)
        self._refresh_disc_hint()

    def on_files_edit(self, event):
        row = self.files_tree.identify_row(event.y)
        column = self.files_tree.identify_column(event.x)
        fields = {"#2": "nazev", "#3": "interpret", "#5": "stopa"}
        keys = {"#2": "title", "#3": "artist", "#5": "track"}
        if not row or column not in fields:
            return
        field = fields[column]
        key = keys[column]
        self._begin_edit(self.files_tree, row, field, lambda text, row=row, key=key: self._set_local(int(row), key, text))

    def _set_local(self, index: int, key: str, text: str) -> None:
        self.local_files[index][key] = text

    def _begin_edit(self, tree: ttk.Treeview, row: str, column: str, store) -> None:
        self._finish_editor()
        box = tree.bbox(row, column)
        if not box:
            return
        x, y, width, height = box
        editor = ttk.Entry(tree)
        editor.insert(0, tree.set(row, column))
        editor.select_range(0, "end")
        editor.focus()
        editor.place(x=x, y=y, width=width, height=height)

        def finish(_event=None):
            if self._editor is not editor:
                return
            self._editor = None
            value = editor.get().strip()
            editor.destroy()
            tree.set(row, column, value)
            store(value)

        editor.bind("<Return>", finish)
        editor.bind("<Escape>", lambda _event: self._drop_editor())
        editor.bind("<FocusOut>", finish)
        self._editor = editor

    def _drop_editor(self) -> None:
        editor = self._editor
        self._editor = None
        if editor is not None:
            editor.destroy()

    def _finish_editor(self) -> None:
        editor = self._editor
        if editor is None:
            return
        editor.event_generate("<FocusOut>")

    def refresh_sizes(self) -> None:
        if not self.items:
            self.estimate_var.set("Nejdřív načti odkaz.")
            self.download_button.state(["disabled"])
            return
        offer = self.current_offer()
        total = 0
        known = True
        checked = 0
        for index, item in enumerate(self.items):
            size = engine.estimate_bytes(item.duration, offer) if item.ok else None
            self.tree.set(str(index), "velikost", format_size(size) if item.ok else "—")
            if item.checked and item.ok:
                checked += 1
                if size is None:
                    known = False
                else:
                    total += size
        free = _free_bytes(self.output_folder())
        bits = [f"{len(self.items)} na seznamu", f"{checked} vybraných"]
        skipped = sum(1 for item in self.items if not item.ok)
        if skipped:
            bits.append(f"{skipped} nejde stáhnout")
        height = self.listing.source_height if self.listing else None
        if height:
            bits.append(f"zdroj {height}p")
        if checked and known:
            bits.append(f"odhad {format_size(total)}")
        elif checked:
            bits.append("velikost nejde dopočítat")
        bits.append(f"volno {format_size(free)}")
        self.estimate_var.set(" · ".join(bits))
        fits = not (checked and known and total > free)
        if self.running or checked == 0 or not fits:
            self.download_button.state(["disabled"])
            self.queue_button.state(["disabled"])
        else:
            self.download_button.state(["!disabled"])
            self.queue_button.state(["!disabled"])
        if checked and known and total > free:
            self.status.set("Na disku není dost místa pro tenhle odhad.")

    def output_folder(self) -> Path:
        base = Path(self.folder_var.get().strip() or r"C:\Music")
        album = self.album_var.get().strip()
        if album:
            return base / sanitize(album)
        if self.listing and self.listing.kind == "playlist":
            return base / sanitize(self.listing.title)
        return base

    def start_download(self) -> None:
        if not self._enqueue_current():
            if any(job["state"] == "waiting" for job in self.queue):
                self._ensure_worker()
            return
        self._ensure_worker()

    def add_to_queue(self) -> None:
        self._enqueue_current()

    def _enqueue_current(self) -> bool:
        if self.running:
            return False
        self._finish_editor()
        selected = [copy.copy(item) for item in self.items if item.ok and item.checked]
        if not selected:
            self.status.set(self._tr("Není vybraná žádná položka.", "Nothing is selected."))
            return False
        offer = self.current_offer()
        audio_fx = not offer.video
        denoise_on = bool(self.denoise_var.get()) if audio_fx else False
        needs_ffmpeg = (
            bool(offer.convert or offer.video)
            or (audio_fx and (self.loud_var.get() or denoise_on or abs(self.gain.get()) >= 0.1))
        )
        if needs_ffmpeg and engine.find_ffmpeg() is None:
            messagebox.showerror("Pirate Paradise", "Chybí ffmpeg. Nainstaluj ho příkazem winget install Gyan.FFmpeg a program spusť znovu.")
            return False
        self._save_config()
        kind = self.kind_var.get()
        name = self.album_var.get().strip() or (self.listing.title if self.listing else "") or selected[0].display
        settings = {
            "folder": self.output_folder(),
            "offer": offer,
            "loudness": bool(self.loud_var.get()) if audio_fx else False,
            "denoise": denoise_on,
            "gain": round(self.gain.get()) if audio_fx else 0,
            "numbers": self.numbers_var.get() or kind in ("album", "audiobook"),
            "skip": self.skip_var.get(),
            "kind": kind,
            "artist": self.artist_var.get().strip(),
            "artist_edited": self.artist_var.get().strip() != self.auto_artist,
            "album_artist": self.album_artist_var.get().strip(),
            "album": self.album_var.get().strip(),
            "year": self.year_var.get().strip(),
            "genre": self.genre_var.get().strip(),
            "subgenre": self.subgenre_var.get().strip(),
            "label": self.label_var.get().strip(),
            "language": _language_code(self.language_var.get().strip()),
            "release_type": _release_key(self.release_var.get().strip()),
            "narrator": self.narrator_var.get().strip(),
            "cover_mode": self.cover_mode.get(),
            "cover_file": self.cover_file,
            "square": self.square_var.get(),
        }
        job = {
            "id": self.bound_job,
            "name": name,
            "items": selected,
            "settings": settings,
            "total": len(selected),
            "ok": 0,
            "failed": [],
            "state": "waiting",
        }
        if not self._viewing_readonly and self.bound_job is not None:
            existing = next((item for item in self.queue if item["id"] == self.bound_job and item["state"] == "waiting"), None)
            if existing is not None:
                existing.update(job)
                self.bound_job = None
                self._draft_snapshot = None
                self._refresh_queue_label()
                self.refresh_sizes()
                self.status.set(self._tr(f"Fronta upravena: {name}", f"Queue updated: {name}"))
                return True
        self._job_seq += 1
        job["id"] = self._job_seq
        self.queue.append(job)
        self.bound_job = None
        self._viewing_readonly = False
        self._draft_snapshot = None
        self._refresh_queue_label()
        self.refresh_sizes()
        self.status.set(self._tr(f"Ve frontě: {name}", f"Queued: {name}"))
        return True

    def _place_sash(self) -> None:
        height = self.panes.winfo_height()
        if height > 80:
            self.panes.sashpos(0, max(150, int(height * 0.46)))

    def open_folder(self) -> None:
        folder = Path(self.folder_var.get().strip() or r"C:\Music")
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)

    def _apply_filter(self) -> None:
        text = self.filter_var.get().strip().lower()
        for index, item in enumerate(self.items):
            iid = str(index)
            if not self.tree.exists(iid):
                continue
            show = not text or text in item.display.lower() or text in (item.artist or "").lower()
            if show:
                self.tree.reattach(iid, "", "end")
            else:
                self.tree.detach(iid)

    def _install_wheel_scroll(self) -> None:
        """One global MouseWheel handler — avoids sticky unbind when moving between child widgets."""
        if self._wheel_installed:
            return
        self._wheel_installed = True

        def under(widget, ancestor) -> bool:
            w = widget
            while w is not None:
                if w == ancestor:
                    return True
                w = getattr(w, "master", None)
            return False

        def on_wheel(event):
            if not event.delta:
                return
            try:
                target = self.winfo_containing(event.x_root, event.y_root)
            except tk.TclError:
                return
            form_c = getattr(self, "form_canvas", None)
            files_c = getattr(self, "files_scroll", None)
            form_inner = getattr(self, "_form_inner", None)
            if form_c is not None and (under(target, form_c) or under(target, form_inner)):
                form_c.yview_scroll(int(-event.delta / 120), "units")
                return "break"
            if files_c is not None and under(target, files_c):
                files_c.yview_scroll(int(-event.delta / 120), "units")
                return "break"

        self.bind_all("<MouseWheel>", on_wheel)

    def _visible_queue_jobs(self) -> list[dict]:
        return [job for job in self.queue if job["state"] in {"waiting", "running"} or job["failed"]]

    def _capture_draft(self) -> dict:
        return {
            "items": [copy.copy(item) for item in self.items],
            "offers": list(self.offers),
            "listing": self.listing,
            "bound_job": self.bound_job,
            "url": self.url_var.get() if hasattr(self, "url_var") else "",
            "album": self.album_var.get(),
            "album_artist": self.album_artist_var.get(),
            "artist": self.artist_var.get(),
            "year": self.year_var.get(),
            "genre": self.genre_var.get(),
            "subgenre": self.subgenre_var.get(),
            "label": self.label_var.get(),
            "language": self.language_var.get(),
            "release": self.release_var.get(),
            "narrator": self.narrator_var.get(),
            "kind": self.kind_var.get(),
            "numbers": self.numbers_var.get(),
            "skip": self.skip_var.get(),
            "loudness": self.loud_var.get(),
            "denoise": bool(self.denoise_var.get()),
            "gain": self.gain.get(),
            "cover_mode": self.cover_mode.get(),
            "cover_file": self.cover_file,
            "square": self.square_var.get(),
            "folder": self.folder_var.get(),
            "format_key": self.current_offer().key if self.offers else "mp3",
            "auto_album": self.auto_album,
            "auto_artist": self.auto_artist,
            "auto_album_artist": self.auto_album_artist,
        }

    def _apply_draft(self, snap: dict) -> None:
        self._filling = True
        self.items = [copy.copy(item) for item in snap.get("items") or []]
        self.offers = list(snap.get("offers") or default_offers())
        self.listing = snap.get("listing")
        self.bound_job = snap.get("bound_job")
        if hasattr(self, "url_var"):
            self.url_var.set(snap.get("url") or "")
        self.album_var.set(snap.get("album") or "")
        self.album_artist_var.set(snap.get("album_artist") or "")
        self.artist_var.set(snap.get("artist") or "")
        self.year_var.set(snap.get("year") or "")
        self.genre_var.set(snap.get("genre") or "")
        self.subgenre_var.set(snap.get("subgenre") or "")
        self.label_var.set(snap.get("label") or "")
        self.language_var.set(snap.get("language") or "")
        self.release_var.set(snap.get("release") or "")
        self.narrator_var.set(snap.get("narrator") or "")
        self.kind_var.set(snap.get("kind") or "tracks")
        self.numbers_var.set(bool(snap.get("numbers", True)))
        self.skip_var.set(bool(snap.get("skip", True)))
        self.loud_var.set(bool(snap.get("loudness", False)))
        self.denoise_var.set(_denoise_enabled(snap.get("denoise", False)))
        self.gain.set(float(snap.get("gain") or 0))
        self.cover_mode.set(snap.get("cover_mode") or "one")
        self.cover_file = snap.get("cover_file") or ""
        self.square_var.set(bool(snap.get("square", False)))
        self.folder_var.set(snap.get("folder") or self.folder_var.get())
        self.auto_album = snap.get("auto_album") or ""
        self.auto_artist = snap.get("auto_artist") or ""
        self.auto_album_artist = snap.get("auto_album_artist") or ""
        self._filling = False
        self._show_offer_labels()
        key = snap.get("format_key")
        index = next((i for i, o in enumerate(self.offers) if o.key == key), 0)
        self.format_box.current(index)
        self.tree.delete(*self.tree.get_children())
        for index, item in enumerate(self.items):
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                values=(index + 1, "✓" if item.checked else "", item.display, item.artist, format_duration(item.duration), "—", item.disc, ""),
            )
        self._refresh_disc_hint()
        self._refresh_cover_preview()
        self.refresh_sizes()
        self.on_format()

    def return_to_draft(self) -> None:
        if not self._draft_snapshot:
            self.status.set(self._tr("Není uložený rozpracovaný seznam.", "No draft to return to."))
            return
        self._apply_draft(self._draft_snapshot)
        self._draft_snapshot = None
        self._viewing_readonly = False
        self.status.set(self._tr("Zpět u rozpracovaného seznamu.", "Back to your draft list."))

    def queue_move_up(self) -> None:
        self._queue_move(-1)

    def queue_move_down(self) -> None:
        self._queue_move(1)

    def _queue_move(self, direction: int) -> None:
        choice = self.queue_list.curselection()
        if not choice:
            return
        visible = self._visible_queue_jobs()
        idx = choice[0]
        if idx < 0 or idx >= len(visible):
            return
        job = visible[idx]
        if job["state"] != "waiting":
            self.status.set(self._tr("Pořadí jde měnit jen u čekajících.", "Only waiting items can be reordered."))
            return
        # Positions among waiting jobs in the real queue
        waiting_idx = [i for i, j in enumerate(self.queue) if j["state"] == "waiting"]
        try:
            pos = next(p for p, i in enumerate(waiting_idx) if self.queue[i]["id"] == job["id"])
        except StopIteration:
            return
        target_pos = pos + direction
        if target_pos < 0 or target_pos >= len(waiting_idx):
            return
        real = waiting_idx[pos]
        other = waiting_idx[target_pos]
        self.queue[real], self.queue[other] = self.queue[other], self.queue[real]
        self._refresh_queue_label()
        # Reselect moved job in visible list
        visible2 = self._visible_queue_jobs()
        for i, j in enumerate(visible2):
            if j["id"] == job["id"]:
                self.queue_list.selection_clear(0, "end")
                self.queue_list.selection_set(i)
                self.queue_list.activate(i)
                break

    def _on_queue_select(self, _event=None) -> None:
        if self._filling:
            return
        choice = self.queue_list.curselection()
        if not choice:
            return
        visible = self._visible_queue_jobs()
        if choice[0] >= len(visible):
            return
        job = visible[choice[0]]
        # Save current editor once before peeking/editing another job
        if self._draft_snapshot is None and self.items and not self._viewing_readonly:
            self._draft_snapshot = self._capture_draft()
        readonly = job["state"] != "waiting"
        self._restore_job(job, readonly=readonly)

    def _restore_job(self, job: dict, readonly: bool = False) -> None:
        self._viewing_readonly = readonly
        self.bound_job = None if readonly else job["id"]
        self.items = [copy.copy(item) for item in job["items"]]
        settings = job["settings"]
        self._filling = True
        self.album_var.set(settings.get("album", ""))
        self.album_artist_var.set(settings.get("album_artist", ""))
        self.artist_var.set(settings.get("artist", ""))
        self.year_var.set(settings.get("year", ""))
        self.genre_var.set(settings.get("genre", ""))
        self.subgenre_var.set(settings.get("subgenre", ""))
        self.label_var.set(settings.get("label", ""))
        self.language_var.set(settings.get("language", ""))
        self.release_var.set(_release_label(settings.get("release_type", ""), self.lang))
        self.narrator_var.set(settings.get("narrator", ""))
        self.auto_album = self.album_var.get()
        self.auto_artist = "" if settings.get("artist_edited") else self.artist_var.get()
        self.auto_album_artist = self.album_artist_var.get()
        self.kind_var.set(settings.get("kind", "tracks"))
        self.numbers_var.set(settings.get("numbers", True))
        self.skip_var.set(settings.get("skip", True))
        self.loud_var.set(settings.get("loudness", False))
        self.denoise_var.set(_denoise_enabled(settings.get("denoise", False)))
        self.cover_mode.set(settings.get("cover_mode", "one"))
        self.cover_file = settings.get("cover_file", "")
        self.square_var.set(settings.get("square", False))
        self._filling = False
        offer = settings.get("offer")
        if offer is not None:
            self.offers = [offer] if offer not in self.offers else self.offers
            if offer not in self.offers:
                self.offers = [offer, *self.offers]
            self._show_offer_labels()
            index = next((i for i, item in enumerate(self.offers) if item.key == offer.key), 0)
            self.format_box.current(index)
        folder = settings.get("folder")
        if folder is not None:
            self.folder_var.set(str(folder.parent if self.album_var.get().strip() else folder))
        self.tree.delete(*self.tree.get_children())
        for index, item in enumerate(self.items):
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                values=(index + 1, "✓" if item.checked else "", item.display, item.artist, format_duration(item.duration), "—", item.disc, ""),
            )
        self._refresh_disc_hint()
        self._refresh_cover_preview()
        self.refresh_sizes()
        if readonly:
            self.status.set(
                self._tr(
                    f"Prohlížíš (běží/hotovo): {job['name']} — Zpět = rozpracované",
                    f"Viewing (running/done): {job['name']} — Back = draft",
                )
            )
        else:
            self.status.set(self._tr(f"Upravuješ: {job['name']}", f"Editing: {job['name']}"))

    def _ensure_worker(self) -> None:
        if self.downloading:
            return
        self.stop_all.clear()
        self.stop_job.clear()
        self.downloading = True
        self.cancel_button.state(["!disabled"])
        self.pause_button.state(["!disabled"])
        threading.Thread(target=self._queue_thread, daemon=True).start()

    def stop_current(self) -> None:
        if not self.downloading:
            return
        self.stop_job.set()
        self.pause.clear()
        self._pause_caption()
        self.status.set(self._tr("Ruším aktuální album…", "Cancelling the current album…"))

    def toggle_pause(self) -> None:
        if not self.downloading:
            return
        if self.pause.is_set():
            self.pause.clear()
            self.status.set(self._tr("Pokračuji.", "Resuming."))
        else:
            self.pause.set()
            self.file_bar.set_pulse(False)
            self.status.set(self._tr("Pozastaveno.", "Paused."))
            self._taskbar_progress(self.queue_bar.fraction, taskbar.TBPF_PAUSED)
        self._pause_caption()

    def _pause_caption(self) -> None:
        paused = self.pause.is_set()
        self.pause_button.configure(text=self._tr("Pokračovat" if paused else "Pozastavit", "Resume" if paused else "Pause"))

    def retry_failed(self) -> None:
        added = False
        for job in list(self.queue):
            if not job["failed"]:
                continue
            items = job["failed"]
            job["failed"] = []
            self._job_seq += 1
            self.queue.append({
                "id": self._job_seq,
                "name": job["name"],
                "items": items,
                "settings": job["settings"],
                "total": len(items),
                "ok": 0,
                "failed": [],
                "state": "waiting",
            })
            added = True
        self.queue = [job for job in self.queue if job["state"] in {"waiting", "running"} or job["failed"]]
        self._refresh_queue_label()
        self.refresh_sizes()
        if added:
            self._ensure_worker()
        else:
            self.status.set(self._tr("Není co opakovat.", "Nothing to retry."))

    def _queue_thread(self) -> None:
        try:
            while not self.stop_all.is_set():
                job = next((item for item in self.queue if item["state"] == "waiting"), None)
                if job is None:
                    break
                job["state"] = "running"
                self.after(0, self._refresh_queue_label)
                self._run_job(job)
                if self.stop_all.is_set():
                    job["state"] = "cancelled"
                    break
                if self.stop_job.is_set():
                    job["state"] = "cancelled"
                    self.stop_job.clear()
                    continue
                job["state"] = "done" if not job["failed"] else "done"
        except Exception as error:
            _log_error()
            self.after(0, lambda: self.status.set(str(error)))
        self.after(0, self._worker_idle)

    def _run_job(self, job: dict) -> None:
        settings = job["settings"]
        folder = settings["folder"]
        offer = settings["offer"]
        selected = job["items"]
        width = 3 if len(selected) >= 100 else 2
        extension = offer.extension or ".m4a"
        denoise_on = _denoise_enabled(settings.get("denoise", False))
        audio_fx = bool(
            not offer.video
            and (
                denoise_on
                or settings.get("loudness")
                or abs(float(settings.get("gain") or 0)) >= 0.1
            )
        )
        if offer.convert in ("mp3", "mp3-speech"):
            extension = ".mp3"
        elif audio_fx:
            extension, _ = engine._audio_encode_args(offer, Path(f"x{extension or '.m4a'}"))
        used: set[str] = set()
        done_rows = []
        shared_cover = None
        try:
            if settings["cover_file"] and settings["cover_mode"] == "one":
                shared_cover = library.prepare_cover(Path(settings["cover_file"]), settings["square"])
            folder.mkdir(parents=True, exist_ok=True)
        except Exception as error:
            _log_error()
            job["failed"] = list(selected)
            self.after(0, lambda: self.status.set(str(error)))
            return
        for position, item in enumerate(selected, start=1):
            if self.stop_all.is_set() or self.stop_job.is_set():
                self.after(0, lambda item=item: self._mark_item(item, self._tr("zrušeno", "cancelled")))
                break
            self._file_token += 1
            token = self._file_token
            self.after(0, lambda item=item: self._mark_item(item, self._tr("připravuji", "preparing")))
            self.after(0, lambda token=token: self._begin_file(token))
            self.after(0, lambda: self._phase(self._tr("Připravuji další soubor…", "Preparing the next file…"), pulse=False))
            existing = engine.already_downloaded(item.video_id) if settings["skip"] else None
            if existing is not None:
                job["ok"] += 1
                self.after(0, lambda item=item: self._mark_item(item, self._tr("přeskočeno", "skipped")))
                self.after(0, self._paint_counts)
                if existing.parent.resolve() == folder.resolve():
                    done_rows.append((existing.name, _display_title(item, settings["artist"]), item.duration))
                continue
            stem = _stem(item.display, position if settings["numbers"] else None, width)
            stem = _unused_stem(folder, stem, extension, used)
            self.after(0, lambda item=item: self._mark_item(item, self._tr("stahuje se", "downloading")))

            def progress(fraction, eta, item=item, position=position, title=item.display, token=token):
                self.after(0, lambda fraction=fraction, eta=eta: self._show_progress(job, position, title, fraction, eta, token))

            def on_status(text, item=item):
                if text:
                    self.after(0, lambda text=text: self._phase(self._tr(text, _phase_en(text)), pulse=text != "Pozastaveno"))

            try:
                path, thumbnail = self._download_until_done(item, folder, stem, offer, settings, progress, on_status)
            except Stopped:
                self.after(0, lambda item=item: self._mark_item(item, self._tr("zrušeno", "cancelled")))
                break
            except Exception as error:
                _log_error()
                job["failed"].append(item)
                message = str(error)
                self.after(0, lambda item=item, message=message: self._mark_item(item, message))
                self.after(0, self._paint_counts)
                continue
            cover = self._cover_for(item, thumbnail, shared_cover, settings["cover_mode"], settings["square"])
            if cover and shared_cover is None and settings["cover_mode"] == "one":
                shared_cover = cover
            self._write_download_tags(path, item, position, len(selected), cover, settings)
            job["ok"] += 1
            self.after(0, lambda token=token: self._complete_file_bar(token))
            self.after(0, lambda item=item: self._mark_item(item, self._tr("hotovo", "done")))
            done_rows.append((path.name, _display_title(item, settings["artist"]), item.duration))
        if shared_cover and settings["cover_mode"] == "one" and (settings["album"] or settings["kind"] in ("album", "audiobook") or len(done_rows) > 1):
            library.write_cover_file(folder, shared_cover)
        if len(done_rows) > 1:
            name = "album.m3u" if settings["kind"] in ("album", "audiobook") else "poradi.m3u"
            library.write_m3u(folder, name, done_rows)
        self.after(0, lambda: self._job_note(job, folder))

    def _download_until_done(self, item, folder, stem, offer, settings, progress, on_status):
        cancel = _EitherEvent(self.stop_job, self.stop_all)
        while True:
            engine.wait_if_paused(self.pause, cancel, lambda text: on_status(text))
            try:
                return engine.download_to(
                    item,
                    folder,
                    stem,
                    offer,
                    settings["loudness"],
                    settings["gain"],
                    cancel,
                    progress,
                    self.pause,
                    on_status,
                    denoise=_denoise_enabled(settings.get("denoise", False)),
                )
            except Paused:
                on_status("Pozastaveno")
                while self.pause.is_set() and not cancel.is_set():
                    time.sleep(0.2)

    def _job_note(self, job: dict, folder: Path) -> None:
        failed = len(job["failed"])
        if failed:
            self.status.set(self._tr(
                f"{job['name']}: staženo {job['ok']}, chyb {failed}.",
                f"{job['name']}: {job['ok']} saved, {failed} failed.",
            ))
            self.retry_button.state(["!disabled"])
        else:
            self.status.set(self._tr(f"Hotovo: {folder}", f"Done: {folder}"))
        self._paint_counts()

    def _worker_idle(self) -> None:
        self.downloading = False
        self.pause.clear()
        self._file_fraction = 0.0
        self._file_cap = 0.0
        if self._creep_job is not None:
            self.after_cancel(self._creep_job)
            self._creep_job = None
        self.file_bar.set_value(0)
        self._paint_counts()
        self.cancel_button.state(["disabled"])
        self.pause_button.state(["disabled"])
        self._pause_caption()
        self.refresh_sizes()
        failed = sum(len(job["failed"]) for job in self.queue)
        if failed:
            self.retry_button.state(["!disabled"])
            self._taskbar_progress(self.queue_bar.fraction, taskbar.TBPF_ERROR)
        else:
            self.retry_button.state(["disabled"])
            self._taskbar_progress(None, taskbar.TBPF_NOPROGRESS)
            if any(job["ok"] for job in self.queue):
                self.status.set(self._tr("Fronta je hotová.", "The queue is finished."))
        for job in self.queue:
            if job["state"] == "running":
                job["state"] = "done"
        self.queue = [job for job in self.queue if job["state"] == "waiting" or job["failed"]]
        self._refresh_queue_label()

    def _begin_file(self, token: int) -> None:
        self._file_token_ui = token
        self._file_fraction = 0.0
        self._file_cap = 0.08
        self._fraction_live = False
        self.file_bar.set_value(0)
        self._schedule_creep()
        self._paint_counts()

    def _complete_file_bar(self, token: int) -> None:
        if token != self._file_token_ui:
            self._paint_counts()
            return
        self._file_fraction = 0.0
        self._file_cap = 0.0
        self._fraction_live = False
        self.file_bar.set_value(1)
        self._paint_counts()

    def _schedule_creep(self) -> None:
        if self._creep_job is not None:
            self.after_cancel(self._creep_job)
            self._creep_job = None
        token = self._file_token_ui

        def tick() -> None:
            self._creep_job = None
            if token != self._file_token_ui or not self.downloading:
                return
            if not self.pause.is_set() and self._file_fraction < self._file_cap - 0.001:
                step = 0.004 if self._fraction_live else 0.006
                self._file_fraction = min(self._file_cap, self._file_fraction + step)
                self.file_bar.set_value(self._file_fraction)
                self._paint_counts()
            self._creep_job = self.after(400, tick)

        self._creep_job = self.after(400, tick)

    def _phase(self, text: str, pulse: bool) -> None:
        del pulse
        if text in {"Pozastaveno", "Paused"}:
            self.file_bar.set_value(self.file_bar.fraction)
            self._taskbar_progress(self.queue_bar.fraction, taskbar.TBPF_PAUSED)
        else:
            if text in {
                "Převádím zvuk",
                "Converting audio",
                "Odšumuji zvuk",
                "Denoising audio",
                "Odšumuji zvuk (středně)",
                "Denoising audio (medium)",
                "Odšumuji a srovnávám hlasitost",
                "Denoising and matching loudness",
                "Upravuji zvuk",
                "Adjusting audio",
            }:
                self._fraction_live = False
                self._file_cap = 0.97
                if self._file_fraction < 0.75:
                    self._file_fraction = 0.75
                    self.file_bar.set_value(self._file_fraction)
            self._taskbar_progress(self.queue_bar.fraction, taskbar.TBPF_NORMAL)
        self.count_var.set(self._count_text(text))

    def _show_progress(self, job: dict, position: int, title: str, fraction, eta, token: int) -> None:
        if token != self._file_token_ui:
            return
        if fraction is None:
            if not self._fraction_live:
                self._file_cap = max(self._file_cap, 0.74)
        else:
            self._fraction_live = True
            self._file_fraction = max(self._file_fraction, min(0.99, fraction))
            self._file_cap = self._file_fraction
            self.file_bar.set_value(self._file_fraction)
        self._paint_counts()
        eta_text = format_eta(eta)
        percent_text = f"{self._file_fraction * 100:.0f} %"
        bits = [f"{position} / {job['total']}", title, percent_text, eta_text]
        self.status.set(" · ".join(bit for bit in bits if bit))
        state = taskbar.TBPF_PAUSED if self.pause.is_set() else taskbar.TBPF_NORMAL
        self._taskbar_progress(self.queue_bar.fraction, state)

    def _paint_counts(self) -> None:
        done, total, album_done, album_total = self._totals()
        fraction = 0.0
        if total:
            fraction = min(1.0, (done + (self._file_fraction if self.downloading else 0)) / total)
        self.queue_bar.set_value(fraction)
        self.count_var.set(self._count_text(""))
        if album_total:
            self.count_var.set(self._tr(
                f"Staženo {done} / {total} · album {album_done} / {album_total}",
                f"Saved {done} / {total} · album {album_done} / {album_total}",
            ))
        else:
            self.count_var.set(self._tr(f"Staženo {done} / {total}", f"Saved {done} / {total}"))
        signature = tuple((job["id"], job["ok"], job["total"], job["state"], len(job["failed"])) for job in self.queue)
        if signature != getattr(self, "_queue_signature", None):
            self._queue_signature = signature
            self._refresh_queue_label()

    def _count_text(self, extra: str) -> str:
        done, total, album_done, album_total = self._totals()
        if album_total:
            base = self._tr(
                f"Staženo {done} / {total} · album {album_done} / {album_total}",
                f"Saved {done} / {total} · album {album_done} / {album_total}",
            )
        else:
            base = self._tr(f"Staženo {done} / {total}", f"Saved {done} / {total}")
        return f"{base} · {extra}" if extra else base

    def _totals(self) -> tuple[int, int, int, int]:
        done = 0
        total = 0
        album_done = 0
        album_total = 0
        for job in self.queue:
            if job["state"] == "cancelled":
                total += job["ok"] + len(job["failed"])
                done += job["ok"]
                continue
            total += job["total"]
            done += job["ok"]
            if job["state"] == "running":
                album_done = job["ok"]
                album_total = job["total"]
        return done, total, album_done, album_total

    def _refresh_queue_label(self) -> None:
        shown = [job for job in self.queue if job["state"] in {"waiting", "running"} or job["failed"]]
        self._filling = True
        self.queue_list.delete(0, "end")
        if not shown:
            self.queue_list.insert("end", self._tr("Fronta je prázdná.", "The queue is empty."))
        for job in shown:
            mark = {"waiting": "čeká", "running": "běží", "done": "hotovo", "cancelled": "zrušeno"}.get(job["state"], job["state"])
            if self.lang == "en":
                mark = {"waiting": "waiting", "running": "running", "done": "done", "cancelled": "cancelled"}.get(job["state"], job["state"])
            failed = f", chyb {len(job['failed'])}" if job["failed"] else ""
            self.queue_list.insert("end", f"{mark}: {job['name']} ({job['ok']}/{job['total']}{failed})")
        self._filling = False

    def _refresh_disc_hint(self) -> None:
        discs = sorted({item.disc for item in self.items if item.disc}, key=lambda value: int(value) if value.isdigit() else 0)
        if not discs:
            self.disc_hint.set("")
            return
        joined = " a ".join(discs)
        self.disc_hint.set(self._tr(f"Disk v seznamu: {joined}. Dvojklik ve sloupci Disk ho změní.", f"Discs in the list: {joined}. Double-click the Disc column to change one."))

    def _mark_item(self, item: Item, state: str) -> None:
        for index, current in enumerate(self.items):
            if current.video_id == item.video_id and current.url == item.url:
                self.tree.set(str(index), "stav", state[:80])
                return

    def _taskbar_progress(self, fraction: float | None, state: int) -> None:
        self._taskbar.update(taskbar.root_hwnd(self), fraction, state)

    def _offer_labels(self) -> list[str]:
        return [self._phrase(item.label) for item in self.offers]

    def _show_offer_labels(self) -> None:
        if not hasattr(self, "format_box"):
            return
        index = self.format_box.current()
        self.format_box["values"] = self._offer_labels()
        if 0 <= index < len(self.offers):
            self.format_box.current(index)

    def _release_values(self) -> tuple[str, ...]:
        if self.lang == "en":
            return ("", "Album", "EP", "Single", "Compilation", "Live")
        return ("", "Album", "EP", "Singl", "Kompilace", "Živě")

    def _show_release_values(self) -> None:
        if not hasattr(self, "release_box"):
            return
        current = _release_key(self.release_var.get())
        self.release_box["values"] = self._release_values()
        self.release_var.set(_release_label(current, self.lang) if current else "")

    def _phrase(self, text: str) -> str:
        if self.lang != "en" or not text:
            return text
        pairs = (
            ("Převod na MP3. Hraje v telefonu i v autě.", "Converts to MP3. Plays on a phone and in a car."),
            ("Řeč, mono. Menší soubory, na hudbu to není.", "Speech, mono. Smaller files, not for music."),
            ("Bez převodu. Vezme nejlepší zvuk, který server nabízí.", "No conversion. Takes the best audio the server offers."),
            ("Bez převodu. Konkrétní nejlepší zvuk, který server nabízí.", "No conversion. The concrete best audio the server offers."),
            ("Převod na MP4 (H.264 + AAC). Hraje skoro všude — telefon, TV, Windows.", "Converts to MP4 (H.264 + AAC). Plays almost everywhere — phone, TV, Windows."),
            ("Nejvyšší obraz a zvuk bez překódování, včetně 4K, když je na serveru.", "Highest picture and audio without re-encoding, including 4K when the server has it."),
            ("Původní bezeztrátový zvuk, bez převodu.", "Original lossless audio, no conversion."),
            ("Bez převodu. Kvalita je taková, jakou nabízí server.", "No conversion. The quality is whatever the server offers."),
            ("Obraz i zvuk beze změny (bez překódování), v rozlišení, které server má.", "Picture and audio unchanged (no re-encoding), at the resolution the server has."),
            ("Obraz i zvuk bez překódování, v rozlišení, které server má.", "Picture and audio without re-encoding, at the resolution the server has."),
            ("MP3, 192 kbps, stereo", "MP3, 192 kbps, stereo"),
            ("MP3, řeč, 96 kbps, mono", "MP3, speech, 96 kbps, mono"),
            ("MP3, řeč, 96 kbps", "MP3, speech, 96 kbps"),
            ("Nejlepší zvuk beze změny — ", "Best audio, unchanged — "),
            ("Nejlepší zvuk beze změny", "Best audio, unchanged"),
            ("Nejvyšší obraz a zvuk, MKV", "Highest picture and audio, MKV"),
            ("MP4, 720p", "MP4, 720p"),
            ("MP4, 1080p", "MP4, 1080p"),
            ("Zvuk beze změny, ", "Audio unchanged, "),
            ("MKV beze změny", "MKV unchanged"),
            ("MKV bez překódování", "MKV without re-encoding"),
            ("bezeztrátový", "lossless"),
            (" kanálů", " channels"),
            ("Obraz ", "Picture "),
            (" Na serveru je až ", " The server goes up to "),
        )
        for czech, english in pairs:
            text = text.replace(czech, english)
        return text

    def _tr(self, czech: str, english: str) -> str:
        return english if self.lang == "en" else czech

    def _cover_for(self, item: Item, thumbnail: str, shared_cover: bytes | None, mode: str, square: bool) -> bytes | None:
        if mode == "one" and shared_cover is not None:
            return shared_cover
        source = thumbnail or item.thumbnail
        if not source:
            return shared_cover
        saved = engine.fetch_thumbnail(source, CACHE)
        if saved is None:
            return shared_cover
        try:
            return library.prepare_cover(saved, square)
        except Exception:
            _log_error()
            return shared_cover
        finally:
            saved.unlink(missing_ok=True)

    def _write_download_tags(self, path: Path, item: Item, position: int, total: int, cover: bytes | None, settings: dict) -> None:
        suffix = path.suffix.lower()
        if suffix in {".mkv", ".webm"}:
            return
        if suffix not in AUDIO_EXT and suffix != ".mp4":
            return
        changes = {"title": item.display}
        if settings["artist_edited"]:
            row_artist = settings["artist"] or item.artist
        else:
            row_artist = item.artist or settings["artist"]
        album_artist = settings["album_artist"]
        if settings["kind"] == "audiobook":
            author = album_artist or row_artist
            if author:
                changes["artist"] = author
                changes["album_artist"] = author
        else:
            if row_artist:
                changes["artist"] = row_artist
            if album_artist or row_artist:
                changes["album_artist"] = album_artist or row_artist
        if settings["album"]:
            changes["album"] = settings["album"]
        if settings["year"]:
            changes["year"] = settings["year"]
        if settings["genre"]:
            changes["genre"] = settings["genre"]
        if settings.get("subgenre"):
            changes["subgenre"] = settings["subgenre"]
        if settings.get("label"):
            changes["label"] = settings["label"]
        if settings.get("language"):
            changes["language"] = settings["language"]
        if settings.get("release_type"):
            changes["release_type"] = settings["release_type"]
        if item.disc:
            changes["disc"] = item.disc
        if settings["narrator"]:
            changes["narrator"] = settings["narrator"]
        if settings["numbers"] or settings["kind"] in ("album", "audiobook"):
            changes["track"] = f"{position}/{total}"
        embed = cover if suffix in AUDIO_EXT else None
        try:
            library.apply_tags(path, changes, embed)
        except Exception:
            _log_error()

    def pick_audio_files(self) -> None:
        chosen = filedialog.askopenfilenames(
            title="Zvukové soubory",
            filetypes=[("Zvuk", "*.mp3 *.m4a *.m4b *.flac *.ogg *.opus"), ("Vše", "*.*")],
        )
        if chosen:
            self._load_local([Path(path) for path in chosen])

    def pick_audio_folder(self) -> None:
        chosen = filedialog.askdirectory()
        if chosen:
            self._load_local([Path(chosen)])

    def pick_files_cover(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Obal",
            filetypes=[("Obrázky", "*.jpg *.jpeg *.png *.webp"), ("Vše", "*.*")],
        )
        if not chosen:
            return
        self.files_cover = chosen
        self.files_cover_var.set(Path(chosen).name)

    def _load_local(self, paths: list[Path]) -> None:
        self._finish_editor()
        found = library.collect_audio(paths)
        rows = []
        for path in found:
            try:
                tags = library.read_tags(path)
            except Exception as error:
                rows.append({"path": path, "title": path.stem, "artist": "", "album": "", "track": "", "error": str(error)})
                continue
            track = tags.track.split("/")[0] if tags.track else ""
            rows.append(
                {
                    "path": path,
                    "title": tags.title or path.stem,
                    "artist": tags.artist,
                    "album": tags.album,
                    "album_artist": tags.album_artist,
                    "year": tags.year,
                    "genre": tags.genre,
                    "narrator": tags.narrator,
                    "track": track,
                    "disc": tags.disc,
                    "release_type": tags.release_type,
                    "label": tags.label,
                    "subgenre": tags.subgenre,
                    "language": tags.language,
                    "format": library.describe_audio(path),
                    "error": "",
                }
            )
        rows.sort(key=lambda row: (str(row["path"].parent).lower(), _track_sort(row["track"]), row["path"].name.lower()))
        for index, row in enumerate(rows, start=1):
            if not row["track"]:
                row["track"] = str(index)
        self.local_files = rows
        self.library_root = _common_folder([row["path"] for row in rows]) if rows else None
        self.files_tree.delete(*self.files_tree.get_children())
        for index, row in enumerate(rows):
            self.files_tree.insert(
                "",
                "end",
                iid=str(index),
                values=(row["path"].name, row["title"], row["artist"], row["album"], row["track"], row.get("format", "")),
            )
        self.files_cover = ""
        self.files_cover_var.set("")
        good = [row for row in rows if not row.get("error")]
        self._show_shared(self.f_album, self.f_album_hint, "album_dirty", [row.get("album", "") for row in good])
        self._show_shared(self.f_artist, self.f_artist_hint, "artist_dirty", [row.get("album_artist", "") for row in good])
        self._show_shared(self.f_year, self.f_year_hint, "year_dirty", [row.get("year", "") for row in good])
        self._show_shared(self.f_genre, self.f_genre_hint, "genre_dirty", [row.get("genre", "") for row in good])
        self._show_shared(self.f_narrator, self.f_narrator_hint, "narrator_dirty", [row.get("narrator", "") for row in good])
        self._show_shared(self.f_release, self.f_release_hint, "release_dirty", [_release_label(row.get("release_type", ""), self.lang) for row in good])
        self._show_shared(self.f_label, self.f_label_hint, "label_dirty", [row.get("label", "") for row in good])
        self._show_shared(self.f_subgenre, self.f_subgenre_hint, "subgenre_dirty", [row.get("subgenre", "") for row in good])
        self._show_shared(self.f_language, self.f_language_hint, "language_dirty", [row.get("language", "") for row in good])
        self._show_shared(self.f_disc, self.f_disc_hint, "disc_dirty", [row.get("disc", "") for row in good])
        if not rows:
            self.files_info.set("Ve výběru není mp3, m4a, flac, ogg ani m4b.")
        else:
            self.files_info.set(f"{len(rows)} souborů")
        self.status.set(self.files_info.get())

    def _show_shared(self, var: tk.StringVar, hint: tk.StringVar, flag: str, values: list[str]) -> None:
        cleaned = [value.strip() for value in values]
        unique = set(cleaned)
        self._filling = True
        if not cleaned:
            var.set("")
            hint.set("")
        elif len(unique) == 1:
            var.set(cleaned[0])
            hint.set("")
        else:
            var.set("")
            hint.set("liší se")
        self._filling = False
        setattr(self, flag, False)

    def write_files(self) -> None:
        if self.running or not self.local_files:
            self.status.set("Nejsou načtené žádné soubory.")
            return
        self._finish_editor()
        denoise_on = bool(self.denoise_var.get())
        audio_fx = denoise_on or self.loud_var.get() or abs(self.gain.get()) >= 0.1
        if audio_fx and engine.find_ffmpeg() is None:
            messagebox.showerror(
                "Soubory",
                "Chybí ffmpeg. Nainstaluj ho příkazem winget install Gyan.FFmpeg a program spusť znovu.",
            )
            return
        cover = None
        if self.files_cover:
            try:
                cover = library.prepare_cover(Path(self.files_cover), self.square_var.get())
            except Exception as error:
                messagebox.showerror("Soubory", f"Obal nejde přečíst: {error}")
                return
        self.running = True
        self.write_button.state(["disabled"])
        self.status.set("Zapisuji štítky…" if not audio_fx else "Upravuji zvuk a zapisuji…")
        self._save_config()
        snapshot = [dict(row) for row in self.local_files]
        shared = {
            "album": (self.album_dirty, self.f_album.get().strip()),
            "album_artist": (self.artist_dirty, self.f_artist.get().strip()),
            "year": (self.year_dirty, self.f_year.get().strip()),
            "genre": (self.genre_dirty, self.f_genre.get().strip()),
            "narrator": (self.narrator_dirty, self.f_narrator.get().strip()),
            "release_type": (self.release_dirty, _release_key(self.f_release.get().strip())),
            "label": (self.label_dirty, self.f_label.get().strip()),
            "subgenre": (self.subgenre_dirty, self.f_subgenre.get().strip()),
            "language": (self.language_dirty, _language_code(self.f_language.get().strip())),
            "disc": (self.disc_dirty, "".join(char for char in self.f_disc.get() if char.isdigit())),
            "rename": self.rename_var.get(),
            "loudness": bool(self.loud_var.get()),
            "denoise": denoise_on,
            "gain": float(self.gain.get()),
        }
        threading.Thread(target=self._write_thread, args=(snapshot, cover, shared), daemon=True).start()

    def _write_thread(self, rows: list[dict], cover: bytes | None, shared: dict) -> None:
        root = self.library_root or rows[0]["path"].parent
        failures = []
        backups = []
        try:
            for row in rows:
                backups.append(library.snapshot(row["path"]))
            backup_path = library.save_backup(root, backups)
            total = len(rows)
            width = 3 if total >= 100 else 2
            parents = set()
            m3u_rows = []
            for index, row in enumerate(rows, start=1):
                path = Path(row["path"])
                changes = {"title": row["title"], "artist": row["artist"]}
                track = str(row["track"]).strip()
                if track.isdigit():
                    changes["track"] = f"{int(track)}/{total}"
                elif track:
                    changes["track"] = track
                for key in ("album", "album_artist", "year", "genre", "narrator", "release_type", "label", "subgenre", "language", "disc"):
                    dirty, value = shared[key]
                    if dirty:
                        changes[key] = value
                try:
                    work = path
                    denoise = _denoise_enabled(shared.get("denoise", False))
                    loudness = bool(shared.get("loudness"))
                    gain = float(shared.get("gain") or 0)
                    if denoise or loudness or abs(gain) >= 0.1:
                        self.after(
                            0,
                            lambda index=index, total=total: self.status.set(
                                f"Upravuji zvuk {index} / {total}"
                            ),
                        )
                        work = engine.process_audio_file(
                            path, loudness=loudness, denoise=denoise, gain_db=gain
                        )
                        row["format"] = library.describe_audio(work)
                    library.apply_tags(work, changes, cover)
                    new_path = work
                    if shared["rename"]:
                        new_path = _rename_audio(work, row["title"], track or str(index), width)
                    backups[index - 1]["renamed_to"] = str(new_path) if new_path != path else ""
                    row["path"] = new_path
                    if shared["album"][0]:
                        row["album"] = shared["album"][1]
                    parents.add(new_path.parent)
                    m3u_rows.append((new_path.name, row["title"], None))
                except Exception as error:
                    _log_error()
                    failures.append(f"{path.name}: {error}")
                self.after(0, lambda index=index, total=total: self.status.set(f"Zapisuji {index} / {total}"))
            backup_path.write_text(json.dumps({"files": backups}, ensure_ascii=False, indent=2), encoding="utf-8")
            if cover and parents:
                for parent in parents:
                    library.write_cover_file(parent, cover)
            album_name = shared["album"][1] if shared["album"][0] else ""
            if not album_name and len({row["album"] for row in rows}) == 1:
                album_name = rows[0]["album"]
            if album_name and len(parents) == 1 and len(m3u_rows) > 1:
                library.write_m3u(next(iter(parents)), "album.m3u", m3u_rows)
        except Exception as error:
            _log_error()
            self.after(0, lambda: self._write_finished(str(error), True))
            return
        if failures:
            message = f"Zapsáno s chybami ({len(failures)}). Záloha: {backup_path.name}"
        else:
            message = f"Štítky jsou zapsané. Záloha: {backup_path.name}"
        self.after(0, lambda: self._write_finished(message, False, rows))

    def _write_finished(self, message: str, failed: bool, rows: list[dict] | None = None) -> None:
        self.running = False
        self.write_button.state(["!disabled"])
        if rows is not None:
            self.local_files = rows
            for index, row in enumerate(rows):
                path = Path(row["path"])
                self.files_tree.item(str(index), values=(path.name, row["title"], row["artist"], row.get("album", ""), row["track"], row.get("format", "")))
        self.status.set(message)
        if failed:
            messagebox.showerror("Soubory", message)

    def restore_files(self) -> None:
        if self.running:
            return
        root = self.library_root
        if root is None:
            self.status.set("Nejdřív načti složku, ve které záloha leží.")
            return
        backup = library.latest_backup(root)
        if backup is None:
            self.status.set("Ve složce není záloha štítků.")
            return
        try:
            records = library.load_backup(backup)
            restored = 0
            for record in records:
                current = Path(record.get("renamed_to") or "")
                original = Path(record["path"])
                path = current if record.get("renamed_to") and current.exists() else original
                if not path.exists():
                    continue
                library.apply_tags(path, record.get("tags") or {})
                if path != original and not original.exists():
                    path.rename(original)
                restored += 1
        except Exception as error:
            _log_error()
            messagebox.showerror("Soubory", str(error))
            return
        self.status.set(f"Vráceno {restored} souborů ze zálohy {backup.name}.")
        self._load_local([root])

    def _save_config(self) -> None:
        data = dict(self.config_data)
        data["dark"] = self.dark.get()
        data["language"] = self.lang
        data["geometry"] = self.geometry() if self.state() != "zoomed" else self.config_data.get("geometry", "900x600")
        data["zoomed"] = self.state() == "zoomed"
        if APP_MODE == "full":
            data.update(
                {
                    "folder": self.folder_var.get().strip(),
                    "format": self.current_offer().key,
                    "player": self.player_var.get(),
                    "loudness": self.loud_var.get(),
                    "denoise": bool(self.denoise_var.get()),
                    "gain": round(self.gain.get()),
                    "numbers": self.numbers_var.get(),
                    "skip": self.skip_var.get(),
                    "playlist": self.playlist_var.get(),
                    "kind": self.kind_var.get(),
                    "square": self.square_var.get(),
                }
            )
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            app_cfg = getattr(self, "app_cfg", None) or load_app_config()
            app_cfg["dark"] = bool(self.dark.get())
            app_cfg["language"] = self.lang
            app_cfg["geometry"] = data["geometry"]
            save_app_config(app_cfg)
            self.app_cfg = app_cfg
        except Exception:
            _log_error()


def _saved_player(config: dict) -> str:
    player = config.get("player")
    if player in {"mp3", "aac"}:
        return player
    if config.get("format") in {"mp3", "mp3-speech"}:
        return "mp3"
    return "aac"


def _gain_text(value: float) -> str:
    number = int(round(value))
    if number > 0:
        return f"+{number} dB"
    return f"{number} dB"


def _denoise_enabled(value) -> bool:
    """Checkbox on/off; maps legacy mild/medium strings to True."""
    if value in (True, 1, "1", "true", "True", "yes", "mild", "medium"):
        return True
    if value in (False, 0, "0", "false", "False", "no", "off", "", None):
        return False
    return bool(value)


def _stem(title: str, number: int | None, width: int) -> str:
    name = sanitize(title)
    if number is None:
        return name
    return f"{number:0{width}d} - {name}"


def _unused_stem(folder: Path, stem: str, extension: str, used: set[str]) -> str:
    number = 2
    candidate = f"{stem}{extension}"
    while candidate.lower() in used or (folder / candidate).exists():
        candidate = f"{stem} ({number}){extension}"
        number += 1
    used.add(candidate.lower())
    return Path(candidate).stem


def _display_title(item: Item, artist: str) -> str:
    name = item.display
    who = artist.strip() or item.artist
    if who:
        return f"{who} - {name}"
    return name


def _free_bytes(path: Path) -> int:
    current = path
    while not current.exists() and current.parent != current:
        current = current.parent
    return shutil.disk_usage(current).free


def _track_sort(track: str) -> int:
    raw = str(track).split("/")[0]
    return int(raw) if raw.isdigit() else 10**9


def _rename_audio(path: Path, title: str, track: str, width: int) -> Path:
    number = track.split("/")[0]
    stem = sanitize(title)
    if number.isdigit():
        stem = f"{int(number):0{width}d} - {stem}"
    desired = path.with_name(stem + path.suffix)
    if desired.resolve() == path.resolve():
        return path
    target = unique_path(desired) if desired.exists() else desired
    path.rename(target)
    return target


def _common_folder(paths: list[Path]) -> Path:
    try:
        common = Path(os.path.commonpath([str(path.parent) for path in paths]))
    except ValueError:
        return paths[0].parent
    if common == Path(common.anchor):
        return paths[0].parent
    return common


def _load_config() -> dict:
    if not CONFIG_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _log_error() -> None:
    target = APP_DIR / "data" / "chyba.log"
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(traceback.format_exc())
        handle.write("\n")


CS_EN = {
    "Stáhnout": "Download",
    "Soubory na počítači": "Files on this computer",
    "Lokální média": "Local media",
    "Nastavení aplikace": "App settings",
    "Hry ve slevě": "Games on sale",
    "Nastavení her": "Game alerts",
    "Převody a spojování": "Convert & compose",
    "Video → audio": "Video → audio",
    "Audio → video (černé)": "Audio → video (black)",
    "Audio → video (obrázek)": "Audio → video (image)",
    "Smazat originál po převodu": "Delete original after convert",
    "Spojit video + jiný zvuk": "Mux video + other audio",
    "Více klipů — napojení / překryv": "Multi-clip join / overlap",
    "Zkontrolovat teď": "Check now",
    "Otevřít odkaz": "Open link",
    "Uložit nastavení": "Save settings",
    "Odkaz": "Link",
    "Načíst": "Load",
    "Celý playlist": "Whole playlist",
    "Vše": "All",
    "Nic": "None",
    "Skladby": "Tracks",
    "Album": "Album",
    "Audiokniha": "Audiobook",
    "Formát": "Format",
    "Přehrávač": "Player",
    "Jen MP3": "MP3 only",
    "Umí i AAC": "Also AAC",
    "Tmavý": "Dark",
    "Srovnat hlasitost": "Match volume",
    "Odšumit": "Denoise",
    "Úprava zvuku": "Audio processing",
    "Hlasitost": "Gain",
    "Číslovat": "Number tracks",
    "Přeskočit hotové": "Skip finished",
    "Soubor": "File",
    "Údaje alba": "Album details",
    "Interpret alba": "Album artist",
    "Hlavní interpret": "Primary artist",
    "Typ vydání": "Release type",
    "Datum": "Release date",
    "Vydavatelství": "Label",
    "Subžánr": "Subgenre",
    "Jazyk": "Language",
    "Hledat": "Search",
    "Otevřít složku": "Open folder",
    "Disk": "Disc",
    "Interpret skladby": "Track artist",
    "Žánr": "Genre",
    "Rok": "Year",
    "Vypravěč": "Narrator",
    "Jeden obal": "One cover",
    "Miniatura videa": "Video thumbnail",
    "Oříznout na čtverec": "Crop to square",
    "Ze souboru…": "From file…",
    "Obal z odkazu": "Cover from link",
    "Vložit": "Use link",
    "Do fronty": "Add to queue",
    "Zpět": "Back",
    "Pozastavit": "Pause",
    "Pokračovat": "Resume",
    "Znovu nepovedené": "Retry failed",
    "Složka": "Folder",
    "Vybrat": "Browse",
    "Zrušit": "Cancel",
    "Vybrat soubory": "Choose files",
    "Vybrat složku": "Choose folder",
    "Společné údaje": "Shared details",
    "Obal…": "Cover…",
    "Přejmenovat i soubory": "Rename the files too",
    "Oříznout obal na čtverec": "Crop cover to square",
    "Zapsat do souborů": "Write to files",
    "Vrátit poslední zálohu": "Restore last backup",
    "Název": "Title",
    "Interpret": "Artist",
    "Délka": "Length",
    "Odhad": "Estimate",
    "Stav": "Status",
    "Stopa": "Track",
}



class _EitherEvent:
    def __init__(self, *events: threading.Event) -> None:
        self.events = events

    def is_set(self) -> bool:
        return any(event.is_set() for event in self.events)


def _phase_en(text: str) -> str:
    return {
        "Pozastaveno": "Paused",
        "Připravuji video": "Preparing the video",
        "Převádím zvuk": "Converting audio",
        "Odšumuji zvuk": "Denoising audio",
        "Odšumuji zvuk (středně)": "Denoising audio (medium)",
        "Odšumuji a srovnávám hlasitost": "Denoising and matching loudness",
        "Upravuji zvuk": "Adjusting audio",
    }.get(text, text)


def subprocess_install() -> None:
    import subprocess

    subprocess.run(
        ["winget", "install", "--id", "Gyan.FFmpeg", "-e", "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"],
        check=False,
        creationflags=engine.CREATE_NO_WINDOW,
    )


def _language_code(value: str) -> str:
    key = value.strip().lower()
    known = {
        "cs": "ces", "cz": "ces", "čeština": "ces", "cestina": "ces", "ces": "ces",
        "en": "eng", "eng": "eng", "english": "eng", "angličtina": "eng", "anglictina": "eng",
        "de": "deu", "sk": "slk", "fr": "fra", "es": "spa", "pl": "pol", "ru": "rus",
    }
    if not key:
        return ""
    if key in known:
        return known[key]
    if len(key) == 3 and key.isalpha():
        return key
    return value.strip()[:3]


def _release_key(label: str) -> str:
    return {
        "album": "album", "ep": "ep", "singl": "single", "single": "single",
        "kompilace": "compilation", "živě": "live", "zive": "live", "live": "live",
    }.get(label.strip().lower(), label.strip().lower())


def _release_label(key: str, lang: str = "cs") -> str:
    labels = {
        "album": ("Album", "Album"),
        "ep": ("EP", "EP"),
        "single": ("Singl", "Single"),
        "compilation": ("Kompilace", "Compilation"),
        "live": ("Živě", "Live"),
    }
    pair = labels.get((key or "").strip().lower())
    if pair is None:
        return key or ""
    return pair[1] if lang == "en" else pair[0]


def main() -> None:
    global APP_MODE
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument(
        "--mode",
        choices=("full", "deals"),
        default="full",
        help="full = stahování + hry; deals = jen Hry ve slevě",
    )
    args, _unknown = parser.parse_known_args()
    APP_MODE = args.mode

    CACHE.mkdir(parents=True, exist_ok=True)
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Filip.PirateParadise")
    except Exception:
        pass
    App().mainloop()


if __name__ == "__main__":
    main()
