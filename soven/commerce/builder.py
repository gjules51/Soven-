"""
The store builder: writes GREY EVERSTEAD's product listings, collections,
homepage and launch copy as drafts. It publishes nothing.

    - listings use only the product's recorded facts; nothing is embellished
    - every draft is checked against the brand's rules and refused if it breaks
      one, including when the wording came from a supplier
    - each draft lists what a person must still do before it could go live
    - a change is saved as a new version; earlier ones are kept
"""

import html
import json
import re

from soven.commerce.clock import stamp, utc_now
from soven.commerce.errors import CommerceError, NotFound
from soven.commerce.research import BORDERLINE, CATEGORIES, ELECTRICAL, PROMISING, weakest

SEO_TITLE_MAX, SEO_TEXT_MAX, TITLE_MAX = 60, 155, 80
DECIDE = re.compile(r"\[DECIDE: ([^\]]+)\]")     # something only the owner can settle

# Claims we can't back up, or that need evidence or registration to make.
_RULES = [(re.compile(pattern, re.IGNORECASE), why) for pattern, why in [
    (r"\b(best|#1|number one|unbeatable|world[- ]class|revolutionary|miracle|perfect)\b|#1",
     "hype"),
    (r"\bguarantee[ds]?\b|\blifetime\b|\bwarranty\b", "a promise the owner hasn't made"),
    (r"\bkills?\b|\bgerms?\b|bacteria|microbial|\bvirus|sanitiz|disinfect|\bmold\b",
     "a germ-killing claim, which needs evidence and may need EPA registration"),
    (r"non[- ]?toxic|eco[- ]?friendly|sustainable|chemical[- ]free|\bsafe for\b|biodegradable",
     "a safety or environmental claim, which needs evidence"),
    (r"\b(UL|ETL|FDA)\b|certified|\bapproved\b|made in\b", "a certification or origin claim"),
    (r"free shipping|in stock|ships today|fast shipping|next[- ]day", "a delivery promise"),
    (r"on sale|% off|limited[- ]time|hurry|while supplies last|\bdiscount", "sales pressure"),
    (r"reviews?\b|\brated\b|customers love|bestsell|trusted by|as seen", "made-up social proof"),
    (r"!", "an exclamation mark (the brand is calm)"),
]]

_OPENINGS = {
    "microfiber": "Everyday cloths for everyday cleaning.",
    "mops": "Straightforward floor care for the rooms you use most.",
    "organizers": "A tidy place for the things under your sink.",
    "brushes": "The right brush for the job, kept together.",
    "appliances": "A compact helper for daily household jobs.",
}
_COLLECTIONS = {
    "microfiber": "Cloths and kits for dusting, glass and countertops.",
    "mops": "Flat mops and replacement pads for hard floors.",
    "organizers": "Simple storage for the space under your sink.",
    "brushes": "Brushes for dishes, bottles and grout.",
    "appliances": "Small powered helpers for the home.",
}


class CopyRefused(CommerceError):
    """The wording breaks a brand rule."""


def check_copy(value) -> None:
    """Raise CopyRefused if any text inside value breaks a brand rule."""

    if isinstance(value, dict):
        for item in value.values():
            check_copy(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            check_copy(item)
    elif isinstance(value, str):
        words = html.unescape(re.sub(r"<[^>]*>", " ", value))     # <ul> is not "UL"
        for pattern, why in _RULES:
            found = pattern.search(words)
            if found:
                raise CopyRefused(f'"{found.group(0)}" is {why}.')


def handle(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def fit(text: str, limit: int) -> str:
    """Cut at a word, never in the middle of one."""

    if len(text) <= limit:
        return text
    return text[:limit + 1].rsplit(" ", 1)[0].rstrip(" ,.;:|")


def spoken(items) -> str:
    items = list(items)
    if len(items) < 3:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


class StoreBuilder:

    def __init__(self, db, audit, store, research, config, clock=utc_now):
        self.db, self.audit, self.store, self.research = db, audit, store, research
        self.brand, self.clock = config.brand, clock

    # ---------- product listings ----------

    def draft_listing(self, product_id: int, actor: str) -> tuple[dict, bool]:
        """(draft, True), or (the latest one, False) if nothing changed."""

        product = self.store.product(product_id)
        facts = json.loads(product["facts"])
        absent = [f for f in ("contents", "material", "size", "care", "uses") if not facts.get(f)]
        if absent:
            raise CommerceError(f"{product['sku']} can't be listed yet; facts missing: "
                                f"{', '.join(absent)}.")
        category = product["category"]
        if category not in CATEGORIES:
            raise CommerceError(f"{product['sku']} has no known category.")

        name = product["title"]
        title = f"{name}, {facts['detail']}" if facts.get("detail") else name
        if len(title) > TITLE_MAX:
            title = name
        use = f"Use it for {spoken(facts['uses'])}."
        bullets = [f"Includes {spoken(facts['contents'])}", f"Material: {facts['material']}",
                   f"Size: {facts['size']}", f"Care: {facts['care']}"]
        # Supplier text ends up in a web page, so it is escaped.
        page = (f"<p>{html.escape(_OPENINGS[category])} {html.escape(use)}</p>\n<ul>\n"
                + "\n".join(f"<li>{html.escape(b)}</li>" for b in bullets) + "\n</ul>")
        body = {
            "title": title, "handle": handle(name), "vendor": self.brand,
            "description_html": page, "bullets": bullets,
            "seo_title": fit(f"{name} | {self.brand.title()}", SEO_TITLE_MAX),
            "seo_description": fit(f"{_OPENINGS[category]} {use} {bullets[0]}.", SEO_TEXT_MAX),
            "tags": sorted({category, *facts["uses"]}),
            "collection": handle(CATEGORIES[category]),
            "photos_needed": ["the product on a plain light background",
                              "everything in the box", "in use at home", "size shown to scale"],
        }
        to_do = ["Add real photos.", "Confirm the price."]
        basis = product["facts_quality"]
        if basis != "verified":
            to_do.insert(0, "Replace the simulated details with the supplier's real ones."
                         if basis == "mock" else "Confirm the product details with the supplier.")
        if category in ELECTRICAL:
            to_do.append("Get proof of UL or ETL safety listing.")
        try:
            result = self.research.latest(product_id)
        except NotFound:
            result = None
        if result and result["profit"]:
            body["suggested_price_cents"] = result["profit"]["price_cents"]
            basis = weakest([basis, result["basis"]])
        return self._save("listing", product["sku"], body, to_do, basis, actor, product_id)

    # ---------- the storefront ----------

    def draft_storefront(self, actor: str) -> list[dict]:
        """Collections, homepage, questions and launch copy, built around the
        products that have listings."""

        listings = [d for d in self.drafts("listing") if self._worth_showing(d["product_id"])]
        if not listings:
            raise CommerceError("There is no listing for a product worth selling yet.")
        basis = weakest(d["basis"] for d in listings)
        used = {}
        for draft in listings:
            category = self.store.product(draft["product_id"])["category"]
            used.setdefault(category, []).append(draft["body"]["handle"])

        brand, made = self.brand, []
        for category in (c for c in CATEGORIES if c in used):
            title, text = CATEGORIES[category], _COLLECTIONS[category]
            made.append(self._save("collection", handle(title), {
                "title": title, "handle": handle(title), "description": text,
                "seo_title": fit(f"{title} | {brand.title()}", SEO_TITLE_MAX),
                "seo_description": fit(f"{text} Household essentials from {brand.title()}.",
                                       SEO_TEXT_MAX),
                "products": used[category]}, ["Add a collection image."], basis, actor)[0])

        made.append(self._save("homepage", "homepage", {
            "hero": {"heading": "Household essentials, done simply.",
                     "text": "Practical tools for cleaning and organizing your home.",
                     "button": "Shop essentials"},
            "values": [
                {"heading": "Useful first", "text": "Every product has a clear job around the house."},
                {"heading": "Plain details", "text": "Materials, sizes and contents are listed on "
                                                     "every page."},
                {"heading": "Everyday value", "text": "Sensible products at fair prices."}],
            "featured": [h for c in CATEGORIES for h in used.get(c, [])][:4],
            "collections": [handle(CATEGORIES[c]) for c in CATEGORIES if c in used],
            "about": {"heading": f"About {brand}",
                      "text": f"{brand} is a household essentials brand by SOVEN LLC. We keep the "
                              "range small and the information clear, so choosing is easy."},
        }, ["Add a hero image."], basis, actor)[0])

        made.append(self._save("faq", "faq", {"questions": [
            {"q": "How long does delivery take?",
             "a": "[DECIDE: delivery time, from the real supplier]"},
            {"q": "Can I return something?", "a": "[DECIDE: return window and who pays postage]"},
            {"q": "How do I get help?", "a": "[DECIDE: support email and reply time]"},
        ]}, [], basis, actor)[0])

        names = spoken(CATEGORIES[c].lower() for c in CATEGORIES if c in used)
        made.append(self._save("promotion", "launch", {
            "announcement_bar": f"Welcome to {brand}. Household essentials, done simply.",
            "email": {"subject": f"{brand} is open",
                      "preview": "Practical tools for a tidy home.",
                      "text": f"Hello,\n\n{brand} is now open. We're starting with {names}.\n\n"
                              "Each page lists what's in the box, what it's made of and how to care "
                              f"for it.\n\nHave a look when you're ready.\n\n{brand}"},
            "social_post": f"{brand} is open. Practical household essentials, with clear details on "
                           "every page.",
        }, ["Send only to people who agreed to receive email."], basis, actor)[0])
        return made

    def _worth_showing(self, product_id) -> bool:
        """False once research has turned against a product."""

        try:
            return self.research.latest(product_id)["verdict"] in (PROMISING, BORDERLINE)
        except NotFound:
            return True

    # ---------- drafts ----------

    def drafts(self, kind: str | None = None) -> list[dict]:
        """The latest version of each draft."""

        rows = self.db.query(
            "SELECT * FROM content_drafts d WHERE version = (SELECT MAX(version) FROM "
            "content_drafts WHERE kind = d.kind AND name = d.name) AND (? IS NULL OR kind = ?) "
            "ORDER BY id", (kind, kind))
        return [self._load(row) for row in rows]

    def draft(self, draft_id: int) -> dict:
        row = self.db.one("SELECT * FROM content_drafts WHERE id = ?", (draft_id,))
        if row is None:
            raise NotFound(f"No draft {draft_id}.")
        return self._load(row)

    @staticmethod
    def _load(row) -> dict:
        row["body"], row["to_do"] = json.loads(row["body"]), json.loads(row["to_do"])
        return row

    def _save(self, kind, name, body, to_do, basis, actor, product_id=None) -> tuple[dict, bool]:
        check_copy(body)
        text = json.dumps(body, sort_keys=True)
        to_do = to_do + [f"Decide: {what}." for what in DECIDE.findall(text)]
        with self.db.transaction() as c:
            last = c.execute("SELECT * FROM content_drafts WHERE kind = ? AND name = ? "
                             "ORDER BY version DESC LIMIT 1", (kind, name)).fetchone()
            if last and (last["body"], json.loads(last["to_do"]), last["basis"]) == (text, to_do, basis):
                return self._load(dict(last)), False
            version = last["version"] + 1 if last else 1
            new = c.execute("INSERT INTO content_drafts (kind, name, version, product_id, body, "
                            "to_do, basis, created_at) VALUES (?,?,?,?,?,?,?,?)",
                            (kind, name, version, product_id, text, json.dumps(to_do), basis,
                             stamp(self.clock()))).lastrowid
            self.audit.record(actor, "draft.save", kind, name, version=version, basis=basis)
            return self.draft(new), True
