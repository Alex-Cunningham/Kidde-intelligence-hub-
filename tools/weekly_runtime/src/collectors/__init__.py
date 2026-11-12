"""Source collectors."""

from .discovery import FallbackProductUrlDiscovery, ProductUrlDiscoveryStrategy, UrlFileDiscovery
from .kidde import KiddeProductCollector
from .lowes import LowesFirstAlertCollector

__all__ = [
    "FallbackProductUrlDiscovery",
    "KiddeProductCollector",
    "LowesFirstAlertCollector",
    "ProductUrlDiscoveryStrategy",
    "UrlFileDiscovery",
]
