"""ffmpeg helpers: convert, mux video+audio, concat, overlay."""
from __future__ import annotations

import subprocess
from pathlib import Path

import engine


def _ffmpeg() -> str:
    path = engine.find_ffmpeg()
    if not path:
        raise RuntimeError("Chybí ffmpeg")
    return path


def run(cmd: list[str]) -> None:
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(engine, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-800:] or proc.stdout[-800:] or "ffmpeg failed")


def normalize_loudness(src: Path, dest: Path, delete_original: bool = False) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    ff = _ffmpeg()
    # Two-pass-ish single filter; good enough for batch local files
    run(
        [
            ff, "-y",
            "-i", str(src),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            str(dest),
        ]
    )
    if delete_original and src.exists() and src.resolve() != dest.resolve():
        src.unlink(missing_ok=True)
        dest.replace(src)
        return src
    return dest


def extract_audio(src: Path, dest: Path, delete_original: bool = False) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    run([_ffmpeg(), "-y", "-i", str(src), "-vn", "-acodec", "libmp3lame", "-q:a", "2", str(dest)])
    if delete_original and src.exists() and src.resolve() != dest.resolve():
        src.unlink(missing_ok=True)
    return dest


def audio_to_video(
    audio: Path,
    dest: Path,
    image: Path | None = None,
    delete_original: bool = False,
) -> Path:
    """Still image (or black) + audio → mp4."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    ff = _ffmpeg()
    if image and image.exists():
        run(
            [
                ff, "-y",
                "-loop", "1", "-i", str(image),
                "-i", str(audio),
                "-c:v", "libx264", "-tune", "stillimage",
                "-c:a", "aac", "-b:a", "192k",
                "-pix_fmt", "yuv420p", "-shortest",
                str(dest),
            ]
        )
    else:
        run(
            [
                ff, "-y",
                "-f", "lavfi", "-i", "color=c=black:s=1280x720:r=30",
                "-i", str(audio),
                "-c:v", "libx264", "-c:a", "aac", "-b:a", "192k",
                "-pix_fmt", "yuv420p", "-shortest",
                str(dest),
            ]
        )
    if delete_original and audio.exists() and audio.resolve() != dest.resolve():
        audio.unlink(missing_ok=True)
    return dest


def mux_simple(video: Path, audio: Path, dest: Path, trim_to: str = "shortest") -> Path:
    """Replace audio on video. shortest = cut to shorter stream; otherwise keep video length (pad audio)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    ff = _ffmpeg()
    if trim_to == "shortest":
        run(
            [
                ff, "-y",
                "-i", str(video),
                "-i", str(audio),
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac",
                "-shortest",
                str(dest),
            ]
        )
    else:
        run(
            [
                ff, "-y",
                "-i", str(video),
                "-i", str(audio),
                "-filter_complex", "[1:a]apad[a]",
                "-map", "0:v:0", "-map", "[a]",
                "-c:v", "copy", "-c:a", "aac",
                "-shortest",
                str(dest),
            ]
        )
    return dest


def concat_files(paths: list[Path], dest: Path, media: str = "audio") -> Path:
    """Join files end-to-end via concat demuxer."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    lst = dest.with_suffix(".txt")
    lines = []
    for p in paths:
        esc = str(p).replace("'", r"'\''")
        lines.append(f"file '{esc}'")
    lst.write_text("\n".join(lines), encoding="utf-8")
    ff = _ffmpeg()
    if media == "audio":
        run([ff, "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(dest)])
    else:
        run([ff, "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(dest)])
    lst.unlink(missing_ok=True)
    return dest


def overlay_audio(base_audio: Path, overlay: Path, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    ff = _ffmpeg()
    run(
        [
            ff, "-y",
            "-i", str(base_audio),
            "-i", str(overlay),
            "-filter_complex", "amix=inputs=2:duration=longest:dropout_transition=2",
            str(dest),
        ]
    )
    return dest
