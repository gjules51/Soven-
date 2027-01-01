"""Shortlist rules. No network, no model calls."""

import pytest

from soven.market import quality, shortlist
from soven.market.identity import Catalog
from soven.market.sources.base import Query
from soven.market.sources.web_pages import WebPagesAdapter, read_page

PAGE = "https://www.target.com/p/best"


@pytest.mark.parametrize("name", [
    "footwear", "smartphones", "Smart TVs", "air purifiers", "Portable Power Banks",
    "Wireless CarPlay adapter", "Car Seat Gap Filler Set", "Vitamin C Serum",
    "300T Thickened Automotive Glass Sunshade", "40000 Pcs Resin Jelly Rhinestones Kit",
    "Topps Releases NFL Pro Bowl Themed Pack",
])
def test_generic_and_vague_names_are_rejected(name):
    assert quality.name_problem(name)


@pytest.mark.parametrize("name", [
    "Valvoline Advanced Full Synthetic SAE 0W-20 Motor Oil 5 QT",
    "MOTOPOWER MP69033 Car OBD2 Scanner", "Dyson V12 Detect Slim cordless vacuum",
    "medicube PDRN Collagen Gua Sha Neck Cream",
])
def test_identifiable_names_pass(name):
    assert not quality.name_problem(name)


@pytest.mark.parametrize("name,kind,category,ok", [
    ("RainX Windshield Repair Kit", "windshield repair kit", "automotive", True),
    ("2027 Kia Telluride", "suv", "automotive", False),
    ("Dyson V12 Detect Slim cordless vacuum", "cordless vacuum", "electronics", False),
    ("Acme 65W USB-C Car Charger", "car charger", "automotive", True),
    ("Acme Heart Necklace", "necklace", "home", False),
    ("Acme Creatine Gummies", "supplement", "home", False),
    ("Acme ZX9 Noise-Canceling Headphones", "headphones", "home", False),
])
def test_category_is_checked_per_product(name, kind, category, ok):
    assert (quality.category_problem(name, kind, category) == "") is ok


def test_model_reading_of_the_category_can_veto():
    assert quality.category_problem("Acme X1 Lamp", "lamp", "home", own_category="electronics")


def test_near_duplicates_are_detected():
    assert quality.same_product("Acme Glow Serum 30ml", "Acme Glow Serum, 50 ml")
    assert quality.same_product("Acme X200 Jump Starter 2000A", "Acme X200 Jump Starter")
    assert not quality.same_product("Acme X200 Jump Starter", "Bolt OBD2 Scanner")


def test_seller_blogs_encyclopedias_and_reposts_are_not_independent_evidence():
    shared = {"a", "b", "c", "d", "e"}
    urls = ["https://printify.com/blog/best", "https://en.wikipedia.org/wiki/Thing",
            "https://shop.example.com/products-to-sell-online",
            "https://news.yahoo.com/x", "https://www.aol.com/x",
            "https://one.example.org/a", "https://two.example.net/b"]
    names = {"https://one.example.org/a": shared, "https://two.example.net/b": shared}
    assert len(quality.independent_publishers(urls, names)) == 2   # yahoo/aol and one copy


def test_shortlist_filters_dedupes_and_leaves_records_alone():
    catalog = Catalog()
    for name, kind, url in [
            ("Acme X200 Jump Starter", "jump starter", PAGE),
            ("Acme X200 Jump Starter 2000A", "jump starter", PAGE),
            ("smartphones", "smartphone", PAGE),
            ("Bolt B9 OBD2 Scanner", "obd2 scanner", "https://printify.com/blog")]:
        product = catalog.resolve(name, "automotive")
        product.product_type = kind
        product.mentions.append(url)
    before = {k: p.name for k, p in catalog.products.items()}
    data = shortlist.build(catalog, [])
    assert [e["name"] for e in data["entries"]] == ["Acme X200 Jump Starter"]
    entry = data["entries"][0]
    assert entry["sales_data"] == "none" and entry["missing"]
    assert entry["sources"] == [{"url": PAGE, "class": "retailer"}]
    assert {k: p.name for k, p in catalog.products.items()} == before


def test_hand_review_can_add_a_checked_brand_or_remove_an_entry():
    catalog = Catalog()
    for name in ("Tubing Mascara", "Caviar on Ice Eyeshadow"):
        catalog.resolve(name, "beauty").mentions.append(PAGE)
    data = shortlist.build(catalog, [], brands={"Tubing Mascara": "Acme"},
                           exclude={"Caviar on Ice Eyeshadow": "reviewed out"})
    assert [(e["name"], e["brand"]) for e in data["entries"]] == [("Tubing Mascara", "Acme")]


def test_affiliate_roundups_are_capped_for_beauty():
    class Search:
        def search(self, question):
            return [(f"https://site{i}.com/review", "t") for i in range(5)]

    adapter = WebPagesAdapter(Search(), reader=lambda url: ("We may earn a commission. x", ""))
    result = adapter.collect(Query("q", categories=("beauty",)))
    assert len(result.documents) == 2
    assert sum(c["affiliate"] for c in result.consulted) == 5


@pytest.mark.parametrize("kind", ["toaster oven", "dutch oven", "dishwasher", "skillet"])
def test_common_home_goods_pass_the_home_check(kind):
    assert quality.category_problem("Acme Z4", kind, "home") == ""


def test_amazon_short_domain_is_neither_read_nor_counted():
    url = "https://www.amzn.com/Best-Sellers/zgbs"
    assert read_page(url, open_url=lambda u: pytest.fail("fetched"))[1]
    assert quality.independent_publishers([url]) == set()


def test_template_sites_count_as_one_publisher():
    urls = ["https://one.com/vetted/15-best-a/", "https://two.com/vetted/15-best-b/"]
    assert len(quality.independent_publishers(urls)) == 1
