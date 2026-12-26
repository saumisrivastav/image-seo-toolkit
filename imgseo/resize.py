"""One picture in, every social size out."""
from __future__ import annotations

from PIL import Image, ImageFilter

SIZES = {
    "instagram-feed": (1080, 1350),
    "instagram-square": (1080, 1080),
    "story": (1080, 1920),
    "reel-cover": (1080, 1920),
    "facebook-link": (1200, 630),
    "linkedin": (1200, 627),
    "x": (1600, 900),
    "pinterest": (1000, 1500),
    "youtube-thumbnail": (1280, 720),
    "whatsapp-status": (1080, 1920),
}


def _edge_colour(im):
    small = im.resize((32, 32), Image.BOX)
    px = [small.getpixel((x, y)) for x in range(32) for y in (0, 31)] + [small.getpixel((x, y)) for y in range(32) for x in (0, 31)]
    return tuple(sorted(c[i] for c in px)[len(px) // 2] for i in range(3))


def fit(im, size, mode="blur", focus=(0.5, 0.5)):
    """crop fills the frame and cuts the rest. blur and pad keep the whole picture."""
    im = im.convert("RGB")
    w, h = size
    fx, fy = focus
    if not (0 <= fx <= 1 and 0 <= fy <= 1):
        raise ValueError("focus must be two numbers between 0 and 1")

    def cover():
        k = max(w / im.width, h / im.height)
        big = im.resize((max(w, round(im.width * k)), max(h, round(im.height * k))), Image.LANCZOS)
        x = min(max(round(big.width * fx - w / 2), 0), big.width - w)
        y = min(max(round(big.height * fy - h / 2), 0), big.height - h)
        return big.crop((x, y, x + w, y + h))

    if mode == "crop":
        return cover()
    if mode not in ("blur", "pad"):
        raise ValueError(f"unknown fit {mode!r}: use crop, blur or pad")
    k = min(w / im.width, h / im.height)
    small = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    base = cover().filter(ImageFilter.GaussianBlur(w / 28)) if mode == "blur" else Image.new("RGB", size, _edge_colour(im))
    base.paste(small, ((w - small.width) // 2, (h - small.height) // 2))
    return base


def shortfall(im, size, mode):
    """How much the picture is blown up, 1.0 or less when it is large enough."""
    pick = max if mode == "crop" else min
    return pick(size[0] / im.width, size[1] / im.height)
