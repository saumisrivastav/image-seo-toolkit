import csv
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from imgseo import alt, background, cli, providers, seo  # noqa: E402
from imgseo.resize import SIZES, fit  # noqa: E402
from imgseo.shopify_csv import Export  # noqa: E402

CSV = ROOT / "examples/products.csv"


def studio(back=(222, 178, 134), gradient=0):
    """A dark shirt shape with a button in the backdrop colour."""
    x = np.linspace(0, gradient, 600)[None, :, None]
    im = Image.fromarray((np.full((800, 600, 3), back, float) + x).clip(0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    d.rectangle((150, 200, 450, 799), fill=(36, 49, 79))
    d.ellipse((290, 400, 310, 420), fill=back)
    return im


@pytest.mark.parametrize("gradient", [0, 22])
def test_cutout_keeps_subject_and_inner_details(gradient):
    a = np.asarray(background.cut_out(studio(gradient=gradient), "flat"))[..., 3]
    assert a[50, 50] == 0 and a[700, 560] == 0
    assert a[500, 300] == 255
    assert a[410, 300] == 255              # button matches the backdrop but is inside the shirt


def test_cutout_leaves_no_halo():
    out = np.asarray(background.compose(background.cut_out(studio((250, 250, 250)), "flat"), "#000000"), int)
    assert out[500, 140:160].max() < 110   # a white rim would be far brighter


def test_busy_background_is_not_guessed():
    noise = Image.fromarray(np.random.default_rng(0).integers(0, 255, (300, 300, 3), dtype=np.uint8))
    with pytest.raises(background.NotFlat):
        background.cut_out(noise, "flat")


def test_garment_close_to_backdrop_is_refused():
    # A white shirt on a pale wall, shaded so that part of it matches the wall.
    im = np.full((800, 600, 3), 236, np.float32)
    im[200:800, 150:450] = np.linspace(255, 226, 300)[None, :, None]
    im[60:200, 250:350] = (120, 80, 60)
    with pytest.raises(background.NotFlat, match="too close"):
        background.cut_out(Image.fromarray(im.astype(np.uint8)), "flat")


def test_square_with_margin():
    out = background.compose(background.cut_out(studio(), "flat"), "#ffffff", square=True, margin=.1)
    assert out.width == out.height
    ys, _ = np.nonzero(np.asarray(out.convert("L")) < 200)
    assert ys.min() / out.height == pytest.approx(.1, abs=.01)


@pytest.mark.parametrize("mode", ["blur", "pad", "crop"])
def test_resize_gives_exact_sizes(mode):
    for size in SIZES.values():
        assert fit(studio(), size, mode).size == size


def test_crop_follows_focus():
    im = Image.new("RGB", (2000, 1000))
    im.paste((255, 0, 0), (0, 0, 500, 1000))
    assert np.asarray(fit(im, (500, 1000), "crop", (0, .5)))[..., 0].min() == 255
    assert np.asarray(fit(im, (500, 1000), "crop", (1, .5)))[..., 0].max() == 0


GOOD = {"seo_title": "Cable Knit Sweater in Stone | Northloom",
        "seo_description": "A stone crew neck sweater with three rope cables down the front. 100% cotton, regular fit, in sizes M to XXL.",
        "description": "A crew neck sweater in stone with three rope cables down the front and plain sleeves. " * 3}


def product():
    e = Export(CSV)
    return seo.facts(e, e.products()[0])


def test_good_copy_passes():
    assert seo.problems(GOOD, product(), {"avoid": ["best"]}) == []


@pytest.mark.parametrize("change,word", [
    ({"seo_title": "x" * 61}, "limit is 60"), ({"seo_description": "Short."}, "should be 70"),
    ({"description": GOOD["description"] + " It weighs 380 GSM."}, "380"),
    ({"description": GOOD["description"] + " The best one."}, "best"),
    ({"description": GOOD["description"] + "<b>x</b>"}, "HTML")])
def test_bad_copy_is_caught(change, word):
    assert any(word in p for p in seo.problems({**GOOD, **change}, product(), {"avoid": ["best"]}))


def test_seo_corrects_once_then_accepts():
    asked = []

    def model(system, ask):
        asked.append(ask)
        return GOOD if len(asked) == 2 else {**GOOD, "seo_title": "x" * 80}
    answer, left = seo.write(product(), {}, model=model)
    assert left == [] and answer["seo_title"] == GOOD["seo_title"]
    assert "80 characters" in asked[1]


def test_seo_command_leaves_failed_rows_alone(tmp_path, monkeypatch):
    # The same answer is right for the sweater and wrong for the polo (100 is not in its data).
    monkeypatch.setattr(seo, "write", lambda data, *a, **k: (GOOD, seo.problems(GOOD, data, {})))
    out = tmp_path / "out.csv"
    assert cli.main(["seo", str(CSV), "-o", str(out), "--descriptions"]) == 1
    rows = list(csv.DictReader(open(out, encoding="utf-8")))
    assert rows[0]["SEO Title"] == GOOD["seo_title"] and rows[0]["Body (HTML)"].startswith("<p>")
    assert rows[2]["SEO Title"] == "" and "white collar" in rows[2]["Body (HTML)"]
    assert len(rows) == 3


def test_alt_fills_only_empty_cells(tmp_path, monkeypatch):
    monkeypatch.setattr(alt, "fetch", lambda url: b"x")
    monkeypatch.setattr(alt, "describe", lambda data, title="": f"Front view of {title}")
    out = tmp_path / "out.csv"
    assert cli.main(["alt", str(CSV), "-o", str(out)]) == 0
    rows = list(csv.DictReader(open(out, encoding="utf-8")))
    assert rows[1]["Image Alt Text"] == "Front view of Cable Knit Sweater - Stone"
    assert rows[2]["Image Alt Text"] == "Blush full sleeve polo with a white collar"


def test_new_shopify_column_names(tmp_path):
    p = tmp_path / "new.csv"
    p.write_text("Title,URL handle,Description\nTee,tee,<p>Hi &amp; bye</p>\n")
    e = Export(p)
    assert seo.facts(e, e.products()[0])["description"] == "Hi & bye"
    e.set(e.rows[0], "seo_title", "Tee")
    assert "SEO title" in e.fields


def test_alt_text_is_cleaned_and_limited():
    im = Path(__file__).parent / "x.png"
    Image.new("RGBA", (40, 40), (255, 0, 0, 128)).save(im)
    data = im.read_bytes()
    im.unlink()
    assert alt.describe(data, model=lambda *a: '"Image of a red square"') == "A red square"
    with pytest.raises(ValueError):
        alt.describe(data, model=lambda *a: "x" * 200)


def test_only_https_pictures_are_fetched():
    with pytest.raises(ValueError):
        alt.fetch("http://169.254.169.254/latest")


# --- model client, against canned answers ---

class Reply:
    def __init__(self, body, status=200):
        self.body, self.status_code, self.ok, self.headers, self.text = body, status, status < 400, {}, ""

    def json(self):
        return self.body


SHAPES = {
    "gemini": {"candidates": [{"content": {"parts": [{"text": "hm", "thought": True}, {"text": '{"a": 1}'}]}}]},
    "openai": {"output": [{"type": "reasoning"}, {"type": "message", "content": [{"type": "output_text", "text": '{"a": 1}'}]}]},
    "anthropic": {"content": [{"type": "text", "text": '```json\n{"a": 1}\n```'}]},
}


@pytest.mark.parametrize("name", list(SHAPES))
def test_each_provider_is_parsed(name, monkeypatch):
    seen = {}
    monkeypatch.setenv("MODEL_PROVIDER", name)
    monkeypatch.setenv(providers.KEYS[name], "test-key")
    monkeypatch.delenv("TEXT_MODEL", raising=False)

    def post(url, headers, timeout, json):
        seen.update(url=url, headers=headers, body=json)
        return Reply(SHAPES[name])
    monkeypatch.setattr(providers.requests, "post", post)
    assert providers.complete_json("s", "u") == {"a": 1}
    assert "test-key" in " ".join(seen["headers"].values()) and "test-key" not in seen["url"]


def test_errors_never_show_the_key(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(providers.requests, "post", lambda *a, **k: Reply({"error": {"message": "bad model"}}, 404))
    with pytest.raises(providers.ProviderError, match="HTTP 404: bad model"):
        providers.complete("s", "u")


def test_missing_key_is_explained(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(providers.ProviderError, match="ANTHROPIC_API_KEY is not set"):
        providers.complete("s", "u")


def test_image_provider_falls_back_when_text_provider_cannot_draw(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "anthropic")
    monkeypatch.delenv("IMAGE_PROVIDER", raising=False)
    assert providers._pick("image")[0] == "gemini"
