"""Typed exceptions for the PYRAVUE P2P engine."""

from __future__ import annotations


class PyravueNetworkError(Exception):
    """Base class for all network-layer errors."""


class PairingError(PyravueNetworkError):
    """Pairing failed, expired, or was denied."""


class AuthError(PyravueNetworkError):
    """A peer is unknown, unapproved, or supplied a bad token."""


class PermissionDeniedError(AuthError):
    """A paired device is not allowed to use a specific permission scope."""

    def __init__(self, scope: str, message: str = ""):
        super().__init__(message or f"Device is not permitted to use the '{scope}' scope")
        self.scope = scope


class OfflineModeError(PyravueNetworkError):
    """A network action was refused because offline-first mode is active."""


class TransferError(PyravueNetworkError):
    """A transfer failed for a non-integrity reason."""


class IntegrityError(TransferError):
    """Downloaded bytes did not match the advertised SHA-256."""


class RangeError(PyravueNetworkError):
    """An HTTP Range header is malformed or unsatisfiable."""


class PathTraversalError(PyravueNetworkError):
    """A path escaped its allowed root directory."""


class DownloadInterrupted(TransferError):
    """A transfer was intentionally paused and can be resumed."""

    def __init__(self, transfer_id: int, part_path: str, bytes_downloaded: int):
        super().__init__(
            f"Transfer {transfer_id} interrupted at {bytes_downloaded} bytes; "
            f"partial file retained at {part_path}"
        )
        self.transfer_id = transfer_id
        self.part_path = part_path
        self.bytes_downloaded = bytes_downloaded
