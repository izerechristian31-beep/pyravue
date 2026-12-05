"""Stage 2 P2P network tests.

Sections
========
1. Unit tests: path/range/security primitives, trust store, pairing state
   machine, library hashing, and Zeroconf record build/parse/browse logic.
2. One-computer loopback integration tests: two independent peer servers with
   separate SQLite databases and directories on 127.0.0.1.
3. Two-physical-computer LAN test: opt-in only (``PYRAVUE_LAN_HOST`` /
   ``PYRAVUE_LAN_PORT``) and skipped by default. It was *not* run as part of
   this test suite.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import aiohttp
import pytest
import pytest_asyncio

from pyravue.core.config import ConfigService
from pyravue.core.database import Database
from pyravue.core.library import VideoLibrary, sha256_file
from pyravue.core.transfers import TransferStore
from pyravue.core.trust import TrustStore
from pyravue.network.client import PeerClient
from pyravue.network.discovery import (
    DiscoveryService,
    build_service_info,
    parse_service_info,
)
from pyravue.network.errors import (
    AuthError,
    DownloadInterrupted,
    IntegrityError,
    PairingError,
    PathTraversalError,
    RangeError,
    TransferError,
)
from pyravue.network.models import PairingRequest, PeerEndpoint
from pyravue.network.pairing import PairingManager
from pyravue.network.security import (
    new_request_secret,
    parse_range_header,
    safe_filename,
    safe_join,
)
from pyravue.network.server import AUTH_SCHEME, DEVICE_HEADER, PeerServer


# ===========================================================================
# Shared loopback helpers
# ===========================================================================


@dataclass
class LoopbackPeer:
    base: Path
    name: str
    db: Database
    config: ConfigService
    library: VideoLibrary
    trust: TrustStore
    transfers: TransferStore
    server: PeerServer
    port: int = 0

    @property
    def device_id(self) -> str:
        return self.server.device_id

    @property
    def host(self) -> str:
        return "127.0.0.1"

    async def start(self) -> "LoopbackPeer":
        self.port = await self.server.start("127.0.0.1", 0)
        self.server.advertise_host = "127.0.0.1"
        return self

    async def stop(self) -> None:
        await self.server.stop()


def make_peer(base: Path, name: str) -> LoopbackPeer:
    base.mkdir(parents=True, exist_ok=True)
    db = Database(str(base / "peer.db"))
    config = ConfigService(db)
    config.set_setting("device_name", name)
    config.set_setting("download_dir", str(base / "downloads"))
    config.set_setting("server_port", "0")
    library = VideoLibrary(db)
    trust = TrustStore(db)
    transfers = TransferStore(db)
    server = PeerServer(
        device_id=config.device_id(),
        device_name=name,
        library=library,
        trust=trust,
        host="127.0.0.1",
        port=0,
    )
    return LoopbackPeer(
        base=base,
        name=name,
        db=db,
        config=config,
        library=library,
        trust=trust,
        transfers=transfers,
        server=server,
    )


def make_client(
    initiator: LoopbackPeer,
    target: LoopbackPeer,
    *,
    token: Optional[str] = None,
) -> PeerClient:
    return PeerClient(
        target.host,
        target.port,
        device_id=initiator.device_id,
        device_name=initiator.name,
        token=token,
        peer_device_id=target.device_id,
        advertise_host=initiator.host,
        advertise_port=initiator.port,
    )


def add_test_video(
    peer: LoopbackPeer,
    filename: str,
    data: bytes,
    *,
    title: Optional[str] = None,
    shareable: bool = True,
) -> tuple[int, dict]:
    media = peer.base / "media"
    media.mkdir(exist_ok=True)
    path = media / filename
    path.write_bytes(data)
    video_id = peer.library.add_video(
        str(path),
        title=title or filename,
        rights_label="test-owned",
        shareable=shareable,
    )
    row = peer.library.get_video(video_id)
    assert row is not None
    return video_id, row


@dataclass
class PendingPairing:
    initiator: LoopbackPeer
    approver: LoopbackPeer
    client: PeerClient
    request_id: str
    secret: str


async def begin_pairing(
    initiator: LoopbackPeer,
    approver: LoopbackPeer,
    *,
    pin: Optional[str] = None,
) -> PendingPairing:
    pin = pin or approver.server.pairing.create_pin().pin
    client = make_client(initiator, approver)
    secret = new_request_secret()
    response = await client.pair_request(pin, secret)
    return PendingPairing(
        initiator=initiator,
        approver=approver,
        client=client,
        request_id=str(response["request_id"]),
        secret=secret,
    )


async def finish_pairing(pending: PendingPairing, *, approve: bool = True) -> str:
    if approve:
        pending.approver.server.pairing.approve(pending.request_id)
    status = await pending.client.pair_status(pending.request_id, pending.secret)
    assert status["status"] == "approved"
    token = status["auth_token"]
    pending.initiator.trust.add_trusted(
        pending.approver.device_id,
        pending.approver.name,
        pending.approver.host,
        pending.approver.port,
        token,
        approved=True,
    )
    pending.client.token = token
    return str(token)


async def paired_peers(peer_a: LoopbackPeer, peer_b: LoopbackPeer) -> str:
    pending = await begin_pairing(peer_a, peer_b)
    return await finish_pairing(pending)


@pytest_asyncio.fixture
async def peers(tmp_path: Path):
    peer_a = make_peer(tmp_path / "peer_a", "Peer A")
    peer_b = make_peer(tmp_path / "peer_b", "Peer B")
    await peer_a.start()
    await peer_b.start()
    try:
        yield peer_a, peer_b
    finally:
        await peer_a.stop()
        await peer_b.stop()


# ===========================================================================
# 1. Unit tests
# ===========================================================================


class TestSecurityPrimitives:
    def test_safe_filename_strips_traversal_and_separators(self):
        assert safe_filename("../../etc/passwd") == "passwd"
        assert safe_filename("..\\..\\Windows\\system.ini") == "system.ini"
        assert safe_filename("/absolute/path/movie.mp4") == "movie.mp4"
        assert safe_filename("") == "video.bin"
        assert safe_filename("..", fallback="fallback.mp4") == "fallback.mp4"
        assert safe_filename("bad\x00name\n.mp4") == "badname.mp4"

    def test_safe_join_confines_paths(self, tmp_path: Path):
        inside = safe_join(str(tmp_path), "safe.mp4")
        assert Path(inside).parent == tmp_path.resolve()
        with pytest.raises(PathTraversalError):
            safe_join(str(tmp_path), "..", "escape.mp4")
        with pytest.raises(PathTraversalError):
            safe_join(str(tmp_path), "/etc/passwd")

    def test_range_header_parsing(self):
        assert parse_range_header(None, 100) is None
        assert parse_range_header("bytes=0-9", 100) == (0, 9)
        assert parse_range_header("bytes=10-", 100) == (10, 99)
        assert parse_range_header("bytes=-10", 100) == (90, 99)
        assert parse_range_header("bytes=90-999", 100) == (90, 99)
        for invalid in ("bytes=100-", "bytes=9-2", "bytes=abc", "items=0-1", "bytes=1-2,4-5"):
            with pytest.raises(RangeError):
                parse_range_header(invalid, 100)
        with pytest.raises(RangeError):
            parse_range_header("bytes=-0", 100)

    def test_sha256_file_matches_hashlib(self, tmp_path: Path):
        payload = os.urandom(4096)
        path = tmp_path / "payload.bin"
        path.write_bytes(payload)
        assert sha256_file(str(path)) == hashlib.sha256(payload).hexdigest()


class TestTrustStore:
    def test_auth_state_machine(self, tmp_path: Path):
        db = Database(str(tmp_path / "trust.db"))
        trust = TrustStore(db)

        assert trust.authenticate(None, None) == (False, "missing")
        assert trust.authenticate("unknown", "token") == (False, "unknown")

        trust.upsert_pending("device-1", "Laptop", "127.0.0.1", 8080)
        row = trust.get("device-1")
        assert row is not None and row["approved"] == 0
        assert trust.authenticate("device-1", "anything") == (False, "pending")

        trust.approve("device-1", "shared-secret")
        assert trust.authenticate("device-1", "shared-secret") == (True, "ok")
        assert trust.authenticate("device-1", "wrong") == (False, "invalid_token")
        assert trust.get_token("device-1") == "shared-secret"

        trust.revoke("device-1")
        assert trust.get_token("device-1") is None
        assert trust.authenticate("device-1", "shared-secret") == (False, "pending")


class TestPairingManager:
    def test_pin_single_use_and_explicit_approval(self, tmp_path: Path):
        db = Database(str(tmp_path / "pairing.db"))
        trust = TrustStore(db)
        pairing = PairingManager(trust)

        pin = pairing.create_pin()
        assert len(pin.pin) == 6 and pin.expires_in <= 300

        request = pairing.create_request(
            device_id="peer-a",
            device_name="Peer A",
            host="127.0.0.1",
            port=9000,
            pin=pin.pin,
            request_secret_hash=hashlib.sha256(b"secret").hexdigest(),
        )
        assert request is not None and request.status == "pending"
        assert trust.get("peer-a")["approved"] == 0

        # PIN is single-use.
        assert (
            pairing.create_request(
                device_id="peer-a",
                device_name="Peer A",
                host="127.0.0.1",
                port=9000,
                pin=pin.pin,
                request_secret_hash=hashlib.sha256(b"secret").hexdigest(),
            )
            is None
        )

        # Wrong request secret cannot read status or token.
        with pytest.raises(PairingError):
            pairing.status(request.request_id, "peer-a", "wrong-secret")

        pending = pairing.status(request.request_id, "peer-a", "secret")
        assert pending.status == "pending" and pending.token is None

        approved = pairing.approve(request.request_id)
        assert approved.status == "approved"
        assert trust.get("peer-a")["approved"] == 1

        status = pairing.status(request.request_id, "peer-a", "secret")
        assert status.status == "approved"
        assert status.token == trust.get_token("peer-a")
        assert len(pairing.list_pending()) == 0

    def test_expired_pin_is_rejected(self, tmp_path: Path):
        db = Database(str(tmp_path / "expiry.db"))
        trust = TrustStore(db)
        now = [1000.0]
        pairing = PairingManager(trust, clock=lambda: now[0], pin_ttl=10)
        pin = pairing.create_pin()
        now[0] += 11
        assert (
            pairing.create_request(
                device_id="peer-a",
                device_name="Peer A",
                host="127.0.0.1",
                port=9000,
                pin=pin.pin,
                request_secret_hash=hashlib.sha256(b"secret").hexdigest(),
            )
            is None
        )

    def test_denied_request_never_gets_token(self, tmp_path: Path):
        db = Database(str(tmp_path / "deny.db"))
        trust = TrustStore(db)
        pairing = PairingManager(trust)
        pin = pairing.create_pin()
        request = pairing.create_request(
            device_id="peer-a",
            device_name="Peer A",
            host="127.0.0.1",
            port=9000,
            pin=pin.pin,
            request_secret_hash=hashlib.sha256(b"secret").hexdigest(),
        )
        assert request is not None
        pairing.deny(request.request_id)
        status = pairing.status(request.request_id, "peer-a", "secret")
        assert status.status == "denied" and status.token is None
        assert not trust.is_approved("peer-a")


class TestVideoLibrary:
    def test_hashes_and_shareable_filter(self, tmp_path: Path):
        db = Database(str(tmp_path / "library.db"))
        library = VideoLibrary(db)
        payload = b"hello pyravue" * 100
        shared = tmp_path / "shared.mp4"
        private = tmp_path / "private.mp4"
        shared.write_bytes(payload)
        private.write_bytes(b"private")

        shared_id = library.add_video(str(shared), title="Shared", shareable=True)
        private_id = library.add_video(str(private), title="Private", shareable=False)

        row = library.get_video(shared_id)
        assert row["sha256"] == hashlib.sha256(payload).hexdigest()
        assert library.get_shareable_video(shared_id) is not None
        assert library.get_shareable_video(private_id) is None

        public = library.public_shareable_videos()
        assert [item["id"] for item in public] == [shared_id]
        assert public[0]["filename"] == "shared.mp4"
        assert "path" not in public[0]


class FakeZeroconf:
    def __init__(self):
        self.registered = []
        self.unregistered = []
        self.closed = False

    def register_service(self, info):
        self.registered.append(info)

    def unregister_service(self, info):
        self.unregistered.append(info)

    def close(self):
        self.closed = True

    def get_service_info(self, service_type, name, timeout=0):
        return None


class FakeBrowser:
    def __init__(self):
        self.cancelled = False

    def cancel(self):
        self.cancelled = True


class TestZeroconfLogic:
    def test_build_and_parse_service_info(self):
        info = build_service_info("device-123", "Living Room", "127.0.0.1", 8765)
        assert info.port == 8765
        peer = parse_service_info(info)
        assert peer is not None
        assert peer.device_id == "device-123"
        assert peer.device_name == "Living Room"
        assert peer.host == "127.0.0.1"
        assert peer.port == 8765
        assert peer.source == "mdns"

    def test_registration_and_browse_logic_with_fake_zeroconf(self, tmp_path: Path):
        fake_zc = FakeZeroconf()
        fake_browser = FakeBrowser()
        discovery = DiscoveryService(
            "self-device",
            "Self",
            zeroconf_factory=lambda: fake_zc,
            browser_factory=lambda zc, service_type, handlers: fake_browser,
        )
        discovery.start("127.0.0.1", 7000)
        assert len(fake_zc.registered) == 1
        assert fake_zc.registered[0].port == 7000
        assert fake_browser.cancelled is False

        # Simulate a remote service record arriving from the browser thread.
        remote = build_service_info("remote-device", "Remote", "127.0.0.1", 7001)
        peer = discovery._handle_service_info(remote)
        assert peer is not None
        assert [item.device_id for item in discovery.list_peers()] == ["remote-device"]

        # Our own advertisement must be ignored.
        own = build_service_info("self-device", "Self", "127.0.0.1", 7000)
        assert discovery._handle_service_info(own) is None
        assert len(discovery.list_peers()) == 1

        discovery.stop()
        assert fake_browser.cancelled is True
        assert fake_zc.unregistered and fake_zc.closed is True
        assert discovery.list_peers() == []

    def test_parse_rejects_missing_identity(self):
        from types import SimpleNamespace

        info = SimpleNamespace(
            properties={"device_name": b"X"},
            port=7000,
            name="missing.device._pyravue._tcp.local.",
            parsed_addresses=lambda: ["127.0.0.1"],
        )
        assert parse_service_info(info) is None


# ===========================================================================
# 2. One-computer loopback integration tests
# ===========================================================================


class TestLoopbackIntegration:
    async def test_manual_connection_and_unauthorized_rejection(self, peers):
        peer_a, peer_b = peers
        client = make_client(peer_a, peer_b)
        try:
            info = await client.get_info()
            assert info["device_id"] == peer_b.device_id
            assert info["device_name"] == "Peer B"

            with pytest.raises(AuthError):
                await client.list_videos()
        finally:
            await client.close()

        # Raw unauthenticated request -> 401.
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"http://127.0.0.1:{peer_b.port}/api/videos"
            ) as response:
                assert response.status == 401

            # Unknown device -> 401.
            async with session.get(
                f"http://127.0.0.1:{peer_b.port}/api/videos",
                headers={
                    DEVICE_HEADER: "unknown-device",
                    "Authorization": f"{AUTH_SCHEME} token",
                },
            ) as response:
                assert response.status == 401

        # Known but unapproved (pending) device -> 403.
        peer_b.trust.upsert_pending(
            peer_a.device_id, peer_a.name, peer_a.host, peer_a.port
        )
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"http://127.0.0.1:{peer_b.port}/api/videos",
                headers={
                    DEVICE_HEADER: peer_a.device_id,
                    "Authorization": f"{AUTH_SCHEME} anything",
                },
            ) as response:
                assert response.status == 403

        # An approved device with the wrong token -> 401.
        peer_b.trust.approve(peer_a.device_id, "right-token")
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"http://127.0.0.1:{peer_b.port}/api/videos",
                headers={
                    DEVICE_HEADER: peer_a.device_id,
                    "Authorization": f"{AUTH_SCHEME} wrong-token",
                },
            ) as response:
                assert response.status == 401

    async def test_pin_pairing_explicit_approval_and_shareable_listing(self, peers):
        peer_a, peer_b = peers
        data = b"shareable-video" * 1000
        shared_id, shared_row = add_test_video(peer_b, "shared.mp4", data, title="Shared")
        private_id, _ = add_test_video(
            peer_b, "private.mp4", b"private-video", title="Private", shareable=False
        )

        client = make_client(peer_a, peer_b)
        pin = peer_b.server.pairing.create_pin().pin
        secret = new_request_secret()

        # Invalid PIN is rejected.
        with pytest.raises(PairingError):
            await client.pair_request("000000" if pin != "000000" else "111111", secret)

        response = await client.pair_request(pin, secret)
        request_id = response["request_id"]
        assert response["status"] == "pending"

        # PIN is single use.
        with pytest.raises(PairingError):
            await client.pair_request(pin, new_request_secret())

        # Before explicit approval, the peer is pending and gets no token.
        status = await client.pair_status(request_id, secret)
        assert status["status"] == "pending"
        assert "auth_token" not in status
        assert peer_b.trust.get(peer_a.device_id)["approved"] == 0
        assert peer_a.trust.get(peer_b.device_id) is None
        with pytest.raises(AuthError):
            await client.list_videos()

        # Local user explicitly approves.
        approved = peer_b.server.pairing.approve(request_id)
        assert approved.status == "approved"

        status = await client.pair_status(request_id, secret)
        assert status["status"] == "approved"
        token = status["auth_token"]
        assert token

        # Initiator records the mutual trust and can now use the API.
        peer_a.trust.add_trusted(
            peer_b.device_id,
            peer_b.name,
            peer_b.host,
            peer_b.port,
            token,
            approved=True,
        )
        client.token = token
        videos = await client.list_videos()
        assert [video["id"] for video in videos] == [shared_id]
        assert videos[0]["filename"] == "shared.mp4"
        assert videos[0]["sha256"] == hashlib.sha256(data).hexdigest()
        assert private_id not in [video["id"] for video in videos]

        # Both sides persist the same shared token.
        assert peer_a.trust.get_token(peer_b.device_id) == token
        assert peer_b.trust.get_token(peer_a.device_id) == token
        await client.close()

    async def test_range_requests_return_206(self, peers):
        peer_a, peer_b = peers
        data = bytes(range(256)) * 64  # 16 KiB, deterministic
        video_id, _ = add_test_video(peer_b, "range.mp4", data)
        token = await paired_peers(peer_a, peer_b)
        headers = {
            DEVICE_HEADER: peer_a.device_id,
            "Authorization": f"{AUTH_SCHEME} {token}",
        }
        url = f"http://127.0.0.1:{peer_b.port}/api/videos/{video_id}/download"

        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers) as response:
                assert response.status == 200
                assert response.headers["Accept-Ranges"] == "bytes"
                assert await response.read() == data

            async with session.get(
                url, headers={**headers, "Range": "bytes=10-29"}
            ) as response:
                assert response.status == 206
                assert response.headers["Accept-Ranges"] == "bytes"
                assert response.headers["Content-Range"] == f"bytes 10-29/{len(data)}"
                assert response.headers["Content-Length"] == "20"
                assert await response.read() == data[10:30]

            async with session.get(
                url, headers={**headers, "Range": "bytes=999999-"}
            ) as response:
                assert response.status == 416
                assert response.headers["Content-Range"] == f"bytes */{len(data)}"

    async def test_path_traversal_is_rejected(self, peers, tmp_path: Path):
        peer_a, peer_b = peers
        data = b"traversal-test" * 100
        video_id, _ = add_test_video(peer_b, "safe.mp4", data)
        token = await paired_peers(peer_a, peer_b)
        headers = {
            DEVICE_HEADER: peer_a.device_id,
            "Authorization": f"{AUTH_SCHEME} {token}",
        }
        base_url = f"http://127.0.0.1:{peer_b.port}"

        async with aiohttp.ClientSession() as session:
            for path in (
                "/api/videos/../../../../etc/passwd/download",
                "/api/videos/not-a-number/download",
                "/api/videos/999999/download",
            ):
                async with session.get(base_url + path, headers=headers) as response:
                    assert response.status in (400, 404), path

        # A malicious peer-supplied filename is sanitized and confined locally.
        client = make_client(peer_a, peer_b, token=token)
        malicious = dict(peer_b.library.get_video(video_id))
        malicious["filename"] = "../../../../tmp/pyravue-escape.mp4"
        result = await client.download_video(
            malicious, str(peer_a.base / "downloads"), transfers=peer_a.transfers
        )
        destination = Path(result.path)
        assert destination.parent == (peer_a.base / "downloads").resolve()
        assert destination.name == "pyravue-escape.mp4"
        assert not Path("/tmp/pyravue-escape.mp4").exists()
        assert destination.read_bytes() == data
        await client.close()

    async def test_resumable_download_interrupt_and_resume(self, peers):
        peer_a, peer_b = peers
        data = os.urandom(1024 * 1024)  # 1 MiB
        video_id, video_row = add_test_video(peer_b, "resume.mp4", data)
        token = await paired_peers(peer_a, peer_b)
        client = make_client(peer_a, peer_b, token=token)

        assert video_row["sha256"] == hashlib.sha256(data).hexdigest()
        download_dir = peer_a.base / "downloads"
        stop_event = asyncio.Event()

        def progress(downloaded: int, total: int) -> None:
            if downloaded >= 192 * 1024:
                stop_event.set()

        with pytest.raises(DownloadInterrupted) as interrupted:
            await client.download_video(
                peer_b.library.public_video(video_row),
                str(download_dir),
                transfers=peer_a.transfers,
                stop_event=stop_event,
                on_progress=progress,
            )

        part_path = Path(interrupted.value.part_path)
        assert interrupted.value.bytes_downloaded > 0
        assert part_path.exists()
        assert 0 < part_path.stat().st_size < len(data)
        first_transfer = peer_a.transfers.get(interrupted.value.transfer_id)
        assert first_transfer["status"] == "interrupted"
        assert first_transfer["downloaded_bytes"] == part_path.stat().st_size

        # Resume: the client sees the .part file, sends Range, receives 206.
        result = await client.download_video(
            peer_b.library.public_video(video_row),
            str(download_dir),
            transfers=peer_a.transfers,
        )
        assert result.resumed is True
        assert Path(result.path).exists()
        assert not part_path.exists()
        assert Path(result.path).read_bytes() == data
        assert result.sha256 == hashlib.sha256(data).hexdigest()
        completed = peer_a.transfers.get(result.transfer_id)
        assert completed["status"] == "completed"
        assert completed["downloaded_bytes"] == len(data)
        await client.close()

    async def test_sha256_mismatch_quarantines_download(self, peers):
        peer_a, peer_b = peers
        data = b"integrity-check" * 500
        video_id, video_row = add_test_video(peer_b, "corrupt.mp4", data)
        token = await paired_peers(peer_a, peer_b)
        client = make_client(peer_a, peer_b, token=token)

        tampered = peer_b.library.public_video(video_row)
        tampered["sha256"] = "0" * 64
        download_dir = peer_a.base / "downloads"

        with pytest.raises(IntegrityError):
            await client.download_video(
                tampered, str(download_dir), transfers=peer_a.transfers
            )

        assert not (download_dir / "corrupt.mp4").exists()
        assert not (download_dir / "corrupt.mp4.part").exists()
        quarantined = list(download_dir.glob("corrupt.mp4.part.corrupt-*"))
        assert len(quarantined) == 1
        assert quarantined[0].read_bytes() == data

        latest = peer_a.transfers.list_recent(limit=1)[0]
        assert latest["status"] == "integrity_failed"
        assert "SHA-256 mismatch" in (latest["error_message"] or "")
        await client.close()

    async def test_unknown_video_and_wrong_token_on_download(self, peers):
        peer_a, peer_b = peers
        video_id, _ = add_test_video(peer_b, "guarded.mp4", b"guarded")
        private_id, _ = add_test_video(
            peer_b, "not-shared.mp4", b"not shared", shareable=False
        )
        token = await paired_peers(peer_a, peer_b)
        url = f"http://127.0.0.1:{peer_b.port}/api/videos/{video_id}/download"

        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                headers={
                    DEVICE_HEADER: peer_a.device_id,
                    "Authorization": f"{AUTH_SCHEME} {token}",
                },
            ) as response:
                assert response.status == 200

            # Directly requesting a catalogued but non-shareable ID must 404.
            async with session.get(
                f"http://127.0.0.1:{peer_b.port}/api/videos/{private_id}/download",
                headers={
                    DEVICE_HEADER: peer_a.device_id,
                    "Authorization": f"{AUTH_SCHEME} {token}",
                },
            ) as response:
                assert response.status == 404

            async with session.get(
                url,
                headers={
                    DEVICE_HEADER: peer_a.device_id,
                    "Authorization": f"{AUTH_SCHEME} wrong",
                },
            ) as response:
                assert response.status == 401

    async def test_network_manager_facade_end_to_end(self, tmp_path: Path):
        from pyravue.network.manager import NetworkManager

        peer_a = make_peer(tmp_path / "manager_a", "Manager A")
        peer_b = make_peer(tmp_path / "manager_b", "Manager B")
        manager_a = NetworkManager(
            config=peer_a.config,
            database=peer_a.db,
            library=peer_a.library,
            trust=peer_a.trust,
            transfers=peer_a.transfers,
            bind_host="127.0.0.1",
            port=0,
            discovery_enabled=False,
        )
        manager_b = NetworkManager(
            config=peer_b.config,
            database=peer_b.db,
            library=peer_b.library,
            trust=peer_b.trust,
            transfers=peer_b.transfers,
            bind_host="127.0.0.1",
            port=0,
            discovery_enabled=False,
        )
        await manager_a.start()
        await manager_b.start()
        try:
            peer = await manager_a.connect_manual("127.0.0.1", manager_b.port)
            assert peer.source == "manual"
            assert peer.device_id == manager_b.device_id

            pin = manager_b.create_pairing_pin()
            attempt = await manager_a.pair_with_peer(peer, pin.pin)
            pending = manager_b.pending_pairings()
            assert len(pending) == 1 and pending[0].device_id == manager_a.device_id

            manager_b.approve_pairing(pending[0].request_id)
            await manager_a.wait_for_approval(attempt, timeout=5, interval=0.05)
            assert manager_a.trust.get_token(manager_b.device_id)
            assert manager_b.trust.get_token(manager_a.device_id)

            payload = os.urandom(128 * 1024)
            media = peer_b.base / "media"
            media.mkdir(exist_ok=True)
            video_path = media / "manager.mp4"
            video_path.write_bytes(payload)
            video_id = peer_b.library.add_video(str(video_path), title="Manager Video")

            videos = await manager_a.remote_videos(peer)
            assert [video["id"] for video in videos] == [video_id]
            result = await manager_a.download_video(peer, videos[0])
            assert Path(result.path).read_bytes() == payload
            assert result.sha256 == hashlib.sha256(payload).hexdigest()
            assert manager_a.transfer_history(limit=1)[0]["status"] == "completed"
        finally:
            await manager_a.stop()
            await manager_b.stop()


# ===========================================================================
# 2b. Optional real-mDNS loopback smoke test
# ===========================================================================


@pytest.mark.skipif(
    os.environ.get("PYRAVUE_RUN_MDNS_TESTS") != "1",
    reason=(
        "real mDNS smoke test is opt-in; set PYRAVUE_RUN_MDNS_TESTS=1 "
        "on a machine where multicast is available"
    ),
)
async def test_real_zeroconf_loopback_registration_and_discovery():
    """Exercise real Zeroconf if multicast is available in this environment.

    Opt-in because container/sandbox multicast is frequently blocked. The
    deterministic fake-Zeroconf unit test above always covers the logic.
    """

    from zeroconf import Zeroconf

    device_id = f"mdns-{uuid.uuid4().hex[:12]}"
    zc = Zeroconf()
    info = build_service_info(device_id, "Loopback MDNS", "127.0.0.1", 45678)
    discovery = DiscoveryService("self-mdns", "Self MDNS")
    try:
        await asyncio.to_thread(zc.register_service, info)
        await asyncio.to_thread(discovery.start, "127.0.0.1", 45679)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 5.0
        while loop.time() < deadline:
            if any(peer.device_id == device_id for peer in discovery.list_peers()):
                break
            await asyncio.sleep(0.2)
        else:
            pytest.skip("mDNS multicast unavailable in this environment")
        assert any(peer.device_id == device_id for peer in discovery.list_peers())
    finally:
        await asyncio.to_thread(discovery.stop)
        try:
            await asyncio.to_thread(zc.unregister_service, info)
        finally:
            await asyncio.to_thread(zc.close)


# ===========================================================================
# 3. Two-physical-computer LAN test (opt-in; not run here)
# ===========================================================================


@pytest.mark.skipif(
    not os.environ.get("PYRAVUE_LAN_HOST"),
    reason=(
        "requires a second physical computer running PYRAVUE on the LAN; "
        "set PYRAVUE_LAN_HOST and PYRAVUE_LAN_PORT to enable"
    ),
)
async def test_two_physical_computer_manual_connection():
    """Opt-in smoke test against a real second computer.

    This was NOT executed in the current environment. To run it on a real
    two-computer LAN: start PYRAVUE on the second machine, then set
    ``PYRAVUE_LAN_HOST`` / ``PYRAVUE_LAN_PORT`` and run pytest normally.
    """

    host = os.environ["PYRAVUE_LAN_HOST"]
    port = int(os.environ.get("PYRAVUE_LAN_PORT", "8080"))
    client = PeerClient(
        host,
        port,
        device_id="lan-test-client",
        device_name="LAN Test Client",
    )
    try:
        info = await client.get_info()
        assert info.get("device_id")
        assert info.get("protocol") == "pyravue"
    finally:
        await client.close()
