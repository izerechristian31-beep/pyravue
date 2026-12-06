"""PYRAVUE P2P network engine (Stage 2)."""

from .client import PeerClient
from .discovery import SERVICE_TYPE, DiscoveryService, build_service_info, parse_service_info
from .errors import (
    AuthError,
    DownloadInterrupted,
    IntegrityError,
    OfflineModeError,
    PairingError,
    PathTraversalError,
    PermissionDeniedError,
    PyravueNetworkError,
    RangeError,
    TransferError,
)
from .manager import NetworkManager, PairingAttempt
from .models import DownloadResult, PairingPin, PairingRequest, PeerEndpoint
from .pairing import PairingManager
from .server import PeerServer

__all__ = [
    "SERVICE_TYPE",
    "AuthError",
    "DiscoveryService",
    "DownloadInterrupted",
    "DownloadResult",
    "IntegrityError",
    "NetworkManager",
    "OfflineModeError",
    "PairingAttempt",
    "PairingError",
    "PermissionDeniedError",
    "PairingManager",
    "PairingPin",
    "PairingRequest",
    "PathTraversalError",
    "PeerClient",
    "PeerEndpoint",
    "PeerServer",
    "PyravueNetworkError",
    "RangeError",
    "TransferError",
    "build_service_info",
    "parse_service_info",
]
