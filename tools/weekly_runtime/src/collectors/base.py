from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import Protocol

from src.models.products import CollectedProduct


class CollectionRunSource(Protocol):
    """Metadata required to associate an ingestion run with its source."""

    source_name: str
    brand_name: str
    collector_name: str
    collector_version: str


class ProductCollector(ABC):
    source_name: str
    brand_name: str
    collector_name: str
    collector_version: str

    @abstractmethod
    def collect(self, max_products: int | None = None) -> Iterable[CollectedProduct]:
        """Yield source facts without performing database writes."""
