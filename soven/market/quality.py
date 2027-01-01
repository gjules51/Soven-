"""What is fit to shortlist. Rules only: no model calls, and stored records
are never changed. Anything rejected comes with the reason.
"""

import re
from urllib.parse import urlsplit

from soven.market.identity import normalize_name

# ---------- sources ----------

RETAILERS = {"target.com", "bestbuy.com", "homedepot.com", "lowes.com", "ulta.com",
             "sephora.com", "autozone.com", "advanceautoparts.com", "michaels.com",
             "costco.com", "kohls.com", "rei.com",
             "dermstore.com", "credobeauty.com", "bluemercury.com"}
MARKETPLACE_DATA = {"asinsight.com"}          # names taken from marketplace listings
CONSUMER = {"beautymatter.com", "beingbeautifulandpretty.com", "yahoo.com", "aol.com",
            "substack.com", "savzen.com", "dealz.plus", "abc17news.com", "wsoctv.com",
            "theautowire.com", "nytimes.com", "cnet.com", "goodhousekeeping.com",
            "caranddriver.com", "thespruce.com", "allure.com", "tomsguide.com",
            "popularmechanics.com", "rtings.com", "whowhatwear.com", "nbcnews.com"}
SELLER_MARKETING = {"printify.com", "hostinger.com", "cartcoders.com", "sellthetrend.com",
                    "hopatoo.com", "netpeak.us", "insightagent.app", "productlair.com",
                    "selfnamed.com", "businessnes.com", "channelengine.com", "eufymake.com",
                    "dscpsmartfulfillment.com", "accio.com", "risingtrends.co", "shopify.com",
                    "petra.com"}
ENCYCLOPEDIA = {"wikipedia.org", "britannica.com", "fandom.com", "wikihow.com"}
SELLER_PATH = re.compile(r"to-sell|dropship|winning-products|business-ideas|print-on-demand", re.I)
NOT_EVIDENCE = ("seller_marketing", "encyclopedia", "excluded")
SAME_OWNER = {"aol.com": "yahoo.com", "wsoctv.com": "stacker", "abc17news.com": "stacker"}
# marketplace domains that are never read, so pages from them are not evidence
EXCLUDED = {"amzn.com", "amzn.to", "amazon.com"}
# same URL and title template on unrelated-looking domains: counted as one owner
TEMPLATE_PATH = "/vetted/"
SOURCE_ORDER = ("retailer", "marketplace", "consumer", "other", "seller_marketing")


def site(url: str) -> str:
    parts = (urlsplit(url).hostname or "").lower().split(".")
    keep = 3 if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in ("co", "com") else 2
    return ".".join(parts[-keep:])


def source_class(url: str) -> str:
    name = site(url)
    if name in EXCLUDED:
        return "excluded"
    if name in ENCYCLOPEDIA:
        return "encyclopedia"
    if name in SELLER_MARKETING or SELLER_PATH.search(urlsplit(url).path):
        return "seller_marketing"
    if name in RETAILERS:
        return "retailer"
    if name in MARKETPLACE_DATA:
        return "marketplace"
    return "consumer" if name in CONSUMER else "other"


def independent_publishers(urls, names_by_url=None) -> set:
    """Publications that can count as separate mentions. Seller marketing and
    encyclopedias count for nothing; one owner, or two pages listing mostly
    the same names, count once."""

    names_by_url = names_by_url or {}
    kept = {}
    for url in sorted(urls):
        if not url.startswith("http") or source_class(url) in NOT_EVIDENCE:
            continue
        owner = ("affiliate template network" if TEMPLATE_PATH in urlsplit(url).path
                 else SAME_OWNER.get(site(url), site(url)))
        mine = names_by_url.get(url, set())
        copied = len(mine) >= 5 and any(
            len(mine & names_by_url.get(other, set())) / len(mine) >= 0.6
            for other in kept.values())
        if not copied:
            kept.setdefault(owner, url)
    return set(kept)


# ---------- names ----------

# Words that describe a thing without identifying whose or which it is.
DESCRIPTIVE = set("""
a all and the of for with in on to other premium new best top smart wireless bluetooth usb led oled
qled 4k 8k hd uhd portable mini electric digital natural organic vegan korean japanese
personalized custom engraved woven resin jelly acrylic silicone stainless steel bamboo
wooden wood glass ceramic leather cotton plastic metal car auto home kids women men baby
pet dog cat outdoor indoor kit set pack piece pc pcs count bundle oz fl ml g inch cm mm
foldable flippable wearable retractable cooling heating anti aging hydrating hair face
body skin eye lip scalp hand foot yoga gaming action degree vitamin collagen retinol
serum cream gel spray oil mask black white red blue green pink gold silver champagne
light dark flameless christmas holiday year large small double single advanced
tvs thickened automotive rock painting glow makeup organizer compartments clear azelaic acid
shimmer ceramide peptide peptides keratin exosome niacinamide caffeine microbiome prebiotics
facial night day moisturising balm matte radiant
power bank banks portable station carplay seat gap filler vitamin serum trunk sunshade windshield
ultra soft dry touch waterproof rechargeable magnetic universal front rear interior exterior
""".split())
PRODUCT_WORDS = set("""
tv television laptop smartphone phone headphone earbud speaker camera projector charger
cable adapter console computer monitor watch necklace blanket candle bed mat band shoe
footwear slide clog supplement creatine moisturizer sunscreen blush mascara eyeshadow
cleanser toner lipstick shampoo cleaner brake light switch card calendar purifier
notebook desktop suv sedan truck vehicle book toy game
""".split())
WHOLE_VEHICLE = re.compile(
    r"\b20[12]\d\s+(kia|chevrolet|chevy|honda|toyota|ford|hyundai|nissan|mazda|subaru|jeep|"
    r"tesla|bmw|mercedes(-benz)?|audi|volkswagen|ram|gmc|lexus)\b|\b(suv|sedan|pickup)s?$",
    re.I)
NOT_RETAIL_GOODS = re.compile(
    r"supplement|creatine|gumm|probiotic|melatonin|medication|drug|necklace|bracelet|"
    r"earring|jewel|\bshoes?\b|footwear|clogs?\b|sneaker|apparel|t-?shirt|hoodie", re.I)


def words(name: str) -> list:
    return re.findall(r"[^\W_][\w'’&.+-]*", name)


def distinctive(name: str, product_type: str = "") -> list:
    """Words that look like a brand, line or model."""

    skip = DESCRIPTIVE | PRODUCT_WORDS | set(normalize_name(product_type).split())
    tokens = words(name)
    capitals = [i for i, w in enumerate(tokens) if w[:1].isupper()]
    sentence_case = capitals == [0] and len(tokens) > 1 and not tokens[0].isupper()
    found = []
    for i, word in enumerate(tokens):
        plain = normalize_name(word)
        if len(plain) < 2 or plain in skip or word.lower() in skip:
            continue
        model = bool(re.search(r"[A-Za-z]-?\d|\d[A-Za-z]{2,}", word)) \
            and not re.fullmatch(r"\d+[\d.]*(k|t|ml|oz|g|w|v|a|pcs?|mm|cm|in|x)", word, re.I)
        proper = word[0].isalpha() and any(c.isupper() for c in word) \
            and not (sentence_case and i == 0)
        if model or proper:
            found.append(plain)
    return found


def name_problem(name: str, product_type: str = "", brand: str = "") -> str:
    """Why a name does not identify one product, or ""."""

    tokens = words(name)
    if len(tokens) < 2:
        return "generic term"
    if re.search(r"\b(releases|launches|announces|unveils)\b", name, re.I):
        return "article headline, not a product name"
    if re.match(r"\d+\s*(pcs|pieces|pack)", name, re.I):
        return "unbranded listing title"
    if brand and normalize_name(brand) in normalize_name(name) \
            and normalize_name(brand) != normalize_name(name):
        return ""
    if not distinctive(name, product_type):
        return "no brand or model"
    return ""


# ---------- categories ----------

CATEGORY_TERMS = {
    "home": r"kitchen|cook|pan\b|pot\b|air fryer|coffee|blender|vacuum|mop|storage|organi[sz]|"
            r"bedding|pillow|blanket|towel|lamp|furniture|clean|laundry|bath|shower|"
            r"purifier|humidifier|candle|decor|garden|cookware|knife|container|bottle|tumbler|"
            r"skillet|dutch oven|toaster|mixer|grill|dishwasher|washer|dryer|refrigerator|"
            r"freezer|microwave|\boven|kettle|espresso|cooker|mattress|steamer|dehumidifier|"
            r"\bfan\b|heater|faucet|shelf|shelving|rug\b",
    "electronics": r"tv\b|television|laptop|notebook|smartphone|phone|headphone|earbud|speaker|"
                   r"camera|projector|monitor|console|tablet|router|smartwatch|watch|charger|"
                   r"power bank|keyboard|mouse|computer|drone|soundbar|e-?reader|streaming",
    "beauty": r"serum|moisturi|cream|sunscreen|blush|mascara|eyeshadow|lip|cleanser|toner|"
              r"mask|shampoo|conditioner|makeup|foundation|concealer|skin|hair|gel|lotion|"
              r"niacinamide|acid|retinol|balm|primer|powder|perfume|fragrance|dryer|brush|"
              r"fac(e|ial)|spf|epilator|gua sha",
    "automotive": r"\bcar\b|auto|vehicle|brake|wiper|tire|tyre|motor oil|dash ?cam|carplay|"
                  r"floor mat|seat cover|detail|wax|jump starter|inflator|obd|headlight|"
                  r"switch|spark plug|battery|for (toyota|honda|ford|mercedes|bmw|jeep)|"
                  r"interior cleaner|exterior|trim|windshield|steering|trunk",
    "hobbies": r"craft|diy|puzzle|lego|brick|model kit|card|paint|sew|knit|crochet|fishing|"
               r"camping|hiking|bike|bicycle|board game|toy|rhinestone|bedazzl|drawing|yarn|"
               r"guitar|instrument|collectible|figure|garden",
}
# words in the name itself that settle it, whatever the type sounds like
NAMED_FOR = {"automotive": r"\bcar\b|windshield|bumper|snow brush|ice scraper|motor oil"}
OWN_ALIASES = {"home": "home", "electronics": "electronics", "beauty": "beauty",
               "automotive": "automotive", "hobbies": "hobbies"}


def category_problem(name: str, product_type: str, category: str, own_category: str = "") -> str:
    """The assigned category comes from the search that found the item, so it
    is checked against the item itself (and the model's own reading, if any)."""

    text = f"{name} {product_type}".lower()
    if WHOLE_VEHICLE.search(name) or WHOLE_VEHICLE.search(product_type or ""):
        return "whole vehicle, not a product or accessory"
    if NOT_RETAIL_GOODS.search(text):
        return "jewelry, apparel, footwear or ingestible: outside these categories"
    terms = CATEGORY_TERMS.get(category.lower())
    if not terms:
        return ""                           # no rule for other categories
    if own_category and OWN_ALIASES.get(own_category.lower()) != category.lower():
        return f"reads as {own_category.lower()}, not {category}"
    # the type decides; the name only when the type says nothing either way
    if category.lower() in NAMED_FOR and re.search(NAMED_FOR[category.lower()], name.lower()):
        return ""
    kind = (product_type or "").lower()
    if kind and re.search(terms, kind):
        return ""
    others = [c for c, t in CATEGORY_TERMS.items() if c != category.lower()
              and kind and re.search(t, kind)]
    if others:
        return f"type belongs to {others[0]}, not {category}"
    return "" if re.search(terms, name.lower()) else f"nothing shows it is a {category} product"


# ---------- duplicates ----------

def core_tokens(name: str) -> set:
    plain = normalize_name(re.split(r"[,|(]| - ", name)[0])
    return {w for w in plain.split()
            if not re.fullmatch(r"\d+[a-z]{0,3}", w) and w not in {"pack", "set", "pc", "pcs",
                                                                   "count", "oz", "fl", "ml"}}


def same_product(a: str, b: str, type_a: str = "", type_b: str = "") -> bool:
    """Same item, or a variant too close to list twice."""

    x, y = core_tokens(a), core_tokens(b)
    if not x or not y:
        return normalize_name(a) == normalize_name(b)
    if x <= y or y <= x or len(x & y) / len(x | y) >= 0.6:
        return True
    brand_a, brand_b = distinctive(a, type_a)[:1], distinctive(b, type_b)[:1]
    return bool(brand_a) and brand_a == brand_b \
        and normalize_name(type_a) == normalize_name(type_b) != ""
