"""UI: local convert + compose (cover/video+audio, trim, multi-clip)."""
from __future__ import annotations

import threading
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

import compose
import engine


VIDEO_EXT = {".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v"}
AUDIO_EXT = {".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus", ".wma"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


class ComposePanel:
    def __init__(self, parent: tk.Misc, app: tk.Tk):
        self.app = app
        self.root = ttk.LabelFrame(parent, text="Převody a spojování")
        self.clips: list[Path] = []
        self._build()

    def pack(self, **kw):
        self.root.pack(**kw)

    def grid(self, **kw):
        self.root.grid(**kw)

    def _build(self) -> None:
        root = self.root
        tools = ttk.Frame(root)
        tools.pack(fill="x", padx=8, pady=6)
        ttk.Button(tools, text="Video → audio", command=self.video_to_audio).pack(side="left")
        ttk.Button(tools, text="Audio → video (černé)", command=lambda: self.audio_to_video(None)).pack(side="left", padx=6)
        ttk.Button(tools, text="Audio → video (obrázek)", command=self.audio_to_video_image).pack(side="left")
        ttk.Button(tools, text="Srovnat hlasitost", command=self.normalize_loudness).pack(side="left", padx=6)
        self.delete_src = tk.BooleanVar(value=False)
        ttk.Checkbutton(tools, text="Smazat originál po převodu", variable=self.delete_src).pack(side="left", padx=10)

        mux = ttk.LabelFrame(root, text="Spojit video + jiný zvuk")
        mux.pack(fill="x", padx=8, pady=4)
        self.video_path = tk.StringVar()
        self.audio_path = tk.StringVar()
        self.trim_mode = tk.StringVar(value="shortest")
        r1 = ttk.Frame(mux)
        r1.pack(fill="x", padx=8, pady=4)
        ttk.Button(r1, text="Video…", command=self.pick_video).pack(side="left")
        ttk.Label(r1, textvariable=self.video_path).pack(side="left", padx=6)
        r2 = ttk.Frame(mux)
        r2.pack(fill="x", padx=8, pady=4)
        ttk.Button(r2, text="Zvuk…", command=self.pick_audio).pack(side="left")
        ttk.Label(r2, textvariable=self.audio_path).pack(side="left", padx=6)
        r3 = ttk.Frame(mux)
        r3.pack(fill="x", padx=8, pady=4)
        ttk.Radiobutton(r3, text="Oříznout na kratší", variable=self.trim_mode, value="shortest").pack(side="left")
        ttk.Radiobutton(r3, text="Nechat delší (pad zvuku)", variable=self.trim_mode, value="longest").pack(side="left", padx=8)
        ttk.Button(r3, text="Spojit", command=self.do_mux).pack(side="right")

        yt = ttk.LabelFrame(root, text="Video z YouTube (jen zvuk z odkazu + obal/obrázek)")
        yt.pack(fill="x", padx=8, pady=4)
        self.yt_url = tk.StringVar()
        self.yt_image = tk.StringVar()
        y1 = ttk.Frame(yt)
        y1.pack(fill="x", padx=8, pady=4)
        ttk.Label(y1, text="URL").pack(side="left")
        ttk.Entry(y1, textvariable=self.yt_url).pack(side="left", fill="x", expand=True, padx=6)
        y2 = ttk.Frame(yt)
        y2.pack(fill="x", padx=8, pady=4)
        ttk.Button(y2, text="Obrázek/obal…", command=self.pick_yt_image).pack(side="left")
        ttk.Label(y2, textvariable=self.yt_image).pack(side="left", padx=6)
        ttk.Button(y2, text="Stáhnout zvuk + video", command=self.do_yt_compose).pack(side="right")

        multi = ttk.LabelFrame(root, text="Více klipů — napojení / překryv")
        multi.pack(fill="both", expand=True, padx=8, pady=4)
        mbar = ttk.Frame(multi)
        mbar.pack(fill="x", padx=8, pady=4)
        ttk.Button(mbar, text="Přidat klipy…", command=self.add_clips).pack(side="left")
        ttk.Button(mbar, text="Vymazat seznam", command=self.clear_clips).pack(side="left", padx=6)
        self.clip_mode = tk.StringVar(value="concat")
        ttk.Radiobutton(mbar, text="Za sebou", variable=self.clip_mode, value="concat").pack(side="left", padx=(12, 0))
        ttk.Radiobutton(mbar, text="Překryv (mix)", variable=self.clip_mode, value="overlay").pack(side="left", padx=6)
        ttk.Button(mbar, text="Spojit klipy", command=self.do_multiclip).pack(side="right")
        self.clip_list = tk.Listbox(multi, height=5)
        self.clip_list.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self.busy = tk.StringVar(value="")
        ttk.Label(root, textvariable=self.busy, style="Hint.TLabel").pack(anchor="w", padx=8, pady=(0, 6))

    def _need_ffmpeg(self) -> bool:
        if engine.find_ffmpeg():
            return True
        messagebox.showerror("ffmpeg", "Chybí ffmpeg. Bez něj převody nejdou.")
        return False

    def _run(self, label: str, fn) -> None:
        if not self._need_ffmpeg():
            return
        self.busy.set(label)

        def work():
            try:
                out = fn()
                self.app.after(0, lambda: self._done(out))
            except Exception as exc:  # noqa: BLE001
                self.app.after(0, lambda: self._fail(str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def _done(self, out: Path | None) -> None:
        self.busy.set(f"Hotovo: {out}" if out else "Hotovo.")
        if out:
            messagebox.showinfo("Hotovo", f"Uloženo:\n{out}")

    def _fail(self, msg: str) -> None:
        self.busy.set("Chyba")
        messagebox.showerror("Převod", msg)

    def video_to_audio(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Video → audio",
            filetypes=[("Video", " ".join(f"*{e}" for e in VIDEO_EXT)), ("Vše", "*.*")],
        )
        if not paths:
            return
        delete = self.delete_src.get()

        def work():
            last = None
            for p in paths:
                src = Path(p)
                dest = src.with_suffix(".mp3")
                last = compose.extract_audio(src, dest, delete_original=delete)
            return last

        self._run("Převádím video → audio…", work)

    def audio_to_video(self, image: Path | None) -> None:
        paths = filedialog.askopenfilenames(
            title="Audio → video",
            filetypes=[("Audio", " ".join(f"*{e}" for e in AUDIO_EXT)), ("Vše", "*.*")],
        )
        if not paths:
            return
        delete = self.delete_src.get()

        def work():
            last = None
            for p in paths:
                src = Path(p)
                dest = src.with_suffix(".mp4")
                last = compose.audio_to_video(src, dest, image=image, delete_original=delete)
            return last

        self._run("Vytvářím video…", work)

    def audio_to_video_image(self) -> None:
        img = filedialog.askopenfilename(
            title="Obrázek / obal",
            filetypes=[("Obrázky", " ".join(f"*{e}" for e in IMAGE_EXT)), ("Vše", "*.*")],
        )
        if not img:
            return
        self.audio_to_video(Path(img))

    def pick_video(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("Video", " ".join(f"*{e}" for e in VIDEO_EXT)), ("Vše", "*.*")])
        if path:
            self.video_path.set(path)

    def pick_audio(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("Audio", " ".join(f"*{e}" for e in AUDIO_EXT)), ("Vše", "*.*")])
        if path:
            self.audio_path.set(path)

    def pick_yt_image(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("Obrázky", " ".join(f"*{e}" for e in IMAGE_EXT)), ("Vše", "*.*")])
        if path:
            self.yt_image.set(path)

    def do_mux(self) -> None:
        v, a = self.video_path.get().strip(), self.audio_path.get().strip()
        if not v or not a:
            messagebox.showwarning("Spojení", "Vyber video i zvuk.")
            return
        dest = Path(v).with_name(Path(v).stem + "_mux.mp4")
        mode = self.trim_mode.get()

        def work():
            if mode == "shortest":
                return compose.mux_simple(Path(v), Path(a), dest, trim_to="shortest")
            return compose.mux_simple(Path(v), Path(a), dest, trim_to="full")

        self._run("Spojuji…", work)

    def normalize_loudness(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Srovnat hlasitost",
            filetypes=[("Audio", " ".join(f"*{e}" for e in AUDIO_EXT)), ("Vše", "*.*")],
        )
        if not paths:
            return
        delete = self.delete_src.get()

        def work():
            last = None
            for p in paths:
                src = Path(p)
                dest = src.with_name(src.stem + "_loud" + src.suffix)
                last = compose.normalize_loudness(src, dest, delete_original=delete)
            return last

        self._run("Srovnávám hlasitost…", work)

    def do_yt_compose(self) -> None:
        url = self.yt_url.get().strip()
        if not url:
            messagebox.showwarning("YouTube", "Zadej URL.")
            return
        img = self.yt_image.get().strip()
        out_dir = Path(filedialog.askdirectory(title="Kam uložit?") or "")
        if not out_dir:
            return

        def work():
            import tempfile

            tmp = Path(tempfile.mkdtemp(prefix="pp_compose_"))
            audio = _download_audio(url, tmp)
            dest = out_dir / (audio.stem + ".mp4")
            return compose.audio_to_video(audio, dest, image=Path(img) if img else None)

        self._run("Stahuji a skládám…", work)

    def add_clips(self) -> None:
        paths = filedialog.askopenfilenames(
            filetypes=[
                ("Média", " ".join(f"*{e}" for e in VIDEO_EXT | AUDIO_EXT)),
                ("Vše", "*.*"),
            ]
        )
        for p in paths:
            path = Path(p)
            self.clips.append(path)
            self.clip_list.insert("end", path.name)

    def clear_clips(self) -> None:
        self.clips.clear()
        self.clip_list.delete(0, "end")

    def do_multiclip(self) -> None:
        if len(self.clips) < 2:
            messagebox.showwarning("Klipy", "Přidej alespoň 2 klipy.")
            return
        dest = Path(filedialog.asksaveasfilename(
            defaultextension=".mp3",
            filetypes=[("MP3", "*.mp3"), ("MP4", "*.mp4"), ("Vše", "*.*")],
        ) or "")
        if not dest:
            return
        mode = self.clip_mode.get()

        def work():
            if mode == "overlay":
                base = self.clips[0]
                cur = base
                tmp_dir = dest.parent
                for i, clip in enumerate(self.clips[1:], start=1):
                    mid = tmp_dir / f"_mix_{i}{dest.suffix}"
                    cur = compose.overlay_audio(cur, clip, mid)
                if cur.resolve() != dest.resolve():
                    cur.replace(dest)
                return dest
            media = "video" if dest.suffix.lower() in VIDEO_EXT else "audio"
            return compose.concat_files(self.clips, dest, media=media)

        self._run("Spojuji klipy…", work)


def _download_audio(url: str, folder: Path) -> Path:
    """Download best audio via yt_dlp into folder; return path."""
    import yt_dlp

    folder.mkdir(parents=True, exist_ok=True)
    outtmpl = str(folder / "%(title)s.%(ext)s")
    opts = {
        "format": "bestaudio/best",
        "outtmpl": outtmpl,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}],
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        title = info.get("title") or "audio"
    # Find produced mp3
    candidates = sorted(folder.glob("*.mp3"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidates:
        raise RuntimeError("Stažení zvuku selhalo.")
    return candidates[0]
