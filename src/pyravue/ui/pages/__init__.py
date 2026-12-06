"""All PYRAVUE workspace pages."""

from .assistant import AssistantPage
from .base import Page, PlaceholderPage
from .dashboard import DiscoverPage, HomePage
from .devices import NearbyDevicesPage
from .health import BrainPage, NetworkHealthPage
from .integrity import StorageIntegrityPage
from .library import ContinueWatchingPage, LibraryPage, WatchlistPage
from .network_map import NetworkMapPage, WatchOnDevicePage
from .permissions import DevicePermissionsPage
from .recovery import ActivityRecoveryPage
from .remote import RemoteLibrariesPage
from .settings import SettingsPage
from .smart_search import SmartSearchPage
from .subtitles import SubtitlesPage
from .transfers import DistributedStoragePage, TransfersPage

__all__ = [
    "Page",
    "PlaceholderPage",
    "HomePage",
    "DiscoverPage",
    "SmartSearchPage",
    "LibraryPage",
    "WatchlistPage",
    "ContinueWatchingPage",
    "NearbyDevicesPage",
    "NetworkMapPage",
    "RemoteLibrariesPage",
    "DistributedStoragePage",
    "TransfersPage",
    "NetworkHealthPage",
    "ActivityRecoveryPage",
    "BrainPage",
    "AssistantPage",
    "WatchOnDevicePage",
    "SettingsPage",
    "SubtitlesPage",
    "DevicePermissionsPage",
    "StorageIntegrityPage",
]
