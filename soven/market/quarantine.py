"""Evidence withdrawn from active use. Nothing is deleted: products,
observations, scores and reports stay on disk as the audit record.

<folder>/quarantine.json:
    {"entries": [{"reason": ..., "date": ..., "pages": [url], "products": {key: name}}]}
"""

import json
from pathlib import Path


def load(folder) -> tuple:
    """(page urls, product keys) that active calculations must ignore."""

    path = Path(folder) / "quarantine.json"
    if not path.exists():
        return set(), set()
    # an unreadable file raises: silently using quarantined data is worse
    entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
    return ({u for e in entries for u in e.get("pages", [])},
            {k for e in entries for k in e.get("products", {})})
