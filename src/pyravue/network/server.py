"""Authenticated aiohttp server used by paired PYRAVUE peers."""

from __future__ import annotations

import asyncio
import mimetypes
import os
import time
import urllib.parse
from typing import Optional

from aiohttp import web

from ..core.audit import AuditLog
from ..core.library import VideoLibrary
from ..core.permissions import DevicePermissionStore
from ..core.trust import TrustStore
from .errors import PairingError, RangeError
from .pairing import PairingManager
from .security import parse_range_header, safe_filename

DEVICE_HEADER = "X-PYRAVUE-Device-Id"
AUTH_SCHEME = "Bearer"
DEFAULT_CHUNK_SIZE = 256 * 1024
PAIRING_FAILURE_LIMIT = 10
PAIRING_FAILURE_WINDOW = 60.0


class PeerServer:
    """HTTP API exposed to the LAN.

    Public endpoints: ``/api/info`` (identity) and the PIN pairing endpoints.
    Everything else requires a paired device ID plus shared bearer token.
    """

    def __init__(
        self,
        *,
        device_id: str,
        device_name: str,
        library: VideoLibrary,
        trust: TrustStore,
        pairing: Optional[PairingManager] = None,
        permissions: Optional[DevicePermissionStore] = None,
        audit: Optional[AuditLog] = None,
        # Safe default: never bind every interface unless the caller explicitly
        # asks for it. ``NetworkManager`` supplies the detected LAN address.
        host: str = "127.0.0.1",
        port: int = 0,
        advertise_host: Optional[str] = None,
    ):
        self.device_id = device_id
        self.device_name = device_name
        self.library = library
        self.trust = trust
        self.pairing = pairing or PairingManager(trust)
        self.permissions = permissions
        self.audit = audit
        self.host = host
        self.port = int(port)
        self.advertise_host = advertise_host
        self._runner: Optional[web.AppRunner] = None
        self._site: Optional[web.TCPSite] = None
        self._pair_failures: dict[str, list[float]] = {}

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def build_app(self) -> web.Application:
        app = web.Application(client_max_size=64 * 1024)
        app.router.add_get("/api/info", self.handle_info)
        app.router.add_post("/api/pair/request", self.handle_pair_request)
        app.router.add_post("/api/pair/status", self.handle_pair_status)
        app.router.add_get("/api/videos", self.handle_videos)
        app.router.add_get(
            r"/api/videos/{video_id:\d+}/download",
            self.handle_download,
        )
        return app

    async def start(self, host: Optional[str] = None, port: Optional[int] = None) -> int:
        host = self.host if host is None else host
        port = self.port if port is None else int(port)
        runner = web.AppRunner(self.build_app(), access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, host, port)
        try:
            await site.start()
        except Exception:
            await runner.cleanup()
            raise
        self._runner = runner
        self._site = site
        self.host = host
        bound = self._bound_port(runner, site, port)
        if bound <= 0:
            await runner.cleanup()
            self._runner = None
            self._site = None
            raise OSError("Could not determine the bound server port")
        self.port = bound
        return bound

    @staticmethod
    def _bound_port(runner: web.AppRunner, site: web.TCPSite, fallback: int) -> int:
        addresses = getattr(runner, "addresses", None) or []
        for address in addresses:
            try:
                return int(address[1])
            except (TypeError, IndexError, ValueError):
                continue
        server = getattr(site, "_server", None)
        sockets = getattr(server, "sockets", None) or []
        if sockets:
            try:
                return int(sockets[0].getsockname()[1])
            except (OSError, IndexError):
                pass
        return int(fallback)

    async def stop(self) -> None:
        runner = self._runner
        self._runner = None
        self._site = None
        if runner is not None:
            await runner.cleanup()

    # ------------------------------------------------------------------
    # Identity and pairing (unauthenticated but PIN-protected)
    # ------------------------------------------------------------------
    async def handle_info(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "protocol": "pyravue",
                "version": "1",
                "device_id": self.device_id,
                "device_name": self.device_name,
                "host": self.advertise_host or self.host,
                "port": self.port,
            }
        )

    def _pairing_rate_limited(self, remote: str) -> bool:
        now = time.monotonic()
        attempts = [
            stamp
            for stamp in self._pair_failures.get(remote, [])
            if now - stamp < PAIRING_FAILURE_WINDOW
        ]
        self._pair_failures[remote] = attempts
        return len(attempts) >= PAIRING_FAILURE_LIMIT

    def _record_pair_failure(self, remote: str) -> None:
        self._pair_failures.setdefault(remote, []).append(time.monotonic())

    async def handle_pair_request(self, request: web.Request) -> web.Response:
        remote = request.remote or "unknown"
        if self._pairing_rate_limited(remote):
            raise web.HTTPTooManyRequests(text="Too many pairing attempts")
        try:
            data = await request.json()
        except Exception:
            raise web.HTTPBadRequest(text="Invalid JSON")

        required = ("device_id", "device_name", "host", "port", "pin", "request_secret_hash")
        if not all(key in data for key in required):
            raise web.HTTPBadRequest(text="Missing pairing fields")
        device_id = str(data["device_id"]).strip()
        if not device_id or len(device_id) > 128 or device_id == self.device_id:
            raise web.HTTPBadRequest(text="Invalid device id")
        device_name = str(data["device_name"]).strip()[:128] or device_id
        host = str(data["host"]).strip()[:255]
        try:
            port = int(data["port"])
        except (TypeError, ValueError):
            raise web.HTTPBadRequest(text="Invalid port")
        if port <= 0 or port > 65535 or not host:
            raise web.HTTPBadRequest(text="Invalid peer address")

        pending = self.pairing.create_request(
            device_id=device_id,
            device_name=device_name,
            host=host,
            port=port,
            pin=str(data["pin"]),
            request_secret_hash=str(data["request_secret_hash"]),
        )
        if pending is None:
            self._record_pair_failure(remote)
            raise web.HTTPForbidden(text="Invalid or expired pairing PIN")
        return web.json_response(
            {
                "request_id": pending.request_id,
                "status": pending.status,
                "expires_at": pending.expires_at,
            },
            status=202,
        )

    async def handle_pair_status(self, request: web.Request) -> web.Response:
        try:
            data = await request.json()
        except Exception:
            raise web.HTTPBadRequest(text="Invalid JSON")
        required = ("request_id", "device_id", "request_secret")
        if not all(key in data for key in required):
            raise web.HTTPBadRequest(text="Missing status fields")
        try:
            pending = self.pairing.status(
                str(data["request_id"]),
                str(data["device_id"]),
                str(data["request_secret"]),
            )
        except PairingError as exc:
            raise web.HTTPForbidden(text=str(exc))
        payload = {
            "request_id": pending.request_id,
            "status": pending.status,
            "expires_at": pending.expires_at,
        }
        if pending.token:
            payload["auth_token"] = pending.token
        return web.json_response(payload)

    # ------------------------------------------------------------------
    # Authenticated peer API
    # ------------------------------------------------------------------
    def _authenticate(self, request: web.Request, scope: Optional[str] = None) -> str:
        device_id = request.headers.get(DEVICE_HEADER, "").strip()
        authorization = request.headers.get("Authorization", "")
        token = ""
        if authorization.startswith(f"{AUTH_SCHEME} "):
            token = authorization[len(AUTH_SCHEME) + 1 :].strip()

        allowed, reason = self.trust.authenticate(device_id, token)
        if not allowed:
            if reason == "pending":
                raise web.HTTPForbidden(text="Device is awaiting local approval")
            raise web.HTTPUnauthorized(
                text="Unknown device or invalid token",
                headers={"WWW-Authenticate": f'{AUTH_SCHEME} realm="pyravue"'},
            )

        # A paired device still has to be granted the specific scope. The
        # permission store's safe defaults allow browse/download so devices
        # paired before this layer existed keep working.
        if (
            scope is not None
            and self.permissions is not None
            and not self.permissions.allowed(device_id, scope)
        ):
            if self.audit is not None:
                self.audit.record(
                    "permissions",
                    "Permission denied",
                    f"{device_id} requested '{scope}' but the owner has disabled it",
                    "warning",
                )
            raise web.HTTPForbidden(text=f"Permission '{scope}' is disabled for this device")
        return device_id

    async def handle_videos(self, request: web.Request) -> web.Response:
        self._authenticate(request, scope="browse")
        videos = await asyncio.to_thread(self.library.public_shareable_videos)
        return web.json_response({"videos": videos})

    async def handle_download(self, request: web.Request) -> web.StreamResponse:
        device_id = self._authenticate(request, scope="download")
        try:
            video_id = int(request.match_info["video_id"])
        except (KeyError, ValueError):
            raise web.HTTPNotFound(text="Video not found")

        # Only catalogued, shareable rows can be served. The peer never
        # supplies a filesystem path.
        video = await asyncio.to_thread(self.library.get_shareable_video, video_id)
        if video is None:
            raise web.HTTPNotFound(text="Video not found")

        path = video["path"]
        if not os.path.isfile(path):
            raise web.HTTPNotFound(text="Video file is unavailable")

        digest = video.get("sha256")
        if not digest:
            digest = await asyncio.to_thread(self.library.ensure_sha256, video_id)
        size = os.path.getsize(path)

        try:
            byte_range = parse_range_header(request.headers.get("Range"), size)
        except RangeError:
            return web.Response(
                status=416,
                headers={
                    "Content-Range": f"bytes */{size}",
                    "Accept-Ranges": "bytes",
                },
            )

        if byte_range is None:
            start, end = 0, max(0, size - 1)
            status = 200
        else:
            start, end = byte_range
            status = 206

        length = 0 if size == 0 else (end - start + 1)
        content_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
        headers = {
            "Accept-Ranges": "bytes",
            "Content-Type": content_type,
            "Content-Length": str(length),
            "X-PYRAVUE-SHA256": digest or "",
            "Content-Disposition": (
                "attachment; filename*=UTF-8''"
                + urllib.parse.quote(safe_filename(os.path.basename(path)))
            ),
        }
        if status == 206:
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"

        response = web.StreamResponse(status=status, headers=headers)
        await response.prepare(request)
        if length == 0:
            await response.write_eof()
            return response

        def read_block(handle, count):
            return handle.read(count)

        with open(path, "rb") as handle:
            handle.seek(start)
            remaining = length
            try:
                while remaining > 0:
                    block = await asyncio.to_thread(
                        read_block, handle, min(DEFAULT_CHUNK_SIZE, remaining)
                    )
                    if not block:
                        break
                    remaining -= len(block)
                    await response.write(block)
            except ConnectionResetError:
                return response
        await response.write_eof()
        if self.audit is not None:
            self.audit.record(
                "transfer",
                "Served shareable file",
                f"{video.get('title') or video_id} · {length} bytes · "
                f"range {start}-{end} to {device_id}",
                "info",
            )
        return response
