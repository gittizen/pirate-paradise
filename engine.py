import json
import os
import queue
import shutil
import subprocess
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import yt_dlp

APP_DIR = Path(__file__).resolve().parent
ARCHIVE_PATH = APP_DIR / "data" / "stazeno.json"

LOSSLESS_EXT = {"flac", "wav", "aiff", "alac"}

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class Stopped(Exception):
    pass


class Paused(Exception):
    pass


@dataclass
class Item:
    video_id: str
    url: str
    title: str
    display: str
    channel: str
    artist: str
    album: str
    duration: int | None
    thumbnail: str = ""
    ok: bool = True
    reason: str = ""
    checked: bool = True
    disc: str = ""


@dataclass
class Offer:
    key: str
    label: str
    hint: str
    selector: str
    convert: str
    extension: str
    lossless: bool
    video: bool
    bytes_per_second: int


@dataclass
class Listing:
    title: str
    kind: str
    items: list[Item] = field(default_factory=list)
    warning: str = ""
    source_height: int | None = None
    album: str = ""
    artist: str = ""
    offers: list[Offer] = field(default_factory=list)


def find_ffmpeg() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    root = Path.home() / "AppData/Local/Microsoft/WinGet/Packages"
    if root.exists():
        hits = sorted(root.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"))
        if hits:
            return str(hits[-1])
    return None


def ensure_ffmpeg_on_path(ffmpeg: str | None) -> None:
    if not ffmpeg:
        return
    folder = str(Path(ffmpeg).parent)
    current = os.environ.get("PATH", "")
    if folder.lower() not in current.lower():
        os.environ["PATH"] = folder + os.pathsep + current


def estimate_bytes(duration: int | None, offer: Offer) -> int | None:
    if not duration or duration <= 0:
        return None
    return int(duration) * offer.bytes_per_second


def default_offers() -> list[Offer]:
    return [
        Offer("mp3", "MP3, 192 kbps, stereo", "Převod na MP3. Hraje v telefonu i v autě.", "bestaudio/best", "mp3", ".mp3", False, False, 192_000 // 8),
        Offer("mp3-speech", "MP3, řeč, 96 kbps, mono", "Řeč, mono. Menší soubory, na hudbu to není.", "bestaudio/best", "mp3-speech", ".mp3", False, False, 96_000 // 8),
        Offer("audio-best", "Nejlepší zvuk beze změny", "Bez převodu. Vezme nejlepší zvuk, který server nabízí.", "bestaudio/best", "", "", False, False, 160_000 // 8),
        Offer(
            "mp4-720",
            "MP4, 720p",
            "Převod na MP4 (H.264 + AAC). Hraje skoro všude — telefon, TV, Windows.",
            "bv*[height<=720]+ba/b[height<=720]/bv*+ba/b",
            "mp4-720",
            ".mp4",
            False,
            True,
            2_500_000 // 8,
        ),
        Offer(
            "mp4-1080",
            "MP4, 1080p",
            "Převod na MP4 (H.264 + AAC). Hraje skoro všude — telefon, TV, Windows.",
            "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b",
            "mp4-1080",
            ".mp4",
            False,
            True,
            5_000_000 // 8,
        ),
        Offer("best", "Nejvyšší obraz a zvuk, MKV", "Nejvyšší obraz a zvuk bez překódování, včetně 4K, když je na serveru.", "bv*+ba/b", "", ".mkv", False, True, 16_000_000 // 8),
    ]


def choose_for_player(offers: list[Offer], player: str, kind: str) -> Offer:
    speech = kind == "audiobook"
    if player == "aac":
        playable = [offer for offer in offers if _plays_on_aac_device(offer)]
        if playable:
            return max(playable, key=lambda offer: (offer.lossless, offer.bytes_per_second))
        untouched = next((offer for offer in offers if offer.key == "audio-best"), None)
        if untouched is not None:
            return untouched
    key = "mp3-speech" if speech else "mp3"
    return next((offer for offer in offers if offer.key == key), offers[0])


def _plays_on_aac_device(offer: Offer) -> bool:
    if offer.convert or offer.video or not offer.key.startswith("audio:"):
        return False
    codec = offer.key.split(":")[1].lower() if ":" in offer.key else ""
    ext = offer.extension.lower().lstrip(".")
    return codec in {"aac", "mp4a", "mp3", "alac"} or ext in {"m4a", "m4b", "mp3", "mp4"}


def offers_from_info(info: dict | None) -> list[Offer]:
    if not info:
        return default_offers()
    defaults = default_offers()
    by_key = {offer.key: offer for offer in defaults}
    found: list[Offer] = []
    seen: set[tuple] = set()
    # Standard convert options first
    found.append(by_key["mp3"])
    found.append(by_key["mp3-speech"])

    # All source audio variants (labeled beze změny)
    audios = [fmt for fmt in info.get("formats") or [] if _audio_only(fmt)]
    audios.sort(key=lambda fmt: (_lossless(fmt), fmt.get("abr") or 0, fmt.get("tbr") or 0), reverse=True)
    for fmt in audios:
        codec = (fmt.get("acodec") or "audio").split(".")[0]
        ext = (fmt.get("ext") or "m4a").lower()
        abr = fmt.get("abr") or 0
        channels = _channels_text(fmt)
        bucket = (codec, ext, int(abr // 8), channels)
        if bucket in seen:
            continue
        seen.add(bucket)
        lossless = _lossless(fmt)
        detail = _audio_detail(fmt)
        if lossless:
            label = f"Zvuk beze změny, {detail}, bezeztrátový"
            hint = "Původní bezeztrátový zvuk, bez převodu."
            rate = int((abr or 900) * 1000 / 8)
        else:
            label = f"Zvuk beze změny, {detail}"
            hint = "Bez převodu. Kvalita je taková, jakou nabízí server."
            rate = int((abr or 128) * 1000 / 8)
        found.append(Offer(
            f"audio:{codec}:{ext}:{int(round(abr)) if abr else 0}:{channels or 'ch'}",
            label,
            hint,
            _audio_selector(fmt),
            "",
            f".{ext}",
            lossless,
            False,
            rate,
        ))

    # Concrete "best audio unchanged" — same pick yt-dlp bestaudio would prefer
    if audios:
        best_audio = audios[0]
        detail = _audio_detail(best_audio)
        ext = (best_audio.get("ext") or "m4a").lower()
        abr = best_audio.get("abr") or 0
        found.append(Offer(
            "audio-best",
            f"Nejlepší zvuk beze změny — {detail}",
            "Bez převodu. Konkrétní nejlepší zvuk, který server nabízí.",
            _audio_selector(best_audio),
            "",
            f".{ext}",
            _lossless(best_audio),
            False,
            int((abr or 160) * 1000 / 8),
        ))
    else:
        found.append(by_key["audio-best"])

    # Universal video convert (like MP3 for audio)
    found.append(by_key["mp4-720"])
    found.append(by_key["mp4-1080"])

    # All source video heights (beze změny / bez překódování)
    heights = sorted(
        {
            int(fmt["height"])
            for fmt in info.get("formats") or []
            if fmt.get("height") and fmt.get("vcodec") not in (None, "none")
        },
        reverse=True,
    )
    for height in heights:
        group = [
            fmt
            for fmt in info.get("formats") or []
            if fmt.get("height") and int(fmt["height"]) == height and fmt.get("vcodec") not in (None, "none")
        ]
        best = max(group, key=lambda fmt: fmt.get("tbr") or 0)
        codec = (best.get("vcodec") or "video").split(".")[0]
        tbr = best.get("tbr") or (2500 if height <= 720 else 8000 if height <= 1080 else 16000)
        found.append(Offer(
            f"video:{height}",
            f"Obraz {height}p, {codec}, MKV beze změny",
            "Obraz i zvuk beze změny (bez překódování), v rozlišení, které server má.",
            f"bv*[height={height}]+ba/b[height={height}]",
            "",
            ".mkv",
            False,
            True,
            int(tbr * 1000 / 8),
        ))
    found.append(by_key["best"])
    return found


def list_url(url: str, whole_playlist: bool) -> Listing:
    info = _extract(url, whole_playlist, flat=whole_playlist)
    if info is None:
        raise RuntimeError("Z odkazu se nic nenačetlo.")
    entries = info.get("entries")
    if entries is not None:
        items = [_item_from_entry(entry) for entry in entries if entry]
        kind = "playlist"
        title = info.get("title") or info.get("playlist_title") or "Playlist"
        playlist_id = str(info.get("id") or "")
        warning = _playlist_warning(playlist_id, url)
        probed = _probe_info(items)
        height = _best_height(probed) if probed else None
        listing = Listing(
            title=title, kind=kind, items=items, warning=warning, source_height=height, album=title,
            offers=offers_from_info(probed),
        )
        fill_display_names(listing)
        return listing
    item = _item_from_entry(info)
    height = info.get("height")
    if height is None:
        height = _best_height(info)
    album = info.get("album") or ""
    artist = info.get("artist") or info.get("uploader") or info.get("channel") or ""
    if info.get("track"):
        item.display = info["track"]
    listing = Listing(
        title=info.get("title") or item.display,
        kind="video",
        items=[item],
        source_height=int(height) if height else None,
        album=album,
        artist=artist,
        offers=offers_from_info(info),
    )
    fill_display_names(listing)
    return listing


def fill_display_names(listing: Listing) -> None:
    for item in listing.items:
        if not item.ok:
            item.display = item.title or "Nedostupné"
            continue
        if item.artist:
            continue
        pair = _split_display(item.display or item.title)
        if pair:
            item.artist = pair[0]
            item.display = pair[1]
    artists = {item.artist for item in listing.items if item.ok and item.artist}
    if len(artists) == 1:
        listing.artist = artists.pop()
    elif not listing.artist:
        channels = {item.channel for item in listing.items if item.ok and item.channel}
        if len(channels) == 1:
            listing.artist = channels.pop()
    if listing.artist.endswith(" - Topic"):
        listing.artist = listing.artist[: -len(" - Topic")].strip()
    albums = {item.album for item in listing.items if item.ok and item.album}
    if len(albums) == 1:
        listing.album = albums.pop()


def _split_display(title: str):
    from names import split_artist

    return split_artist(title)


def _unwrap(error: BaseException) -> BaseException | None:
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        if isinstance(current, (Stopped, Paused)):
            return current
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return None


def wait_if_paused(pause, cancel, on_status=None) -> None:
    announced = False
    while pause is not None and pause.is_set():
        if cancel.is_set():
            raise Stopped("zrušeno")
        if on_status and not announced:
            on_status("Pozastaveno")
            announced = True
        time.sleep(0.25)


def download_to(
    item: Item,
    folder: Path,
    stem: str,
    offer: Offer,
    loudness: bool,
    gain_db: float,
    cancel,
    on_progress,
    pause=None,
    on_status=None,
    denoise: str | bool = False,
) -> tuple[Path, str]:
    denoise_level = normalize_denoise(denoise)
    ffmpeg = find_ffmpeg()
    ensure_ffmpeg_on_path(ffmpeg)
    needs_ffmpeg = (
        bool(offer.convert or offer.video)
        or loudness
        or denoise_level != "off"
        or abs(gain_db) >= 0.1
    )
    if needs_ffmpeg and ffmpeg is None:
        raise RuntimeError("Chybí ffmpeg. Nainstaluj ho příkazem winget install Gyan.FFmpeg a program spusť znovu.")
    folder.mkdir(parents=True, exist_ok=True)
    finished: list[str] = []

    def hook(event: dict) -> None:
        if cancel.is_set():
            raise Stopped("zrušeno")
        if pause is not None and pause.is_set():
            raise Paused()
        status = event.get("status")
        if status == "finished" and event.get("filename"):
            finished.append(event["filename"])
            return
        if status != "downloading" or on_progress is None:
            return
        if on_status:
            on_status("")
        total = event.get("total_bytes") or event.get("total_bytes_estimate") or 0
        done = event.get("downloaded_bytes") or 0
        if total:
            on_progress(0.08 + 0.67 * (done / total), event.get("eta"))
        else:
            on_progress(None, event.get("eta"))

    if on_status:
        on_status("Připravuji video")
    wait_if_paused(pause, cancel, on_status)
    options = _download_options(folder, stem, offer, hook)
    with _CancelDL(options, cancel) as ydl:
        try:
            info = ydl.extract_info(item.url, download=True)
        except Stopped:
            raise
        except Paused:
            raise
        except Exception as error:
            signal = _unwrap(error)
            if isinstance(signal, Stopped) or cancel.is_set():
                raise Stopped("zrušeno") from error
            if isinstance(signal, Paused) or (pause is not None and pause.is_set()):
                raise Paused() from error
            raise RuntimeError(explain(error)) from error
    source = _result_path(info, finished, folder, stem)
    if source is None:
        raise RuntimeError("Soubor se po stažení nenašel.")
    if offer.convert in ("mp4-720", "mp4-1080"):
        final = _finish_mp4(
            source, folder, stem, offer, ffmpeg, cancel, pause, on_status, on_progress, item.duration,
        )
    else:
        final = _finish_audio(
            source,
            folder,
            stem,
            offer,
            loudness,
            gain_db,
            ffmpeg,
            cancel,
            pause,
            on_status,
            on_progress,
            item.duration,
            denoise=denoise_level,
        )
    remember(item.video_id, final)
    thumbnail = (info or {}).get("thumbnail") or item.thumbnail or ""
    return final, thumbnail


def already_downloaded(video_id: str) -> Path | None:
    archive = _read_archive()
    raw = archive.get(video_id)
    if not raw:
        return None
    path = Path(raw)
    return path if path.exists() else None


def remember(video_id: str, path: Path) -> None:
    if not video_id:
        return
    archive = _read_archive()
    archive[video_id] = str(path)
    ARCHIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
    ARCHIVE_PATH.write_text(json.dumps(archive, ensure_ascii=False, indent=2), encoding="utf-8")


def explain(error: Exception) -> str:
    text = " ".join(str(error).split())
    lowered = text.lower()
    if "sign in" in lowered or "confirm your age" in lowered or "age" in lowered and "restricted" in lowered:
        return "Video je na serveru omezené a bez přihlášení nejde stáhnout."
    if "private" in lowered:
        return "Video je soukromé."
    if "not available" in lowered or "unavailable" in lowered or "removed" in lowered:
        return "Video není dostupné."
    if "does not contain a video" in lowered or "unsupported url" in lowered:
        return "Z toho odkazu nejde vzít jedno video. Zapni Celý playlist."
    if "ffmpeg" in lowered:
        return "Chybí ffmpeg, bez něj nejde video složit ani převést zvuk."
    if len(text) > 180:
        return text[:180] + "…"
    return text or "Stažení selhalo."


def _extract(url: str, whole_playlist: bool, flat: bool) -> dict | None:
    options = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "ignoreerrors": True,
        "noplaylist": not whole_playlist,
        "extract_flat": "in_playlist" if flat else False,
        "lazy_playlist": False,
        "socket_timeout": 30,
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        try:
            return ydl.extract_info(url, download=False)
        except Exception as error:
            raise RuntimeError(explain(error)) from error


def _item_from_entry(entry: dict) -> Item:
    title = (entry.get("title") or "").strip()
    lowered = title.lower()
    unavailable = lowered in {"[private video]", "[deleted video]", "[unavailable video]"} or entry.get("availability") in {
        "private",
        "needs_auth",
        "premium_only",
        "subscriber_only",
        "unavailable",
    }
    url = _entry_url(entry)
    video_id = str(entry.get("id") or url)
    duration = entry.get("duration")
    thumbnail = _thumbnail(entry)
    seconds = int(duration) if isinstance(duration, (int, float)) and duration > 0 else None
    if entry.get("is_live") or entry.get("live_status") in {"is_live", "is_upcoming"}:
        return Item(
            video_id, url, title or "Živé vysílání", title or "Živé vysílání",
            "", "", "", None, thumbnail, False, "živé vysílání", False,
        )
    if unavailable or not url:
        reason = "nedostupné" if unavailable else "bez odkazu"
        return Item(
            video_id, url, title or "Nedostupné", title or "Nedostupné",
            "", "", "", seconds, thumbnail, False, reason, False,
        )
    from names import clean_title

    display = clean_title(entry.get("track") or title)
    channel = entry.get("channel") or entry.get("uploader") or ""
    artist = entry.get("artist") or ""
    album = entry.get("album") or ""
    return Item(video_id, url, title, display, channel, artist, album, seconds, thumbnail, True, "", True)


def _entry_url(entry: dict) -> str:
    for key in ("webpage_url", "url", "original_url"):
        value = entry.get(key) or ""
        if isinstance(value, str) and value.startswith("http"):
            return value
    video_id = entry.get("id")
    extractor = (entry.get("ie_key") or entry.get("extractor_key") or entry.get("extractor") or "").lower()
    if video_id and "youtube" in extractor:
        return f"https://www.youtube.com/watch?v={video_id}"
    if video_id and extractor == "" and len(str(video_id)) == 11:
        return f"https://www.youtube.com/watch?v={video_id}"
    return ""


def _playlist_warning(playlist_id: str, url: str) -> str:
    token = playlist_id.upper()
    lowered = url.lower()
    if token.startswith("RD") or "start_radio" in lowered:
        return "Tohle je mix. Seznam není stálý a příště může být jiný."
    if token in {"WL", "LL"} or "list=wl" in lowered or "list=ll" in lowered:
        return "Oblíbené a Přehrát později jsou vázané na účet. Bez přihlášení je server neukáže."
    return ""


def _probe_info(items: list[Item]) -> dict | None:
    first = next((item for item in items if item.ok and item.url), None)
    if first is None:
        return None
    try:
        return _extract(first.url, whole_playlist=False, flat=False)
    except Exception:
        return None


def _audio_only(fmt: dict) -> bool:
    audio = fmt.get("acodec")
    video = fmt.get("vcodec")
    return audio not in (None, "none") and video in (None, "none")


def _lossless(fmt: dict) -> bool:
    codec = (fmt.get("acodec") or "").lower()
    ext = (fmt.get("ext") or "").lower()
    if ext in LOSSLESS_EXT:
        return True
    return codec.startswith(("flac", "alac", "pcm", "wav"))


def _codec_name(codec: str) -> str:
    names = {"opus": "Opus", "mp4a": "AAC", "aac": "AAC", "vorbis": "Vorbis", "flac": "FLAC", "alac": "ALAC", "mp3": "MP3", "wav": "WAV"}
    return names.get(codec.lower(), codec.upper())


def _channels_text(fmt: dict) -> str:
    count = fmt.get("audio_channels")
    try:
        count = int(count) if count is not None else None
    except (TypeError, ValueError):
        count = None
    if count == 1:
        return "mono"
    if count == 2:
        return "stereo"
    if count and count > 2:
        return f"{count} kanálů"
    note = str(fmt.get("format_note") or "").casefold()
    if "mono" in note:
        return "mono"
    if "stereo" in note:
        return "stereo"
    return ""


def _audio_detail(fmt: dict) -> str:
    codec = (fmt.get("acodec") or "audio").split(".")[0]
    name = _codec_name(codec)
    ext = (fmt.get("ext") or "").lower()
    abr = fmt.get("abr") or 0
    kbps = int(round(abr)) if abr else 0
    channels = _channels_text(fmt)
    parts = [name]
    if kbps:
        parts.append(f"{kbps} kbps")
    if channels:
        parts.append(channels)
    text = ", ".join(parts)
    if ext:
        text += f" (.{ext})"
    return text


def _audio_selector(fmt: dict) -> str:
    codec = (fmt.get("acodec") or "").split(".")[0]
    ext = fmt.get("ext") or "m4a"
    format_id = fmt.get("format_id") or ""
    parts = []
    if format_id:
        parts.append(str(format_id))
    if codec:
        parts.append(f"bestaudio[acodec^={codec}][ext={ext}]")
        parts.append(f"bestaudio[acodec^={codec}]")
    parts.append("bestaudio/best")
    return "/".join(parts)


def _best_height(info: dict) -> int | None:
    heights = []
    for fmt in info.get("formats") or []:
        height = fmt.get("height")
        if height and fmt.get("vcodec") not in (None, "none"):
            heights.append(int(height))
    if heights:
        return max(heights)
    height = info.get("height")
    return int(height) if height else None


def _download_options(folder: Path, stem: str, offer: Offer, hook) -> dict:
    options = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "continuedl": True,
        "retries": 3,
        "fragment_retries": 3,
        "noplaylist": True,
        "outtmpl": str(folder / f"{stem.replace('%', '%%')}.%(ext)s"),
        "progress_hooks": [hook],
        "windowsfilenames": True,
        "socket_timeout": 30,
    }
    options["format"] = offer.selector or "bestaudio/best"
    if offer.video:
        options["merge_output_format"] = "mkv"
    return options


def _result_path(info: dict | None, finished: list[str], folder: Path, stem: str) -> Path | None:
    downloads = (info or {}).get("requested_downloads") or []
    for item in reversed(downloads):
        raw = item.get("filepath")
        if raw and Path(raw).exists():
            return Path(raw)
    for raw in reversed(finished):
        if raw and Path(raw).exists() and not str(raw).endswith(".part"):
            return Path(raw)
    matches = [
        path
        for path in folder.iterdir()
        if path.is_file() and path.stem == stem and not path.name.endswith(".part") and path.suffix.lower() != ".json"
    ]
    return matches[0] if matches else None


def _thumbnail(entry: dict) -> str:
    if entry.get("thumbnail"):
        return entry["thumbnail"]
    thumbs = entry.get("thumbnails") or []
    if thumbs and isinstance(thumbs[-1], dict):
        return thumbs[-1].get("url") or ""
    return ""


class _CancelDL(yt_dlp.YoutubeDL):
    def __init__(self, params, cancel):
        super().__init__(params)
        self._cancel = cancel

    def urlopen(self, req):
        if self._cancel is not None and self._cancel.is_set():
            raise Stopped("zrušeno")
        response = super().urlopen(req)
        return _CancelBody(response, self._cancel)


class _CancelBody:
    def __init__(self, response, cancel):
        self._response = response
        self._cancel = cancel

    def read(self, *args, **kwargs):
        if self._cancel is not None and self._cancel.is_set():
            raise Stopped("zrušeno")
        return self._response.read(*args, **kwargs)

    def __enter__(self):
        enter = getattr(self._response, "__enter__", None)
        return self if enter is None else type(self)(enter(), self._cancel)

    def __exit__(self, exc_type, exc, traceback):
        exit_ = getattr(self._response, "__exit__", None)
        if exit_ is not None:
            return exit_(exc_type, exc, traceback)
        closer = getattr(self._response, "close", None)
        if closer is not None:
            closer()
        return False

    def __getattr__(self, name):
        return getattr(self._response, name)


def _clock_seconds(text: str) -> float:
    hours, minutes, seconds = text.strip().split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _run_ffmpeg(command: list[str], cancel, on_time=None) -> str:
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=CREATE_NO_WINDOW,
    )
    lines: queue.Queue = queue.Queue()

    def read_out() -> None:
        if proc.stdout is None:
            lines.put(None)
            return
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)

    errors: list[str] = []

    def read_err() -> None:
        if proc.stderr is not None:
            errors.append(proc.stderr.read())

    threading.Thread(target=read_out, daemon=True).start()
    err_thread = threading.Thread(target=read_err, daemon=True)
    err_thread.start()
    stopped = False
    while True:
        if cancel is not None and cancel.is_set():
            stopped = True
            break
        try:
            line = lines.get(timeout=0.2)
        except queue.Empty:
            if proc.poll() is not None:
                break
            continue
        if line is None:
            break
        if on_time is not None and line.startswith("out_time="):
            try:
                on_time(_clock_seconds(line.split("=", 1)[1]))
            except ValueError:
                pass
    if proc.poll() is None:
        proc.kill()
    try:
        code = proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        code = proc.wait(timeout=5)
    err_thread.join(timeout=2)
    if stopped or (cancel is not None and cancel.is_set()):
        raise Stopped("zrušeno")
    stderr = errors[0] if errors else ""
    if code != 0:
        tail = (stderr or "").strip().splitlines()
        detail = tail[-1] if tail else "ffmpeg skončil chybou"
        raise RuntimeError(detail)
    return stderr


def parse_lufs(text: str) -> float | None:
    for line in text.splitlines():
        if "LUFS" not in line or "I:" not in line:
            continue
        token = line.split("I:", 1)[1].replace("LUFS", "").strip().split()
        if not token:
            continue
        try:
            return float(token[0])
        except ValueError:
            continue
    return None


def measure_lufs(url: str, cancel=None) -> float | None:
    ffmpeg = find_ffmpeg()
    if ffmpeg is None or not url:
        return None
    if cancel is not None and cancel.is_set():
        return None
    info = _extract(url, whole_playlist=False, flat=False)
    if not info:
        return None
    formats = [fmt for fmt in info.get("formats") or [] if fmt.get("url") and fmt.get("acodec") not in (None, "none")]
    audio = [fmt for fmt in formats if _audio_only(fmt)] or formats
    if not audio:
        return None
    best = max(audio, key=lambda fmt: (fmt.get("abr") or 0, fmt.get("tbr") or 0))
    headers = best.get("http_headers") or info.get("http_headers") or {}
    command = [ffmpeg, "-hide_banner", "-nostats", "-rw_timeout", "15000000", "-t", "30"]
    agent = headers.get("User-Agent") or headers.get("user-agent")
    if agent:
        command += ["-user_agent", agent]
    extra = "".join(
        f"{key}: {value}\r\n"
        for key, value in headers.items()
        if key.lower() != "user-agent" and isinstance(value, str)
    )
    if extra:
        command += ["-headers", extra]
    command += ["-i", best["url"], "-af", "ebur128", "-f", "null", "-"]
    try:
        stderr = _run_ffmpeg(command, cancel)
    except (Stopped, RuntimeError):
        return None
    return parse_lufs(stderr)


def _place_original(source: Path, folder: Path, stem: str, offer: Offer, ffmpeg: str | None, cancel=None) -> Path:
    extension = offer.extension or source.suffix
    target = folder / f"{stem}{extension}"
    if source.suffix.lower() == target.suffix.lower():
        if source.resolve() != target.resolve():
            if target.exists():
                target.unlink()
            source.replace(target)
        return target
    if offer.video and not offer.convert and ffmpeg:
        copied = folder / f"{stem}.mkv"
        try:
            _run_ffmpeg(
                [ffmpeg, "-y", "-hide_banner", "-nostats", "-progress", "pipe:1", "-i", str(source), "-c", "copy", str(copied)],
                cancel,
            )
        except Stopped:
            copied.unlink(missing_ok=True)
            raise
        except RuntimeError:
            if copied.exists() and copied.stat().st_size == 0:
                copied.unlink()
        else:
            if copied.exists() and copied.stat().st_size > 0:
                if source.resolve() != copied.resolve():
                    source.unlink(missing_ok=True)
                return copied
    return source


def _finish_mp4(
    source: Path,
    folder: Path,
    stem: str,
    offer: Offer,
    ffmpeg: str | None,
    cancel,
    pause=None,
    on_status=None,
    on_progress=None,
    duration: int | None = None,
) -> Path:
    if ffmpeg is None:
        raise RuntimeError("Chybí ffmpeg, MP4 bez něj nesložím.")
    if on_status:
        on_status("Převádím video do MP4")
    wait_if_paused(pause, cancel, on_status)
    height = 720 if offer.convert == "mp4-720" else 1080
    target = folder / f"{stem}.mp4"
    temporary = folder / f"{stem}.prechod.mp4"
    out = temporary if source.resolve() == target.resolve() else target
    if cancel.is_set():
        raise Stopped("zrušeno")
    # Scale down only when source is taller; keep aspect ratio
    scale = f"scale=-2:'min({height},ih)'"
    command = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-nostats",
        "-progress",
        "pipe:1",
        "-i",
        str(source),
        "-vf",
        scale,
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "23",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        str(out),
    ]

    def on_time(seconds: float) -> None:
        if on_progress is None or not duration:
            return
        ratio = min(1.0, max(0.0, seconds / duration))
        on_progress(0.75 + 0.25 * ratio, None)

    try:
        _run_ffmpeg(command, cancel, on_time)
    except Stopped:
        out.unlink(missing_ok=True)
        raise
    if source.resolve() != out.resolve() and source.exists():
        source.unlink()
    if out != target:
        if target.exists():
            target.unlink()
        out.replace(target)
    return target


def normalize_denoise(value) -> str:
    """off | mild | medium — accepts legacy bool True/False."""
    if value in ("off", "mild", "medium"):
        return value
    if value is True or value in (1, "1", "true", "True", "yes"):
        return "mild"
    return "off"


def _speech_filters(denoise, loudness: bool, gain_db: float) -> list[str]:
    """Best fixed pipeline: denoise → loudnorm → gain. Never trims pauses."""
    level = normalize_denoise(denoise)
    filters: list[str] = []
    if level == "mild":
        # Same as first release — gentle hiss reduction
        filters.append("highpass=f=80")
        filters.append("afftdn=nr=10:nf=-20")
    elif level == "medium":
        # Stronger for noisy audiobook rips; still no silence trimming
        filters.append("highpass=f=70")
        filters.append("afftdn=nr=18:nf=-28")
    if loudness:
        filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    if abs(gain_db) >= 0.1:
        filters.append(f"volume={gain_db:.1f}dB")
    return filters


def process_audio_file(
    path: Path,
    *,
    loudness: bool = False,
    denoise: str | bool = "off",
    gain_db: float = 0,
    cancel=None,
) -> Path:
    """Apply the same speech pipeline used for downloads to a local file."""
    path = Path(path)
    denoise_level = normalize_denoise(denoise)
    if denoise_level == "off" and not loudness and abs(gain_db) < 0.1:
        return path
    ffmpeg = find_ffmpeg()
    ensure_ffmpeg_on_path(ffmpeg)
    if ffmpeg is None:
        raise RuntimeError("Chybí ffmpeg, úpravu zvuku bez něj nesložím.")
    filters = _speech_filters(denoise_level, loudness, gain_db)
    offer = Offer(
        "local",
        "local",
        "",
        "",
        "",
        path.suffix.lower() or ".m4a",
        False,
        False,
        0,
    )
    ext, encode = _audio_encode_args(offer, path)
    temporary = path.parent / f"{path.stem}.prechod{ext}"
    target = path if ext.casefold() == path.suffix.casefold() else path.with_suffix(ext)
    if temporary.exists():
        temporary.unlink()
    command = [ffmpeg, "-y", "-hide_banner", "-nostats", "-progress", "pipe:1", "-i", str(path)]
    if filters:
        command += ["-af", ",".join(filters)]
    command += encode
    command.append(str(temporary))
    try:
        _run_ffmpeg(command, cancel)
    except Stopped:
        temporary.unlink(missing_ok=True)
        raise
    if target.resolve() == path.resolve():
        path.unlink(missing_ok=True)
        temporary.replace(path)
        return path
    if target.exists() and target.resolve() != temporary.resolve():
        target.unlink()
    temporary.replace(target)
    if path.resolve() != target.resolve() and path.exists():
        path.unlink(missing_ok=True)
    return target


def _audio_encode_args(offer: Offer, source: Path) -> tuple[str, list[str]]:
    if offer.convert == "mp3-speech":
        return ".mp3", ["-ac", "1", "-ar", "44100", "-c:a", "libmp3lame", "-b:a", "96k"]
    if offer.convert == "mp3":
        return ".mp3", ["-c:a", "libmp3lame", "-b:a", "192k"]
    ext = (offer.extension or source.suffix or ".m4a").lower()
    if not ext.startswith("."):
        ext = f".{ext}"
    if ext == ".mp3":
        return ".mp3", ["-c:a", "libmp3lame", "-b:a", "192k"]
    if ext in {".m4a", ".mp4", ".aac"}:
        return ".m4a", ["-c:a", "aac", "-b:a", "192k"]
    if ext in {".opus", ".webm", ".ogg"}:
        return ".opus", ["-c:a", "libopus", "-b:a", "128k"]
    if ext == ".flac":
        return ".flac", ["-c:a", "flac"]
    return ".m4a", ["-c:a", "aac", "-b:a", "192k"]


def _finish_audio(
    source: Path,
    folder: Path,
    stem: str,
    offer: Offer,
    loudness: bool,
    gain_db: float,
    ffmpeg: str | None,
    cancel,
    pause=None,
    on_status=None,
    on_progress=None,
    duration: int | None = None,
    denoise: str | bool = False,
) -> Path:
    # Video remux paths stay untouched (denoise/loudness apply to audio downloads only)
    if offer.video and offer.convert not in ("mp3", "mp3-speech"):
        return _place_original(source, folder, stem, offer, ffmpeg, cancel)

    denoise_level = normalize_denoise(denoise)
    convert_mp3 = offer.convert in ("mp3", "mp3-speech")
    process = convert_mp3 or denoise_level != "off" or loudness or abs(gain_db) >= 0.1
    if not process:
        return _place_original(source, folder, stem, offer, ffmpeg, cancel)
    if ffmpeg is None:
        raise RuntimeError("Chybí ffmpeg, úpravu zvuku bez něj nesložím.")

    filters = _speech_filters(denoise_level, loudness, gain_db)
    ext, encode = _audio_encode_args(offer, source)
    if on_status:
        if denoise_level != "off" and loudness:
            on_status("Odšumuji a srovnávám hlasitost")
        elif denoise_level == "medium":
            on_status("Odšumuji zvuk (středně)")
        elif denoise_level == "mild":
            on_status("Odšumuji zvuk")
        elif convert_mp3:
            on_status("Převádím zvuk")
        else:
            on_status("Upravuji zvuk")
    wait_if_paused(pause, cancel, on_status)
    target = folder / f"{stem}{ext}"
    temporary = folder / f"{stem}.prechod{ext}"
    if cancel.is_set():
        raise Stopped("zrušeno")
    command = [ffmpeg, "-y", "-hide_banner", "-nostats", "-progress", "pipe:1", "-i", str(source)]
    if filters:
        command += ["-af", ",".join(filters)]
    command += encode
    command.append(str(temporary if source.resolve() == target.resolve() else target))
    output_path = Path(command[-1])

    def on_time(seconds: float) -> None:
        if on_progress is None or not duration:
            return
        ratio = min(1.0, max(0.0, seconds / duration))
        on_progress(0.75 + 0.25 * ratio, None)

    try:
        _run_ffmpeg(command, cancel, on_time)
    except Stopped:
        output_path.unlink(missing_ok=True)
        raise
    if source.resolve() != output_path.resolve() and source.exists():
        source.unlink()
    if output_path != target:
        if target.exists():
            target.unlink()
        output_path.replace(target)
    return target


def fetch_thumbnail(url: str, folder: Path) -> Path | None:
    if not url:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    suffix = ".jpg"
    lowered = url.lower().split("?")[0]
    for ext in (".png", ".webp", ".jpeg", ".jpg"):
        if lowered.endswith(ext):
            suffix = ext
            break
    target = folder / f"_miniatura{suffix}"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            target.write_bytes(response.read())
    except Exception:
        return None
    return target


def _read_archive() -> dict:
    if not ARCHIVE_PATH.exists():
        return {}
    try:
        return json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
