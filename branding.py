"""Shared Pirate Paradise branding — skull icon for window + taskbar."""
from __future__ import annotations

from pathlib import Path


def draw_skull(size: int):
    """Detailed skull that stays readable at 16px (taskbar) and rich at 256px."""
    from PIL import Image, ImageDraw, ImageFilter

    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    # Padding so Windows taskbar does not crop the silhouette
    pad = max(2, size // 10)
    bg = (22, 24, 28, 255)
    bone = (232, 226, 214, 255)
    bone_dim = (190, 184, 172, 255)
    ink = (18, 20, 22, 255)
    socket = (12, 13, 15, 255)

    radius = max(3, size // 5)
    draw.rounded_rectangle((pad, pad, size - pad - 1, size - pad - 1), radius=radius, fill=bg)

    # Cranium
    cx, cy = size // 2, int(size * 0.42)
    rx, ry = int(size * 0.32), int(size * 0.30)
    bbox = (cx - rx, cy - ry, cx + rx, cy + ry)
    draw.ellipse(bbox, fill=bone)
    # subtle top highlight (large sizes)
    if size >= 48:
        hi = (cx - int(rx * 0.55), cy - int(ry * 0.85), cx + int(rx * 0.15), cy - int(ry * 0.15))
        draw.ellipse(hi, fill=(245, 240, 230, 180))

    # Eye sockets
    eye_y = int(size * 0.38)
    eye_r = max(2, int(size * 0.09))
    gap = int(size * 0.11)
    for sign in (-1, 1):
        ex = cx + sign * gap
        draw.ellipse((ex - eye_r, eye_y - eye_r, ex + eye_r, eye_y + eye_r), fill=socket)
        if size >= 32:
            # inner depth ring
            ir = max(1, eye_r - max(1, size // 32))
            draw.ellipse((ex - ir, eye_y - ir + 1, ex + ir, eye_y + ir + 1), fill=ink)

    # Nasal cavity
    nw = max(2, int(size * 0.07))
    nh = max(3, int(size * 0.10))
    nt = int(size * 0.48)
    draw.polygon(
        [(cx, nt), (cx - nw, nt + nh), (cx + nw, nt + nh)],
        fill=socket,
    )

    # Jaw / cheek
    jaw_top = int(size * 0.58)
    jaw_bot = int(size * 0.78)
    jaw_w = int(size * 0.26)
    draw.rounded_rectangle(
        (cx - jaw_w, jaw_top, cx + jaw_w, jaw_bot),
        radius=max(1, size // 20),
        fill=bone_dim if size >= 32 else bone,
    )
    # merge jaw into cranium
    draw.rectangle((cx - jaw_w + 2, jaw_top - max(1, size // 30), cx + jaw_w - 2, jaw_top + 2), fill=bone)

    # Teeth
    teeth = 5 if size >= 32 else 4
    tooth_w = max(1, int(size * 0.045))
    tooth_h = max(2, int(size * 0.08))
    gap_t = max(1, int(size * 0.02))
    total = teeth * tooth_w + (teeth - 1) * gap_t
    start = cx - total // 2
    tooth_top = jaw_top + max(1, size // 28)
    for i in range(teeth):
        x = start + i * (tooth_w + gap_t)
        draw.rectangle((x, tooth_top, x + tooth_w, tooth_top + tooth_h), fill=bone)

    # Tiny crossbones hint on large icons
    if size >= 64:
        y = int(size * 0.86)
        w = int(size * 0.18)
        t = max(2, size // 40)
        draw.line((cx - w, y - t, cx + w, y + t), fill=bone_dim, width=t)
        draw.line((cx - w, y + t, cx + w, y - t), fill=bone_dim, width=t)

    # Slight sharpen for small sizes readability
    if size <= 32:
        image = image.filter(ImageFilter.SHARPEN)
    return image


def write_icon(path: Path, png: Path | None = None) -> None:
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    images = [draw_skull(s) for s in sizes]
    if png is not None:
        images[-1].save(png, "PNG")
    # ICO: include multiple sizes so taskbar picks a sharp one
    images[-1].save(
        path,
        format="ICO",
        sizes=[(s, s) for s in sizes],
        append_images=images[:-1],
    )
