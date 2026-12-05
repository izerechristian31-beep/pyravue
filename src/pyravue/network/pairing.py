"""One-time PIN pairing with an explicit local approval step.

Pairing flow
------------
1. Device B (the approver) creates a six-digit PIN valid for five minutes.
2. Device A (the initiator) sends the PIN plus its identity and a secret hash
   to ``POST /api/pair/request``. The PIN is consumed immediately.
3. B stores A as a *pending* device and shows the request to its local user.
4. The local user on B explicitly approves (or denies) the request.
5. Only after approval is a shared bearer token generated and stored on B.
   A polls with its request secret and receives that token.
6. Both sides now have the same token bound to the peer's device ID.

Nothing in this module auto-approves a device.
"""

from __future__ import annotations

import hmac
import secrets
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable, Optional

from ..core.trust import TrustStore
from .errors import PairingError
from .models import PairingPin, PairingRequest
from .security import (
    generate_pin,
    hash_pin,
    hash_secret,
    new_auth_token,
    verify_pin_digest,
)

DEFAULT_PIN_TTL = 300  # five minutes
DEFAULT_REQUEST_TTL = 600


@dataclass
class _PinSession:
    salt: bytes
    digest: str
    expires_at: float
    used: bool = False


@dataclass
class _PendingRequest:
    request_id: str
    device_id: str
    device_name: str
    host: str
    port: int
    secret_digest: str
    created_at: float
    expires_at: float
    status: str = "pending"
    token: Optional[str] = None


class PairingManager:
    def __init__(
        self,
        trust: TrustStore,
        *,
        pin_ttl: int = DEFAULT_PIN_TTL,
        request_ttl: int = DEFAULT_REQUEST_TTL,
        clock: Callable[[], float] = time.time,
        token_factory: Callable[[], str] = new_auth_token,
    ):
        self._trust = trust
        self._pin_ttl = int(pin_ttl)
        self._request_ttl = int(request_ttl)
        self._clock = clock
        self._token_factory = token_factory
        self._pin: Optional[_PinSession] = None
        self._requests: dict[str, _PendingRequest] = {}

    # ------------------------------------------------------------------
    # PIN lifecycle
    # ------------------------------------------------------------------
    def create_pin(self, ttl: Optional[int] = None) -> PairingPin:
        """Create a fresh PIN, invalidating any previous unused PIN."""

        now = self._clock()
        ttl = self._pin_ttl if ttl is None else int(ttl)
        pin = generate_pin()
        salt = secrets.token_bytes(16)
        digest = hash_pin(pin, salt)
        self._pin = _PinSession(
            salt=salt,
            digest=digest,
            expires_at=now + ttl,
        )
        return PairingPin(pin=pin, expires_at=now + ttl, created_at=now)

    def _consume_pin(self, pin: str) -> bool:
        now = self._clock()
        session = self._pin
        if session is None or session.used or now >= session.expires_at:
            return False
        if not verify_pin_digest(pin, session.salt, session.digest):
            return False
        session.used = True
        return True

    def pin_active(self) -> bool:
        session = self._pin
        return bool(
            session
            and not session.used
            and self._clock() < session.expires_at
        )

    # ------------------------------------------------------------------
    # Pairing requests
    # ------------------------------------------------------------------
    def create_request(
        self,
        *,
        device_id: str,
        device_name: str,
        host: str,
        port: int,
        pin: str,
        request_secret_hash: str,
    ) -> Optional[PairingRequest]:
        """Validate a PIN and record a pending (never auto-approved) request."""

        if not device_id or not request_secret_hash:
            return None
        self._expire()
        if not self._consume_pin(pin or ""):
            return None

        now = self._clock()
        request_id = uuid.uuid4().hex
        pending = _PendingRequest(
            request_id=request_id,
            device_id=device_id,
            device_name=device_name or device_id,
            host=host,
            port=int(port),
            secret_digest=request_secret_hash,
            created_at=now,
            expires_at=now + self._request_ttl,
        )
        self._requests[request_id] = pending
        # Pending device is visible in SQLite but approved=0 and has no token.
        self._trust.upsert_pending(pending.device_id, pending.device_name, host, int(port))
        return self._public(pending)

    def get_request(self, request_id: str) -> Optional[PairingRequest]:
        self._expire()
        pending = self._requests.get(request_id)
        return self._public(pending) if pending else None

    def status(
        self,
        request_id: str,
        device_id: str,
        request_secret: str,
    ) -> PairingRequest:
        """Return a request's status to the initiating peer.

        The request secret protects the token from being collected by any
        other device that happens to learn the request ID.
        """

        self._expire()
        pending = self._requests.get(request_id)
        if pending is None:
            raise PairingError("Unknown pairing request")
        if not hmac.compare_digest(pending.device_id, device_id):
            raise PairingError("Pairing request belongs to another device")
        supplied = hash_secret(request_secret or "")
        if not hmac.compare_digest(pending.secret_digest, supplied):
            raise PairingError("Invalid pairing request secret")
        include_token = pending.status == "approved" and pending.token is not None
        return self._public(pending, include_token=include_token)

    def approve(self, request_id: str) -> PairingRequest:
        """Explicit local approval: mint the shared token and trust the peer."""

        self._expire()
        pending = self._requests.get(request_id)
        if pending is None:
            raise PairingError("Unknown pairing request")
        if pending.status == "denied":
            raise PairingError("Pairing request was denied")
        if pending.status == "expired":
            raise PairingError("Pairing request expired")
        if pending.status != "approved":
            token = self._token_factory()
            self._trust.approve(pending.device_id, token)
            pending.token = token
            pending.status = "approved"
        return self._public(pending)

    def deny(self, request_id: str) -> PairingRequest:
        self._expire()
        pending = self._requests.get(request_id)
        if pending is None:
            raise PairingError("Unknown pairing request")
        if pending.status == "approved":
            raise PairingError("Pairing request was already approved")
        pending.status = "denied"
        pending.token = None
        self._trust.revoke(pending.device_id)
        return self._public(pending)

    def list_pending(self) -> list[PairingRequest]:
        self._expire()
        return [
            self._public(pending)
            for pending in sorted(
                self._requests.values(), key=lambda item: item.created_at
            )
            if pending.status == "pending"
        ]

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _expire(self) -> None:
        now = self._clock()
        for pending in self._requests.values():
            if pending.status == "pending" and now >= pending.expires_at:
                pending.status = "expired"
                pending.token = None

    def _public(
        self,
        pending: _PendingRequest,
        *,
        include_token: bool = False,
    ) -> PairingRequest:
        return PairingRequest(
            request_id=pending.request_id,
            device_id=pending.device_id,
            device_name=pending.device_name,
            host=pending.host,
            port=pending.port,
            status=pending.status,
            created_at=pending.created_at,
            expires_at=pending.expires_at,
            token=pending.token if include_token else None,
        )
