"""The common interface every source adapter follows.

An adapter returns records (measurements with provenance) and documents
(page text used only to discover product names). It reports failures; it
never substitutes anything for data it could not get.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class Query:
    text: str
    market: str = "US"
    category: str = ""
    limit: int = 5
    categories: list = field(default_factory=list)


@dataclass
class Record:
    name: str
    category: str
    identifiers: dict
    fields: dict          # Observation fields except product_key


@dataclass
class Document:
    url: str
    title: str
    text: str
    category: str = ""


@dataclass
class SourceResult:
    records: list = field(default_factory=list)
    documents: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    consulted: list = field(default_factory=list)   # pages tried and what happened


class SourceAdapter(ABC):
    name = ""
    access = ""          # "api", "web" or "export"
    paid = False         # needs approval and counts against spending limits

    @abstractmethod
    def status(self) -> tuple:
        """(ready, explanation)"""

    @abstractmethod
    def collect(self, query: Query) -> SourceResult:
        ...
