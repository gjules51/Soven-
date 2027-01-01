"""Free import of your own exports for selected products: no model calls, no
network. Figures attach only to products already in the catalogue, so an
import never writes licensed data or new names into the shared results.
"""

from soven.market import quarantine
from soven.market.identity import clean_identifiers, normalize_name
from soven.market.models import Observation
from soven.market.sources.base import Query
from soven.market.sources.exports import SOURCES, ExportAdapter


def find(catalog, name: str, identifiers=None):
    """The one catalogued product with this identifier or exact name, else None."""

    ids = clean_identifiers(identifiers)
    normal = normalize_name(name)
    hits = [p for p in catalog.products.values()
            if any(p.identifiers.get(k) == v for k, v in ids.items())]
    hits = hits or [p for p in catalog.products.values()
                    if normal in [normalize_name(n) for n in [p.name, *p.aliases]]]
    return hits[0] if len(hits) == 1 else None


def run(store, folder=None, market: str = "US") -> dict:
    catalog = store.load_catalog()
    _, withheld = quarantine.load(store.folder)
    observations, errors, files = [], [], {}
    for source in SOURCES:
        adapter = ExportAdapter(source, folder)
        if not adapter.files():
            continue
        result = adapter.collect(Query("import", market=market))
        errors += result.errors
        files[source] = len(result.records)
        for record in result.records:
            product = find(catalog, record.name, record.identifiers)
            if product is None:
                errors.append(f"{source}: '{record.name}' does not match one catalogued product")
            elif product.key in withheld:
                errors.append(f"{source}: '{record.name}' is quarantined")
            else:
                observations.append(Observation(product_key=product.key, **record.fields))
    return {"rows": files, "saved": store.add_observations(observations), "errors": errors}
