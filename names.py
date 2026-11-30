import re
from pathlib import Path

INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
SPACES = re.compile(r"\s{2,}")
TRAILING = re.compile(r"[. ]+$")
JUNK = re.compile(
    r"\s*[\[(]"
    r"(official(\s+music)?\s+(video|audio)|lyric\s*video|lyrics|audio|visualizer|"
    r"hd|hq|4k(\s+video)?|video)"
    r"[\])]",
    re.IGNORECASE,
)


DISC_IN_TITLE = re.compile(r"\b(?:cd|disc|disk)\s*0*(\d{1,2})\b", re.IGNORECASE)


def detect_disc(title: str) -> str:
    match = DISC_IN_TITLE.search(title or "")
    if not match:
        return ""
    number = int(match.group(1))
    if number < 1 or number > 20:
        return ""
    return str(number)


def clean_title(title: str) -> str:
    text = JUNK.sub("", title or "")
    text = SPACES.sub(" ", text).strip(" -")
    return text or (title or "").strip() or "bez názvu"


def split_artist(title: str) -> tuple[str, str] | None:
    parts = re.split(r"\s[-–—]\s", title, maxsplit=1)
    if len(parts) != 2:
        return None
    artist, song = parts[0].strip(), parts[1].strip()
    if not artist or not song or len(artist) > 80:
        return None
    return artist, song


def sanitize(name: str, limit: int = 80) -> str:
    text = INVALID.sub(" ", name or "")
    text = SPACES.sub(" ", text).strip()
    text = TRAILING.sub("", text)
    text = text[:limit].strip()
    text = TRAILING.sub("", text)
    return text or "bez názvu"


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    number = 2
    while True:
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
        if not candidate.exists():
            return candidate
        number += 1


def format_duration(seconds) -> str:
    if not seconds:
        return "—"
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_size(num) -> str:
    if num is None:
        return "—"
    size = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(size)} {unit}"
            text = f"{size:.1f}".replace(".", ",")
            if text.endswith(",0"):
                text = text[:-2]
            return f"{text} {unit}"
        size /= 1024
    return "—"


def format_eta(seconds) -> str:
    if seconds is None:
        return ""
    total = max(0, int(seconds))
    minutes, secs = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"zbývá {hours}:{minutes:02d}:{secs:02d}"
    return f"zbývá {minutes}:{secs:02d}"
