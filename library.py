import base64
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from mutagen import File
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, COMM, ID3, TALB, TCMP, TCON, TDRC, TIT2, TLAN, TPE1, TPE2, TPOS, TPUB, TRCK, TXXX, TYER
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4Cover
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis

AUDIO_EXT = {".mp3", ".m4a", ".m4b", ".flac", ".ogg", ".opus"}
BACKUP_PREFIX = "zaloha-stitku-"


@dataclass
class Tags:
    title: str = ""
    artist: str = ""
    album: str = ""
    album_artist: str = ""
    year: str = ""
    genre: str = ""
    narrator: str = ""
    track: str = ""
    disc: str = ""
    release_type: str = ""
    label: str = ""
    subgenre: str = ""
    language: str = ""
    has_cover: bool = False


def collect_audio(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for path in paths:
        candidates = path.rglob("*") if path.is_dir() else [path]
        for candidate in candidates:
            if not candidate.is_file():
                continue
            if candidate.suffix.lower() not in AUDIO_EXT:
                continue
            resolved = candidate.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            found.append(candidate)
    return found


def read_tags(path: Path) -> Tags:
    audio = File(path)
    if audio is None:
        raise ValueError(f"{path.name} není zvukový soubor, který umím přečíst.")
    if isinstance(audio, MP3):
        return _read_mp3(audio)
    if isinstance(audio, MP4):
        return _read_mp4(audio)
    if isinstance(audio, (FLAC, OggVorbis, OggOpus)):
        return _read_vorbis(audio)
    raise ValueError(f"{path.name} má nepodporovaný typ.")


def apply_tags(path: Path, changes: dict, cover: bytes | None = None) -> None:
    audio = File(path)
    if audio is None:
        raise ValueError(f"{path.name} nejde otevřít.")
    if isinstance(audio, MP3):
        _write_mp3(path, changes, cover)
    elif isinstance(audio, MP4):
        _write_mp4(audio, changes, cover)
    elif isinstance(audio, (FLAC, OggVorbis, OggOpus)):
        _write_vorbis(audio, changes, cover)
    else:
        raise ValueError(f"{path.name} má nepodporovaný typ.")


def prepare_cover(path: Path, square: bool = False) -> bytes:
    from io import BytesIO

    from PIL import Image

    image = fit_cover(Image.open(path).convert("RGB"), square)
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=88)
    return buffer.getvalue()


def fit_cover(image, square: bool, size: int = 800):
    from PIL import Image

    resampling = Image.Resampling.LANCZOS
    if square:
        width, height = image.size
        side = min(width, height)
        left = (width - side) // 2
        top = (height - side) // 2
        image = image.crop((left, top, left + side, top + side))
        return image.resize((size, size), resampling)
    width, height = image.size
    scale = min(size / width, size / height)
    resized = image.resize((max(1, round(width * scale)), max(1, round(height * scale))), resampling)
    canvas = Image.new("RGB", (size, size), (0, 0, 0))
    canvas.paste(resized, ((size - resized.width) // 2, (size - resized.height) // 2))
    return canvas


def describe_audio(path: Path) -> str:
    audio = File(path)
    if audio is None or audio.info is None:
        return path.suffix.lower().lstrip(".").upper()
    info = audio.info
    if isinstance(audio, MP3):
        kbps = int((info.bitrate or 0) / 1000)
        channels = _channels(getattr(info, "channels", None), getattr(info, "mode", None))
        return f"MP3, {kbps} kbps, {channels}" if kbps else f"MP3, {channels}"
    if isinstance(audio, MP4):
        codec = (getattr(info, "codec", None) or "AAC").upper()
        kbps = int((getattr(info, "bitrate", 0) or 0) / 1000)
        return f"{codec}, {kbps} kbps" if kbps else codec
    if isinstance(audio, FLAC):
        bits = getattr(info, "bits_per_sample", None)
        rate = getattr(info, "sample_rate", None)
        text = "FLAC, bezeztrátový"
        if bits:
            text += f", {bits} bit"
        if rate:
            text += f", {rate} Hz"
        return text
    codec = type(audio).__name__.replace("Ogg", "").replace("Vorbis", "Vorbis")
    kbps = int((getattr(info, "bitrate", 0) or 0) / 1000)
    channels = _channels(getattr(info, "channels", None), None)
    if kbps:
        return f"{codec}, {kbps} kbps, {channels}"
    return f"{codec}, {channels}"


def _channels(count, mode) -> str:
    if count == 1 or mode == 3:
        return "mono"
    if count == 2:
        return "stereo"
    if count:
        return f"{count} kanály"
    return "stereo"


def write_cover_file(folder: Path, jpeg: bytes) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "cover.jpg").write_bytes(jpeg)


def write_m3u(folder: Path, filename: str, rows: list[tuple[str, str, int | None]]) -> None:
    lines = ["#EXTM3U"]
    for name, display, duration in rows:
        length = int(duration) if duration else -1
        lines.append(f"#EXTINF:{length},{display}")
        lines.append(name)
    (folder / filename).write_text("\n".join(lines) + "\n", encoding="utf-8")


def save_backup(folder: Path, records: list[dict]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = folder / f"{BACKUP_PREFIX}{stamp}.json"
    path.write_text(
        json.dumps({"files": records}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def latest_backup(folder: Path) -> Path | None:
    found = sorted(folder.glob(f"{BACKUP_PREFIX}*.json"))
    return found[-1] if found else None


def load_backup(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("files") or []


def _disc_number(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    number = text.split("/", 1)[0].strip()
    return number if number.isdigit() else ""


def _txxx(tags, desc: str) -> str:
    if not tags:
        return ""
    for frame in tags.getall("TXXX"):
        if frame.desc == desc and frame.text:
            return str(frame.text[0]).strip()
    return ""


def _set_txxx(tags, desc: str, value: str) -> None:
    kept = [frame for frame in tags.getall("TXXX") if frame.desc != desc]
    tags.delall("TXXX")
    for frame in kept:
        tags.add(frame)
    if value:
        tags.add(TXXX(encoding=3, desc=desc, text=str(value)))


def _mp4_free(tags, name: str) -> str:
    key = f"----:com.apple.iTunes:{name}"
    value = tags.get(key)
    if not value:
        return ""
    raw = value[0]
    return raw.decode("utf-8", "replace").strip() if isinstance(raw, bytes) else str(raw).strip()


def _set_mp4_free(tags, name: str, value: str) -> None:
    key = f"----:com.apple.iTunes:{name}"
    if value:
        tags[key] = [str(value).encode("utf-8")]
    elif key in tags:
        del tags[key]


def _mp4_disk(tags) -> str:
    raw = tags.get("disk")
    if not raw:
        return ""
    number = raw[0][0]
    return str(number) if number else ""


def _text_frame(tags, key: str) -> str:
    frame = tags.get(key) if tags else None
    if not frame or not getattr(frame, "text", None):
        return ""
    return str(frame.text[0]).strip()


def _read_mp3(audio: MP3) -> Tags:
    tags = audio.tags
    narrator = ""
    if tags:
        for comment in tags.getall("COMM"):
            if comment.desc == "vypravěč" and comment.text:
                narrator = str(comment.text[0]).strip()
                break
    return Tags(
        title=_text_frame(tags, "TIT2"),
        artist=_text_frame(tags, "TPE1"),
        album=_text_frame(tags, "TALB"),
        album_artist=_text_frame(tags, "TPE2"),
        year=_text_frame(tags, "TDRC") or _text_frame(tags, "TYER"),
        genre=_text_frame(tags, "TCON"),
        narrator=narrator,
        track=_text_frame(tags, "TRCK"),
        disc=_disc_number(_text_frame(tags, "TPOS")),
        release_type=_txxx(tags, "RELEASETYPE"),
        label=_text_frame(tags, "TPUB"),
        subgenre=_txxx(tags, "SUBGENRE"),
        language=_text_frame(tags, "TLAN"),
        has_cover=bool(tags and tags.getall("APIC")),
    )


def _read_mp4(audio: MP4) -> Tags:
    tags = audio.tags or {}
    track = ""
    raw = tags.get("trkn")
    if raw:
        number, total = raw[0]
        track = f"{number}/{total}" if total else str(number)
    narrator = ""
    for key, value in tags.items():
        if key.startswith("----") and key.endswith("NARRATOR") and value:
            raw_value = value[0]
            narrator = raw_value.decode("utf-8", "replace") if isinstance(raw_value, bytes) else str(raw_value)
            break
    return Tags(
        title=_mp4_text(tags, "\xa9nam"),
        artist=_mp4_text(tags, "\xa9ART"),
        album=_mp4_text(tags, "\xa9alb"),
        album_artist=_mp4_text(tags, "aART"),
        year=_mp4_text(tags, "\xa9day"),
        genre=_mp4_text(tags, "\xa9gen"),
        narrator=narrator.strip(),
        track=track,
        disc=_disc_number(_mp4_disk(tags)),
        release_type=_mp4_free(tags, "RELEASETYPE"),
        label=_mp4_text(tags, "\xa9pub"),
        subgenre=_mp4_free(tags, "SUBGENRE"),
        language=_mp4_free(tags, "LANGUAGE"),
        has_cover=bool(tags.get("covr")),
    )


def _mp4_text(tags, key: str) -> str:
    value = tags.get(key)
    if not value:
        return ""
    return str(value[0]).strip()


def _vorbis_text(audio, key: str) -> str:
    value = audio.get(key)
    if not value:
        return ""
    return str(value[0]).strip()


def _read_vorbis(audio) -> Tags:
    pictures = getattr(audio, "pictures", None) or []
    return Tags(
        title=_vorbis_text(audio, "title"),
        artist=_vorbis_text(audio, "artist"),
        album=_vorbis_text(audio, "album"),
        album_artist=_vorbis_text(audio, "albumartist") or _vorbis_text(audio, "album artist"),
        year=_vorbis_text(audio, "date"),
        genre=_vorbis_text(audio, "genre"),
        narrator=_vorbis_text(audio, "narrator"),
        track=_vorbis_text(audio, "tracknumber"),
        disc=_disc_number(_vorbis_text(audio, "discnumber")),
        release_type=_vorbis_text(audio, "releasetype"),
        label=_vorbis_text(audio, "label"),
        subgenre=_vorbis_text(audio, "subgenre"),
        language=_vorbis_text(audio, "language"),
        has_cover=bool(pictures or audio.get("metadata_block_picture")),
    )


def _write_mp3(path: Path, changes: dict, cover: bytes | None) -> None:
    try:
        tags = ID3(path)
    except Exception:
        tags = ID3()
    mapping = {
        "title": ("TIT2", TIT2),
        "artist": ("TPE1", TPE1),
        "album": ("TALB", TALB),
        "album_artist": ("TPE2", TPE2),
        "genre": ("TCON", TCON),
        "track": ("TRCK", TRCK),
    }
    for field, (frame_id, frame_cls) in mapping.items():
        if field not in changes:
            continue
        tags.delall(frame_id)
        if changes[field]:
            tags.add(frame_cls(encoding=3, text=str(changes[field])))
    if "disc" in changes:
        tags.delall("TPOS")
        if changes["disc"]:
            tags.add(TPOS(encoding=3, text=str(changes["disc"])))
    if "label" in changes:
        tags.delall("TPUB")
        if changes["label"]:
            tags.add(TPUB(encoding=3, text=str(changes["label"])))
    if "language" in changes:
        tags.delall("TLAN")
        if changes["language"]:
            tags.add(TLAN(encoding=3, text=str(changes["language"])[:3]))
    if "subgenre" in changes:
        _set_txxx(tags, "SUBGENRE", str(changes["subgenre"] or ""))
    if "release_type" in changes:
        _set_txxx(tags, "RELEASETYPE", str(changes["release_type"] or ""))
        tags.delall("TCMP")
        if changes["release_type"] == "compilation":
            tags.add(TCMP(encoding=3, text="1"))
    if "year" in changes:
        tags.delall("TDRC")
        tags.delall("TYER")
        if changes["year"]:
            tags.add(TDRC(encoding=3, text=str(changes["year"])))
            tags.add(TYER(encoding=3, text=str(changes["year"])[:4]))
    if "narrator" in changes:
        kept = [comment for comment in tags.getall("COMM") if comment.desc != "vypravěč"]
        tags.delall("COMM")
        for comment in kept:
            tags.add(comment)
        if changes["narrator"]:
            tags.add(COMM(encoding=3, lang="ces", desc="vypravěč", text=str(changes["narrator"])))
    if cover is not None:
        tags.delall("APIC")
        if cover:
            tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Obal", data=cover))
    tags.save(path, v2_version=3)


def _set_mp4(tags, key: str, value: str) -> None:
    if value:
        tags[key] = [value]
    elif key in tags:
        del tags[key]


def _write_mp4(audio: MP4, changes: dict, cover: bytes | None) -> None:
    tags = audio.tags
    if tags is None:
        audio.add_tags()
        tags = audio.tags
    pairs = {
        "title": "\xa9nam",
        "artist": "\xa9ART",
        "album": "\xa9alb",
        "album_artist": "aART",
        "year": "\xa9day",
        "genre": "\xa9gen",
        "label": "\xa9pub",
    }
    for field, key in pairs.items():
        if field in changes:
            _set_mp4(tags, key, str(changes[field] or ""))
    if "track" in changes:
        raw = str(changes["track"] or "")
        if not raw:
            tags.pop("trkn", None)
        else:
            number, _, total = raw.partition("/")
            if number.isdigit():
                tags["trkn"] = [(int(number), int(total) if total.isdigit() else 0)]
    if "disc" in changes:
        raw = str(changes["disc"] or "")
        if raw.isdigit():
            tags["disk"] = [(int(raw), 0)]
        else:
            tags.pop("disk", None)
    for field, name in (("release_type", "RELEASETYPE"), ("subgenre", "SUBGENRE"), ("language", "LANGUAGE")):
        if field in changes:
            _set_mp4_free(tags, name, str(changes[field] or ""))
    if changes.get("release_type") == "compilation":
        tags["cpil"] = [True]
    elif "release_type" in changes:
        tags.pop("cpil", None)
    if "narrator" in changes:
        freeform = "----:com.apple.iTunes:NARRATOR"
        if changes["narrator"]:
            tags[freeform] = [str(changes["narrator"]).encode("utf-8")]
        elif freeform in tags:
            del tags[freeform]
    if cover is not None:
        if cover:
            tags["covr"] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
        else:
            tags.pop("covr", None)
    audio.save()


def _set_vorbis(audio, key: str, value: str) -> None:
    if value:
        audio[key] = [value]
    elif key in audio:
        del audio[key]


def _write_vorbis(audio, changes: dict, cover: bytes | None) -> None:
    pairs = {
        "title": "title",
        "artist": "artist",
        "album": "album",
        "album_artist": "albumartist",
        "year": "date",
        "genre": "genre",
        "narrator": "narrator",
        "track": "tracknumber",
        "disc": "discnumber",
        "release_type": "releasetype",
        "label": "label",
        "subgenre": "subgenre",
        "language": "language",
    }
    for field, key in pairs.items():
        if field in changes:
            value = str(changes[field] or "")
            if field == "track" and "/" in value:
                value = value.split("/", 1)[0]
            _set_vorbis(audio, key, value)
    if cover is not None:
        _replace_vorbis_cover(audio, cover)
    audio.save()


def _replace_vorbis_cover(audio, cover: bytes) -> None:
    if isinstance(audio, FLAC):
        audio.clear_pictures()
        if cover:
            picture = Picture()
            picture.type = 3
            picture.mime = "image/jpeg"
            picture.desc = "Obal"
            picture.data = cover
            audio.add_picture(picture)
        return
    audio.pop("metadata_block_picture", None)
    if not cover:
        return
    picture = Picture()
    picture.type = 3
    picture.mime = "image/jpeg"
    picture.desc = "Obal"
    picture.data = cover
    encoded = base64.b64encode(picture.write()).decode("ascii")
    audio["metadata_block_picture"] = [encoded]


def snapshot(path: Path) -> dict:
    tags = read_tags(path)
    data = asdict(tags)
    data.pop("has_cover", None)
    return {"path": str(path), "renamed_to": "", "tags": data}
