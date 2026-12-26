# image-seo-toolkit

Small tools for the picture and product-copy jobs an online store repeats every week. Each one is a single command. Nothing here publishes anything. You get files back, look at them, then upload or import them yourself.

| Command | What it does | Needs a key |
|---|---|---|
| `cutout` | Removes the background, with an optional colour, square crop and margin | No |
| `resize` | One picture to Instagram, Story, LinkedIn, X, Pinterest, YouTube and WhatsApp sizes | No |
| `edit` | Changes a picture from a written instruction | Yes |
| `alt` | Alt text for a Shopify export or a folder of pictures | Yes |
| `seo` | Search title, meta description and product description | Yes |

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env          # pick a provider, add its key
set -a; . ./.env; set +a
```

`MODEL_PROVIDER` is `gemini`, `openai` or `anthropic`. Pictures come from Gemini or OpenAI only, so `edit` uses Gemini when the provider is `anthropic`.

## Use

```bash
# white square product shots with 8% margin
python3 -m imgseo cutout photos/ -o out --background "#ffffff" --square --margin 0.08

# social sizes. --fit crop fills the frame, --focus is the point to keep
python3 -m imgseo resize hero.jpg -o out --for instagram-feed,story,linkedin
python3 -m imgseo resize hero.jpg -o out --for story --fit crop --focus 0.7,0.4

python3 -m imgseo edit hero.jpg -o out -p "replace the backdrop with warm grey paper"

# Shopify: Products > Export, then import the result
python3 -m imgseo alt products_export.csv -o with-alt.csv --limit 5
python3 -m imgseo seo products_export.csv -o with-seo.csv --brand examples/brand.yml --limit 5
```

Start with `--limit 5` and read the result before doing the whole catalogue.

`alt` and `seo` fill empty cells only. Add `--overwrite` to replace what is there. `seo` leaves your product descriptions alone unless you add `--descriptions`. `--keywords words.csv` (columns `handle,keyword`) sets a search phrase per product.

The same two jobs run from the Actions tab under **Store copy**, with keys saved as repository secrets.

## What gets checked

- Search title up to 60 characters, meta description 70 to 155.
- Any number that is not in the product data is refused. That is how invented GSM figures and discounts show up.
- Words on the `avoid` list in `brand.yml`.

Copy that fails gets one correction. If it still fails, the row stays as it was and is listed at the end. The checks do not catch every wrong claim, so read the copy.

## Good to know

- `cutout` first tries to follow a plain backdrop in from the edges, which is quick and keeps details like a white button on a white wall. When that is not safe it switches to `rembg`, which has to be installed separately (`pip install rembg onnxruntime`).
- White clothes on a pale wall cannot be separated by colour. `cutout` detects that and uses `rembg`, or stops if it is not installed.
- `rembg` runs with the `isnet-general-use` model. Set `CUTOUT_MODEL` to try another, and check that model's licence first.
- `edit` redraws the whole picture, product included. Compare it with the original before using it for a listing.
- Import the CSV into a duplicate or test product first. Shopify overwrites what is there.
