"""
Made-up products, suppliers and market figures for Phase 2.

NOTHING HERE IS REAL. No supplier was asked, no market was measured and no
product exists. The numbers are only shaped so that every outcome can be seen:
good, weak, loss-making, out of stock and missing information. Everything made
from them is marked "mock" in the database and can only be stored in mock mode.
"""

SOURCE = "simulated data (invented for testing)"

# market_price: what similar products sell for. Scores are 0-100. return_rate is
# in basis points (400 = 4%). A missing figure means "not known".
PRODUCTS = [
    {"sku": "GE-MFK-12", "category": "microfiber", "name": "Microfiber Cleaning Kit",
     "facts": {"contents": ["12 microfiber cloths", "1 mesh laundry bag"],
               "material": "80% polyester, 20% polyamide", "size": "12 x 12 in each",
               "care": "Machine wash warm without fabric softener",
               "uses": ["dusting", "glass and mirrors", "countertops"], "detail": "12 Cloths"},
     "signals": {"market_price": 2499, "demand": 74, "competition": 70,
                 "product_quality": 78, "return_rate": 400}},
    {"sku": "GE-MOP-SET", "category": "mops", "name": "Flat Mop System",
     "facts": {"contents": ["1 flat mop head", "1 adjustable handle", "3 washable pads"],
               "material": "Aluminum handle, microfiber pads", "size": "15 in wide head",
               "care": "Pads are machine washable", "uses": ["hardwood", "tile", "laminate"],
               "detail": "3 Washable Pads"},
     "signals": {"market_price": 3999, "demand": 81, "competition": 66,
                 "product_quality": 75, "return_rate": 600}},
    {"sku": "GE-PAD-4", "category": "mops", "name": "Replacement Mop Pads",
     "facts": {"contents": ["4 microfiber mop pads"], "material": "Microfiber",
               "size": "Fits 15 in flat mop heads", "care": "Machine washable",
               "uses": ["wet mopping", "dry dusting"], "detail": "4 Pack"},
     "signals": {"market_price": 1499, "demand": 69, "competition": 72,
                 "product_quality": 76, "return_rate": 300}},
    {"sku": "GE-SINK-2T", "category": "organizers", "name": "Under-Sink Organizer",
     "facts": {"contents": ["2 sliding baskets", "1 frame"], "material": "Coated steel",
               "size": "11 W x 16 D x 15 H in", "care": "Wipe clean with a damp cloth",
               "uses": ["kitchen sinks", "bathroom vanities"], "detail": "2-Tier Sliding"},
     "signals": {"market_price": 3499, "demand": 77, "competition": 58,
                 "product_quality": 72, "return_rate": 500}},
    {"sku": "GE-BRUSH-5", "category": "brushes", "name": "Dish and Cleaning Brush Set",
     "facts": {"contents": ["2 dish brushes", "1 bottle brush", "1 grout brush", "1 stand"],
               "material": "Nylon bristles, plastic handles", "size": "Handles 8 to 10 in",
               "care": "Rinse and air dry", "uses": ["dishes", "bottles", "tile grout"],
               "detail": "5 Pieces"},
     "signals": {"market_price": 1999, "demand": 63, "competition": 64,
                 "product_quality": 70, "return_rate": 300}},
    {"sku": "GE-SCRUB-E", "category": "appliances", "name": "Cordless Electric Scrubber",
     "facts": {"contents": ["1 cordless scrubber", "3 brush heads", "1 USB charging cable"],
               "material": "ABS body, nylon brush heads", "size": "11 in long",
               "care": "Wipe the body clean; rinse the brush heads",
               "uses": ["tubs", "tile", "sinks"], "detail": "3 Brush Heads"},
     "signals": {"market_price": 4999, "demand": 79, "competition": 61,
                 "product_quality": 60, "return_rate": 1100}},
    {"sku": "GE-KETTLE-S", "category": "appliances", "name": "Compact Electric Kettle",
     "facts": {"contents": ["1 kettle", "1 power base"], "material": "Stainless steel",
               "size": "0.8 L", "care": "Descale regularly", "uses": ["tea", "pour-over coffee"],
               "detail": "0.8 L"},
     "signals": {"market_price": 3499, "competition": 75, "return_rate": 800}},
]

# sku: (unit cost, shipping, delivery days, stock), money in cents
SUPPLIERS = {
    "Mock Supplier A": {"reliability": 90, "quotes": {
        "GE-MFK-12": (520, 480, 6, 340), "GE-MOP-SET": (1250, 890, 7, 120),
        "GE-PAD-4": (310, 410, 6, 500), "GE-SINK-2T": (940, 830, 7, 0),
        "GE-BRUSH-5": (360, 430, 6, 260), "GE-SCRUB-E": (1890, 760, 7, 85)}},
    "Mock Supplier B": {"reliability": 76, "quotes": {
        "GE-MFK-12": (410, 640, 12, 900), "GE-MOP-SET": (1080, 990, 12, 300),
        "GE-SINK-2T": (980, 850, 12, 150), "GE-BRUSH-5": (300, 450, 13, 700),
        "GE-SCRUB-E": (1720, 880, 13, 210), "GE-KETTLE-S": (1190, None, 12, 60)}},
    # Cheapest, but slow and unreliable: price alone would choose it.
    "Mock Supplier C": {"reliability": 52, "quotes": {
        "GE-MFK-12": (330, 390, 21, 5000), "GE-MOP-SET": (890, 860, 24, 2000),
        "GE-PAD-4": (190, 350, 21, None), "GE-SINK-2T": (760, 790, 24, 800),
        "GE-BRUSH-5": (240, 330, 21, 4000), "GE-SCRUB-E": (1390, 700, 24, 900)}},
}
