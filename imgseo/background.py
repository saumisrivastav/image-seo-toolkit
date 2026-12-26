"""Background removal that runs on this machine.

flat   for studio shots on a plain backdrop: follows the backdrop colour in from the edges.
       Fast, and needs no model.
model  for busy backgrounds: rembg (pip install rembg onnxruntime). The first run
       downloads a model of about 170 MB. The model is named here on purpose: rembg's own
       default is about 1 GB, and its licence has to be checked before commercial use.
"""
from __future__ import annotations

import os

import cv2
import numpy as np
from PIL import Image, ImageColor

_session = None


class NotFlat(ValueError):
    pass


def _lab(rgb):
    return cv2.cvtColor(rgb.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)


def _subject(dist, tolerance):
    near = (dist < tolerance).astype(np.uint8)
    # Only backdrop that connects to the picture's edge goes, so white buttons on a
    # white backdrop stay.
    _, labels = cv2.connectedComponents(near, connectivity=4)
    touching = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    keep = (~np.isin(labels, touching[touching > 0])).astype(np.uint8)
    keep = cv2.morphologyEx(keep, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(keep)
    if n < 2:
        return np.zeros(dist.shape, np.float32)
    floor = stats[1:, cv2.CC_STAT_AREA].max() * .002
    return np.isin(labels, [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= floor]).astype(np.float32)


def flat_alpha(rgb, tolerance=9.0):
    h, w = rgb.shape[:2]
    lab = cv2.GaussianBlur(_lab(rgb), (0, 0), 1)
    b = max(2, round(min(h, w) * .01))
    # The bottom edge is left out: the subject often runs off it.
    edge = np.concatenate([lab[:b].reshape(-1, 3), lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
    back = np.median(edge, 0)
    share = (np.linalg.norm(edge - back, axis=1) < tolerance * 2).mean()
    if share < .8:
        raise NotFlat(f"only {share:.0%} of the border is one colour, so this is not a plain backdrop. Try --engine model")
    # A slow gradient in the backdrop is allowed for by fitting a plane to the border colour.
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    grid = np.stack([np.ones_like(xx), xx / w, yy / h], -1)
    border = np.zeros((h, w), bool)
    border[:b] = border[:, :b] = border[:, -b:] = True
    ok = border & (np.linalg.norm(lab - back, axis=2) < tolerance * 2)
    coef, *_ = np.linalg.lstsq(grid[ok], lab[ok], rcond=None)
    dist = np.linalg.norm(lab - grid @ coef, axis=2)
    keep = _subject(dist, tolerance)
    # When the garment is close to the backdrop colour, the fill leaks into it and the
    # result swings with the tolerance. A clear subject hardly changes.
    areas = [_subject(dist, tolerance * k).sum() for k in (.5, 1.5)] + [keep.sum()]
    if max(areas) == 0:
        raise NotFlat("nothing stands out from the backdrop. Try --engine model")
    swing = 1 - min(areas) / max(areas)
    if swing > .06:
        raise NotFlat(f"the subject is too close to the backdrop colour to separate safely ({swing:.0%} of it is in doubt). Try --engine model")
    return np.clip((cv2.GaussianBlur(keep, (0, 0), 1.0) - .4) / .55, 0, 1)


def clean_edge(rgb, alpha, width=3):
    """Edge pixels carry some backdrop, which shows as a rim on a new colour.
    They take the colour of the nearest pixel well inside the subject."""
    inside = cv2.erode((alpha > .98).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=width - 1)
    if not inside.any():
        return rgb
    dist, label = cv2.distanceTransformWithLabels(1 - inside, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    colour = np.zeros((label.max() + 1, 3), np.uint8)
    colour[label[inside > 0]] = rgb[inside > 0]
    # Straps and strands thinner than the rim have no inside, so they keep their own colour.
    return np.where(((dist > 0) & (dist <= width * 2.5))[..., None], colour[label], rgb)


def cut_out(im: Image.Image, engine="auto", tolerance=9.0) -> Image.Image:
    """RGBA copy with the background gone."""
    im = im.convert("RGB")
    rgb = np.asarray(im)
    why = "it was asked for"
    if engine in ("auto", "flat"):
        try:
            alpha = flat_alpha(rgb, tolerance)
            return Image.fromarray(np.dstack([clean_edge(rgb, alpha), (alpha * 255).round().astype(np.uint8)]), "RGBA")
        except NotFlat as err:
            if engine == "flat":
                raise
            why = str(err).split(". Try")[0]
    try:
        from rembg import new_session, remove
    except ImportError:
        raise ValueError(f"This picture needs the model engine (pip install rembg onnxruntime): {why}") from None
    global _session
    if _session is None:
        _session = new_session(os.environ.get("CUTOUT_MODEL", "isnet-general-use"))
    return remove(im, session=_session).convert("RGBA")


def compose(cut: Image.Image, background="transparent", square=False, margin=0.0) -> Image.Image:
    """Trim to the subject, add margin, and lay it on a colour if asked."""
    if square or margin:
        box = cut.getchannel("A").point(lambda v: 255 if v > 12 else 0).getbbox()
        if not box:
            raise ValueError("nothing left after removing the background")
        cut = cut.crop(box)
        side = round(max(cut.size) / (1 - 2 * margin))
        size = (side, side) if square else (cut.width + side - max(cut.size), cut.height + side - max(cut.size))
        canvas = Image.new("RGBA", size, (0, 0, 0, 0))
        canvas.paste(cut, ((size[0] - cut.width) // 2, (size[1] - cut.height) // 2))
        cut = canvas
    if background == "transparent":
        return cut
    base = Image.new("RGBA", cut.size, ImageColor.getrgb(background) + (255,))
    return Image.alpha_composite(base, cut).convert("RGB")
