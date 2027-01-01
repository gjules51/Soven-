"""Product identity: one product, one opportunity.

Merges on a shared identifier (GTIN/UPC/EAN, ASIN, eBay ePID), or on the
same normalized name in the same category when no identifiers disagree.
Near matches are only reported, never merged, so two different products are
not silently combined.
"""

import hashlib
import re

from soven.market.models import Product

FILLER = {"the", "a", "an", "new", "official", "genuine", "for", "with", "and", "of"}


def normalize_name(name: str) -> str:
    words = re.findall(r"[a-z0-9]+", str(name or "").lower())
    kept = [w for w in words if w not in FILLER] or words
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
                    for w in kept)


def valid_gtin(code: str) -> str:
    """The 14-digit form of a UPC/EAN/GTIN with a correct check digit, else ''."""

    digits = re.sub(r"[\s-]", "", str(code or ""))
    if not digits.isdigit() or len(digits) not in (8, 12, 13, 14):
        return ""
    body, check = digits[:-1], int(digits[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return digits.zfill(14) if (10 - total % 10) % 10 == check else ""


def clean_identifiers(identifiers: dict | None) -> dict:
    out = {}
    for kind, value in (identifiers or {}).items():
        value = str(value or "").strip()
        if kind in ("gtin", "upc", "ean"):
            if valid_gtin(value):
                out["gtin"] = valid_gtin(value)
        elif kind == "asin" and re.fullmatch(r"[A-Za-z0-9]{10}", value):
            out["asin"] = value.upper()
        elif kind == "ebay_epid" and value.isdigit():
            out["ebay_epid"] = value
    return out


def _conflict(a: dict, b: dict) -> bool:
    return any(a[k] != b[k] for k in a.keys() & b.keys())


class Catalog:

    def __init__(self, products: list | None = None):
        self.products = {p.key: p for p in products or []}

    def resolve(self, name: str, category: str = "", identifiers: dict | None = None) -> Product:
        normal = normalize_name(name)
        if not normal:
            raise ValueError("product name is required")
        ids = clean_identifiers(identifiers)
        category = " ".join(str(category or "").lower().split())

        found = next((p for p in self.products.values()
                      if any(p.identifiers.get(k) == v for k, v in ids.items())
                      and not _conflict(p.identifiers, ids)), None)
        if found is None:
            found = next((p for p in self.products.values()
                          if normal in [normalize_name(n) for n in [p.name, *p.aliases]]
                          and not _conflict(p.identifiers, ids)
                          and (not category or not p.category or p.category == category)), None)
        if found is None:
            seed = f"{normal}|{category}|{sorted(ids.items())}"
            key = "p-" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:12]
            found = self.products[key] = Product(key, " ".join(str(name).split()),
                                                 category, [], ids)
            return found

        found.identifiers.update(ids)
        found.category = found.category or category
        shown = " ".join(str(name).split())
        if shown.lower() != found.name.lower() and shown not in found.aliases:
            found.aliases.append(shown)
        return found

    def possible_duplicates(self, threshold: float = 0.7) -> list:
        items = list(self.products.values())
        pairs = []
        for i, a in enumerate(items):
            for b in items[i + 1:]:
                wa, wb = set(normalize_name(a.name).split()), set(normalize_name(b.name).split())
                if wa and wb and len(wa & wb) / len(wa | wb) >= threshold:
                    pairs.append((a.key, b.key))
        return pairs
