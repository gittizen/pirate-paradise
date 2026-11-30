"""Shared clam dark/light theme for host + all mods."""
from __future__ import annotations

from tkinter import ttk
import tkinter as tk


def palette(dark: bool) -> dict[str, str]:
    if dark:
        return {
            "bg": "#101214",
            "fg": "#b7bdc4",
            "field": "#14171a",
            "button": "#1a1e22",
            "trough": "#101214",
            "fill": "#5c656e",
            "border": "#22262b",
            "selected": "#2a3036",
            "hint": "#9aa3ad",
            "tab": "#101214",
            "tab_text": "#9aa1a8",
            "tab_on": "#3d4450",
            "tab_on_text": "#e8eaed",
            "text_bg": "#14171a",
            "text_fg": "#e8eaed",
            "insert": "#e8eaed",
        }
    return {
        "bg": "#d4d7db",
        "fg": "#1c1e21",
        "field": "#e4e6e9",
        "button": "#c5c8cc",
        "trough": "#c8ccd0",
        "fill": "#5c656e",
        "border": "#b3b7bc",
        "selected": "#b7bcc2",
        "hint": "#5e6570",
        "tab": "#d4d7db",
        "tab_text": "#1c1e21",
        "tab_on": "#e4e6e9",
        "tab_on_text": "#1c1e21",
        "text_bg": "#e4e6e9",
        "text_fg": "#1c1e21",
        "insert": "#1c1e21",
    }


def apply_ttk(root: tk.Misc, dark: bool) -> dict[str, str]:
    colors = palette(dark)
    style = ttk.Style(root)
    style.theme_use("clam")
    bg, fg, field, button = colors["bg"], colors["fg"], colors["field"], colors["button"]
    border, selected = colors["border"], colors["selected"]
    tab, tab_text, tab_on, tab_on_text = colors["tab"], colors["tab_text"], colors["tab_on"], colors["tab_on_text"]
    fill = colors["fill"]

    style.configure(".", background=bg, foreground=fg, fieldbackground=field, bordercolor=border, lightcolor=border, darkcolor=border)
    style.configure("TLabel", background=bg, foreground=fg)
    style.configure("Hint.TLabel", background=bg, foreground=colors["hint"])
    style.configure("TFrame", background=bg)
    style.configure("TLabelframe", background=bg, foreground=fg, bordercolor=border, lightcolor=border, darkcolor=border)
    style.configure("TLabelframe.Label", background=bg, foreground=fg)
    style.configure("TCheckbutton", background=bg, foreground=fg)
    style.configure("TRadiobutton", background=bg, foreground=fg)
    style.configure("TButton", background=button, foreground=fg, bordercolor=border, padding=(8, 4))
    style.configure("TNotebook", background=tab, bordercolor=tab, lightcolor=tab, darkcolor=tab)
    style.configure("TNotebook.Tab", background=tab, foreground=tab_text, bordercolor=tab, lightcolor=tab, darkcolor=tab, padding=(12, 6))
    style.map(
        "TNotebook.Tab",
        background=[("selected", tab_on), ("active", tab_on)],
        foreground=[("selected", tab_on_text), ("active", tab_on_text)],
        bordercolor=[("selected", tab_on), ("active", tab_on)],
        lightcolor=[("selected", tab_on), ("active", tab_on)],
        darkcolor=[("selected", tab_on), ("active", tab_on)],
    )
    style.configure("Treeview", background=field, fieldbackground=field, foreground=fg, bordercolor=border)
    style.configure("Treeview.Heading", background=button, foreground=fg, bordercolor=border)
    style.configure("TEntry", fieldbackground=field, foreground=fg, bordercolor=border, padding=(4, 3))
    style.configure("TCombobox", fieldbackground=field, background=button, foreground=fg, bordercolor=border, arrowcolor=fg, padding=(4, 3))
    style.map("TButton", background=[("active", button)])
    style.map("TCombobox", fieldbackground=[("readonly", field)], foreground=[("readonly", fg)])
    style.map("TEntry", fieldbackground=[("!disabled", field)])
    style.map("Treeview", background=[("selected", selected)], foreground=[("selected", fg)])
    for orient in ("Vertical", "Horizontal"):
        style.configure(
            f"{orient}.TScrollbar",
            background=button, troughcolor=bg, arrowcolor=fg,
            bordercolor=bg, lightcolor=bg, darkcolor=bg,
        )
        style.map(f"{orient}.TScrollbar", background=[("active", border), ("pressed", fill)])
    try:
        root.configure(background=bg)
    except tk.TclError:
        pass
    return colors


def paint_text_widgets(root: tk.Misc, colors: dict[str, str]) -> None:
    """tk.Text / Listbox ignore ttk themes — paint manually."""

    def walk(w):
        for child in w.winfo_children():
            if isinstance(child, tk.Text):
                child.configure(
                    background=colors["text_bg"],
                    foreground=colors["text_fg"],
                    insertbackground=colors["insert"],
                    selectbackground=colors["selected"],
                    selectforeground=colors["text_fg"],
                    relief="flat",
                    borderwidth=1,
                    highlightthickness=1,
                    highlightbackground=colors["border"],
                    highlightcolor=colors["border"],
                )
            elif isinstance(child, tk.Listbox):
                child.configure(
                    background=colors["text_bg"],
                    foreground=colors["text_fg"],
                    selectbackground=colors["selected"],
                    selectforeground=colors["text_fg"],
                    relief="flat",
                )
            walk(child)

    walk(root)
