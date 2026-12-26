"""Reads and writes Shopify product exports without touching other columns."""
from __future__ import annotations

import csv
import html
import re

# Shopify renamed the columns of its product CSV, and both versions are around.
NAMES = {
    "handle": ("Handle", "URL handle"),
    "title": ("Title",),
    "body": ("Body (HTML)", "Description"),
    "type": ("Type",),
    "tags": ("Tags",),
    "vendor": ("Vendor",),
    "image": ("Image Src", "Product image URL"),
    "position": ("Image Position", "Image position"),
    "alt": ("Image Alt Text", "Image alt text"),
    "seo_title": ("SEO Title", "SEO title"),
    "seo_description": ("SEO Description", "SEO description"),
}


class Export:
    def __init__(self, path):
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            self.rows = list(reader)
            self.fields = list(reader.fieldnames or [])
        self.col = {k: next((n for n in names if n in self.fields), None) for k, names in NAMES.items()}
        if not self.col["handle"] or not self.col["title"]:
            raise ValueError("This does not look like a Shopify product export: no Handle or Title column")

    def get(self, row, key):
        name = self.col[key]
        return (row.get(name) or "").strip() if name else ""

    def set(self, row, key, value):
        if not self.col[key]:
            new = NAMES[key][1] if self.col["handle"] == "URL handle" and len(NAMES[key]) > 1 else NAMES[key][0]
            self.fields.append(new)
            self.col[key] = new
            for r in self.rows:
                r.setdefault(new, "")
        row[self.col[key]] = value

    def products(self):
        """The row that carries each product's title. Its other rows are variants and images."""
        return [r for r in self.rows if self.get(r, "title")]

    def titles(self):
        return {self.get(r, "handle"): self.get(r, "title") for r in self.products()}

    def save(self, path):
        with open(path, "w", encoding="utf-8", newline="") as f:
            out = csv.DictWriter(f, self.fields, extrasaction="ignore")
            out.writeheader()
            out.writerows(self.rows)


def plain(text):
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()
