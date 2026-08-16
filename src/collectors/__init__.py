"""Source collectors."""

from .discovery import FallbackProductUrlDiscovery, ProductUrlDiscoveryStrategy, UrlFileDiscovery
from .lowes import LowesFirstAlertCollector

__all__ = [
    "FallbackProductUrlDiscovery",
    "LowesFirstAlertCollector",
    "ProductUrlDiscoveryStrategy",
    "UrlFileDiscovery",
]
