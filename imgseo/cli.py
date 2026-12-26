"""Picture and SEO tools for a store.

  python3 -m imgseo cutout  photo.jpg -o out --background "#ffffff" --square
  python3 -m imgseo resize  photo.jpg -o out --for instagram-feed,story
  python3 -m imgseo edit    photo.jpg -o out -p "replace the backdrop with warm grey paper"
  python3 -m imgseo alt     products_export.csv -o with-alt.csv
  python3 -m imgseo alt     photos/ -o alt.csv
  python3 -m imgseo seo     products_export.csv -o with-seo.csv --brand examples/brand.yml

cutout and resize run on this machine and need no key.
"""
from __future__ import annotations

import argparse
import csv
import html
import sys
from pathlib import Path

import yaml
from PIL import Image, ImageOps

from . import alt as alt_mod
from . import background, seo
from .providers import ProviderError, edit_image
from .resize import SIZES, fit, shortfall
from .shopify_csv import Export

PICTURES = {".jpg", ".jpeg", ".png", ".webp"}


def pictures(paths):
    out = []
    for p in map(Path, paths):
        if p.is_dir():
            out += sorted(x for x in p.iterdir() if x.suffix.lower() in PICTURES)
        elif p.is_file():
            out.append(p)
        else:
            raise SystemExit(f"{p} does not exist")
    if not out:
        raise SystemExit("No pictures found")
    return out


def load(path):
    return ImageOps.exif_transpose(Image.open(path))


def each(paths, work):
    """Runs work(path) on every picture and carries on when one fails."""
    failed = 0
    for p in pictures(paths):
        try:
            work(p)
        except (ValueError, OSError, ProviderError) as err:
            failed += 1
            print(f"{p.name}: {err}", file=sys.stderr)
    return 1 if failed else 0


def cmd_cutout(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    def work(p):
        done = background.compose(background.cut_out(load(p), a.engine, a.tolerance), a.background, a.square, a.margin)
        target = out / f"{p.stem}.{'png' if done.mode == 'RGBA' else 'jpg'}"
        done.save(target, **({} if done.mode == "RGBA" else {"quality": 93}))
        print(target)
    return each(a.pictures, work)


def cmd_resize(a):
    names = list(SIZES) if a.sizes == "all" else [x.strip() for x in a.sizes.split(",") if x.strip()]
    if set(names) - set(SIZES):
        raise SystemExit(f"Unknown size: {', '.join(set(names) - set(SIZES))}. Known: {', '.join(SIZES)}")
    try:
        focus = tuple(float(v) for v in a.focus.split(","))
        assert len(focus) == 2
    except (ValueError, AssertionError):
        raise SystemExit("--focus needs two numbers, for example 0.5,0.3")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    def work(p):
        im = load(p)
        for n in names:
            target = out / f"{p.stem}-{n}.jpg"
            fit(im, SIZES[n], a.fit, focus).save(target, quality=92)
            blown = shortfall(im, SIZES[n], a.fit)
            print(target, f"(enlarged {blown:.1f}x, will look soft)" if blown > 1.2 else "")
    return each(a.pictures, work)


def cmd_edit(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    extra = " Image 1 is the picture to edit. The others are references." if a.ref else ""

    def work(p):
        prompt = (f"Edit image 1: {a.prompt}. Change nothing else. Keep the product exactly as it is: "
                  f"shape, colour, pattern, text and logos.{extra}")
        data = edit_image(prompt, [p, *a.ref], a.aspect)
        target = out / f"{p.stem}-edit.png"
        import io
        Image.open(io.BytesIO(data)).save(target)
        print(target)
    return each(a.pictures, work)


def cmd_alt(a):
    src = Path(a.source)
    if src.is_dir():
        rows, failed = [], 0
        for p in pictures([src]):
            try:
                rows.append({"file": p.name, "alt": alt_mod.describe(p.read_bytes())})
                print(f"{p.name}: {rows[-1]['alt']}")
            except (ValueError, OSError, ProviderError) as err:
                failed += 1
                print(f"{p.name}: {err}", file=sys.stderr)
        with open(a.out, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, ["file", "alt"])
            w.writeheader()
            w.writerows(rows)
        return 1 if failed else 0

    export = Export(src)
    titles, failed, done = export.titles(), 0, 0
    for row in export.rows:
        url = export.get(row, "image")
        if not url or (export.get(row, "alt") and not a.overwrite):
            continue
        if a.limit and done + failed >= a.limit:
            break
        handle = export.get(row, "handle")
        try:
            text = alt_mod.describe(alt_mod.fetch(url), titles.get(handle, ""))
            export.set(row, "alt", text)
            done += 1
            print(f"{handle}: {text}")
        except Exception as err:                     # one dead link should not lose the rest
            failed += 1
            print(f"{handle}: {err}", file=sys.stderr)
    export.save(a.out)
    print(f"{done} written, {failed} failed -> {a.out}")
    return 1 if failed else 0


def cmd_seo(a):
    brand = yaml.safe_load(Path(a.brand).read_text(encoding="utf-8")) if a.brand else {}
    keywords = {}
    if a.keywords:
        with open(a.keywords, encoding="utf-8-sig", newline="") as f:
            keywords = {r["handle"].strip(): r["keyword"].strip() for r in csv.DictReader(f)}
    export = Export(a.source)
    want = {x.strip() for x in a.handle.split(",") if x.strip()}
    report, done = [], 0
    for row in export.products():
        handle = export.get(row, "handle")
        if want and handle not in want:
            continue
        if not want and not a.overwrite and export.get(row, "seo_title") and export.get(row, "seo_description"):
            continue
        if a.limit and done >= a.limit:
            break
        done += 1
        try:
            answer, left = seo.write(seo.facts(export, row), brand, keywords.get(handle, ""))
        except ProviderError as err:
            report.append((handle, [str(err)]))
            continue
        if left:                                     # never import copy that failed its checks
            report.append((handle, left))
            continue
        export.set(row, "seo_title", answer["seo_title"])
        export.set(row, "seo_description", answer["seo_description"])
        if a.descriptions:
            paras = [p.strip() for p in answer["description"].split("\n\n") if p.strip()]
            export.set(row, "body", "".join(f"<p>{html.escape(p, quote=False)}</p>" for p in paras))
        print(f"{handle}: {answer['seo_title']}")
    export.save(a.out)
    for handle, why in report:
        print(f"{handle}: left as it was - {'; '.join(why)}", file=sys.stderr)
    print(f"{done - len(report)} written, {len(report)} left alone -> {a.out}")
    return 1 if report else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="imgseo", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("cutout", help="remove the background")
    p.add_argument("pictures", nargs="+"); p.add_argument("-o", "--out", required=True)
    p.add_argument("--engine", choices=["auto", "flat", "model"], default="auto")
    p.add_argument("--tolerance", type=float, default=9.0, help="flat engine: higher removes more")
    p.add_argument("--background", default="transparent", help="transparent, or a colour like #f4f1ec")
    p.add_argument("--square", action="store_true"); p.add_argument("--margin", type=float, default=0.0, help="0.08 is 8%% on each side")
    p.set_defaults(run=cmd_cutout)
    p = sub.add_parser("resize", help="social media sizes")
    p.add_argument("pictures", nargs="+"); p.add_argument("-o", "--out", required=True)
    p.add_argument("--for", dest="sizes", default="instagram-feed,instagram-square,story", help="all, or a list: " + ", ".join(SIZES))
    p.add_argument("--fit", choices=["blur", "pad", "crop"], default="blur")
    p.add_argument("--focus", default="0.5,0.5", help="crop: the point to keep, x,y from 0 to 1")
    p.set_defaults(run=cmd_resize)
    p = sub.add_parser("edit", help="change a picture from a written instruction")
    p.add_argument("pictures", nargs="+"); p.add_argument("-o", "--out", required=True); p.add_argument("-p", "--prompt", required=True)
    p.add_argument("--ref", action="append", default=[], help="extra reference picture, may be repeated"); p.add_argument("--aspect", default="4:5")
    p.set_defaults(run=cmd_edit)
    p = sub.add_parser("alt", help="write alt text")
    p.add_argument("source", help="a Shopify product export or a folder of pictures"); p.add_argument("-o", "--out", required=True)
    p.add_argument("--overwrite", action="store_true"); p.add_argument("--limit", type=int, default=0); p.set_defaults(run=cmd_alt)
    p = sub.add_parser("seo", help="write search titles, meta descriptions and product copy")
    p.add_argument("source"); p.add_argument("-o", "--out", required=True); p.add_argument("--brand"); p.add_argument("--keywords", help="CSV with handle,keyword")
    p.add_argument("--handle", default="", help="only these products"); p.add_argument("--descriptions", action="store_true", help="also replace the product description")
    p.add_argument("--overwrite", action="store_true"); p.add_argument("--limit", type=int, default=0); p.set_defaults(run=cmd_seo)
    a = ap.parse_args(argv)
    if a.cmd == "cutout" and not 0 <= a.margin < .45:
        ap.error("--margin must be between 0 and 0.45")
    try:
        return a.run(a)
    except (ValueError, ProviderError) as err:
        print(err, file=sys.stderr)
        return 1
