"""All PYRAVUE workspace pages."""

from .base import Page, PlaceholderPage
from .dashboard import DiscoverPage, HomePage
from .devices import NearbyDevicesPage
from .health import BrainPage, NetworkHealthPage
from .library import ContinueWatchingPage, LibraryPage, WatchlistPage
from .network_map import NetworkMapPage, WatchOnDevicePage
from .remote import RemoteLibrariesPage
from .settings import SettingsPage
from .transfers import DistributedStoragePage, TransfersPage

__all__ = [
    "Page",
    "PlaceholderPage",
    "HomePage",
    "DiscoverPage",
    "LibraryPage",
    "WatchlistPage",
    "ContinueWatchingPage",
    "NearbyDevicesPage",
    "NetworkMapPage",
    "RemoteLibrariesPage",
    "DistributedStoragePage",
    "TransfersPage",
    "NetworkHealthPage",
    "BrainPage",
    "WatchOnDevicePage",
    "SettingsPage",
]
