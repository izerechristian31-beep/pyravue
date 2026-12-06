"""HTTP client used to pair with, browse, and download from a peer."""

from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any, Callable, Optional

import aiohttp

from ..core.library import fsync_directory, sha256_file
from ..core.transfers import TransferStore
from .errors import (
    AuthError,
    DownloadInterrupted,
    IntegrityError,
    PairingError,
    PyravueNetworkError,
    TransferError,
)
from .models import DownloadResult
from .security import (
    hash_secret,
    host_for_url,
    safe_filename,
    safe_join,
)

CLIENT_TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=120)
DOWNLOAD_CHUNK_SIZE = 256 * 1024


class PeerClient:
    def __init__(
        self,
        host: str,
        port: int,
        *,
        device_id: str,
        device_name: str,
        token: Optional[str] = None,
        peer_device_id: str = "",
        advertise_host: Optional[str] = None,
        advertise_port: Optional[int] = None,
        session: Optional[aiohttp.ClientSession] = None,
    ):
        self.host = host
        self.port = int(port)
        self.device_id = device_id
        self.device_name = device_name
        self.token = token
        self.peer_device_id = peer_device_id
        self.advertise_host = advertise_host or host
        self.advertise_port = advertise_port or int(port)
        self._session = session
        self._owns_session = session is None
        self._base_url = f"http://{host_for_url(host)}:{self.port}"

    @property
    def base_url(self) -> str:
        return self._base_url

    # ------------------------------------------------------------------
    # Transport helpers
    # ------------------------------------------------------------------
    def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=CLIENT_TIMEOUT)
            self._owns_session = True
        return self._session

    async def close(self) -> None:
        if self._owns_session and self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    def _auth_headers(self) -> dict[str, str]:
        headers = {"X-PYRAVUE-Device-Id": self.device_id}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def _perform(
        self,
        method: str,
        path: str,
        *,
        headers: Optional[dict[str, str]] = None,
        json_body: Optional[dict[str, Any]] = None,
    ) -> tuple[int, dict[str, Any]]:
        session = self._get_session()
        try:
            async with session.request(
                method,
                f"{self._base_url}{path}",
                headers=headers,
                json=json_body,
                timeout=CLIENT_TIMEOUT,
            ) as response:
                text = await response.text()
                if text:
                    try:
                        data = json.loads(text)
                        if not isinstance(data, dict):
                            data = {"data": data}
                    except (TypeError, ValueError):
                        data = {"error": text.strip()}
                else:
                    data = {}
                return response.status, data
        except aiohttp.ClientError as exc:
            raise TransferError(f"Could not reach {self.host}:{self.port}: {exc}") from exc

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    async def get_info(self) -> dict[str, Any]:
        status, data = await self._perform("GET", "/api/info")
        if status != 200:
            raise PyravueNetworkError("Peer did not return device information")
        return data

    async def pair_request(self, pin: str, request_secret: str) -> dict[str, Any]:
        payload = {
            "device_id": self.device_id,
            "device_name": self.device_name,
            "host": self.advertise_host,
            "port": int(self.advertise_port),
            "pin": pin,
            "request_secret_hash": hash_secret(request_secret),
        }
        status, data = await self._perform(
            "POST", "/api/pair/request", json_body=payload
        )
        if status in (200, 202):
            return data
        message = data.get("error") or "Pairing request rejected"
        if status == 429:
            raise PairingError("Too many pairing attempts; wait a minute")
        if status in (400, 403):
            raise PairingError(message)
        raise PyravueNetworkError(f"Unexpected pairing response ({status}): {message}")

    async def pair_status(self, request_id: str, request_secret: str) -> dict[str, Any]:
        payload = {
            "request_id": request_id,
            "device_id": self.device_id,
            "request_secret": request_secret,
        }
        status, data = await self._perform(
            "POST", "/api/pair/status", json_body=payload
        )
        if status == 200:
            return data
        if status in (400, 403):
            raise PairingError(data.get("error") or "Pairing status rejected")
        raise PyravueNetworkError(f"Unexpected pairing status response ({status})")

    async def list_videos(self) -> list[dict[str, Any]]:
        status, data = await self._perform(
            "GET", "/api/videos", headers=self._auth_headers()
        )
        if status in (401, 403):
            raise AuthError(data.get("error") or "Peer rejected this device")
        if status != 200:
            raise PyravueNetworkError(f"Video listing failed ({status})")
        videos = data.get("videos")
        if not isinstance(videos, list):
            raise PyravueNetworkError("Malformed video listing")
        return [video for video in videos if isinstance(video, dict)]

    async def download_video(
        self,
        video: dict[str, Any],
        download_dir: str,
        *,
        transfers: Optional[TransferStore] = None,
        stop_event: Optional[asyncio.Event] = None,
        on_progress: Optional[Callable[[int, int], None]] = None,
        on_transfer_created: Optional[Callable[[int], None]] = None,
        chunk_size: int = DOWNLOAD_CHUNK_SIZE,
    ) -> DownloadResult:
        """Download a peer video with HTTP Range resume and SHA-256 checks.

        If ``stop_event`` becomes set, the current transfer is paused cleanly
        with a durable ``.part`` file and ``DownloadInterrupted`` is raised.
        Calling the method again resumes with ``Range: bytes=N-``.
        """

        try:
            video_id = int(video["id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise TransferError("Video metadata is missing a valid id") from exc
        expected_sha = str(video.get("sha256") or "").lower()
        if not expected_sha:
            raise TransferError("Peer did not advertise a SHA-256 for this video")

        raw_name = video.get("filename") or video.get("title") or f"video-{video_id}.bin"
        filename = safe_filename(str(raw_name), fallback=f"video-{video_id}.bin")
        os.makedirs(download_dir, exist_ok=True)
        final_path = safe_join(download_dir, filename)
        part_path = safe_join(download_dir, filename + ".part")

        expected_total = int(video.get("size_bytes") or 0)
        existing = os.path.getsize(part_path) if os.path.isfile(part_path) else 0
        if expected_total and existing > expected_total:
            os.remove(part_path)
            existing = 0

        transfer_id = 0
        if transfers is not None:
            transfer_id = transfers.create(
                peer_device_id=self.peer_device_id,
                video_id=video_id,
                filename=filename,
                expected_sha256=expected_sha,
                total_bytes=expected_total,
                status="downloading",
                local_path=final_path,
                part_path=part_path,
            )
            if on_transfer_created is not None:
                on_transfer_created(transfer_id)

        headers = self._auth_headers()
        if existing > 0:
            headers["Range"] = f"bytes={existing}-"

        downloaded = existing
        resumed = existing > 0
        last_db_update = 0.0

        def update(**fields: Any) -> None:
            if transfers is not None and transfer_id:
                transfers.update(transfer_id, **fields)

        session = self._get_session()
        url = f"{self._base_url}/api/videos/{video_id}/download"
        try:
            async with session.get(
                url, headers=headers, timeout=CLIENT_TIMEOUT
            ) as response:
                if response.status in (401, 403):
                    message = (await response.text()).strip() or "Peer rejected this device"
                    update(status="failed", error_message=message)
                    raise AuthError(message)
                if response.status == 404:
                    message = (await response.text()).strip() or "Video not found"
                    update(status="failed", error_message=message)
                    raise TransferError(message)
                if response.status == 416:
                    # The retained part may already equal the full file.
                    if expected_total and existing >= expected_total:
                        mode = "ab"
                        resumed = True
                        status = 416
                    else:
                        message = "Server rejected the resume range"
                        update(status="failed", error_message=message)
                        raise TransferError(message)
                else:
                    status = response.status
                    mode = "wb"

                if status == 206:
                    content_range = response.headers.get("Content-Range", "")
                    try:
                        range_start = int(
                            content_range.split(" ", 1)[1].split("-", 1)[0]
                        )
                    except (IndexError, ValueError) as exc:
                        update(status="failed", error_message="Malformed Content-Range")
                        raise TransferError("Malformed Content-Range from peer") from exc
                    if range_start != existing:
                        update(status="failed", error_message="Unexpected resume offset")
                        raise TransferError("Peer resumed at an unexpected offset")
                    mode = "ab"
                    resumed = True
                elif status in (200, 416):
                    if status == 200 and existing > 0:
                        # Server ignored Range: restart from byte zero.
                        existing = 0
                        downloaded = 0
                        resumed = False
                        mode = "wb"
                else:
                    message = (await response.text()).strip() or f"HTTP {status}"
                    update(status="failed", error_message=message)
                    raise TransferError(f"Download failed: {message}")

                if not expected_total:
                    content_length = response.headers.get("Content-Length")
                    if content_length and content_length.isdigit():
                        expected_total = existing + int(content_length)

                with open(part_path, mode) as handle:
                    async for block in response.content.iter_chunked(chunk_size):
                        if not block:
                            continue
                        handle.write(block)
                        downloaded += len(block)
                        if on_progress is not None:
                            on_progress(downloaded, expected_total)
                        now = time.monotonic()
                        if transfers is not None and now - last_db_update > 0.5:
                            last_db_update = now
                            update(
                                status="downloading",
                                downloaded_bytes=downloaded,
                                total_bytes=expected_total or downloaded,
                            )
                        if stop_event is not None and stop_event.is_set():
                            handle.flush()
                            os.fsync(handle.fileno())
                            update(
                                status="interrupted",
                                downloaded_bytes=downloaded,
                                error_message="Paused by user",
                            )
                            raise DownloadInterrupted(
                                transfer_id, part_path, downloaded
                            )
                    handle.flush()
                    os.fsync(handle.fileno())
        except (AuthError, DownloadInterrupted, TransferError):
            raise
        except aiohttp.ClientError as exc:
            # Make the partial bytes durable before reporting resumability.
            try:
                if os.path.isfile(part_path):
                    with open(part_path, "ab") as handle:
                        os.fsync(handle.fileno())
            except OSError:
                pass
            update(
                status="interrupted",
                downloaded_bytes=downloaded,
                error_message=f"Connection interrupted: {exc}",
            )
            raise TransferError(
                f"Connection interrupted at {downloaded} bytes; resume is available"
            ) from exc
        except OSError as exc:
            update(status="failed", error_message=str(exc))
            raise TransferError(f"Local file error: {exc}") from exc

        actual_size = os.path.getsize(part_path)
        if expected_total and actual_size != expected_total:
            update(
                status="interrupted",
                downloaded_bytes=actual_size,
                error_message=(
                    f"Incomplete transfer: {actual_size} of {expected_total} bytes"
                ),
            )
            raise TransferError(
                f"Incomplete transfer ({actual_size}/{expected_total} bytes); resume is available"
            )

        update(status="verifying", downloaded_bytes=actual_size)
        try:
            actual_sha = await asyncio.to_thread(sha256_file, part_path)
        except OSError as exc:
            update(status="failed", error_message=str(exc))
            raise TransferError(f"Could not hash downloaded file: {exc}") from exc

        if actual_sha.lower() != expected_sha:
            quarantine = self._quarantine(part_path)
            message = "SHA-256 mismatch after transfer"
            if quarantine:
                message += f"; partial retained at {quarantine}"
            update(status="integrity_failed", error_message=message)
            raise IntegrityError(message)

        try:
            os.replace(part_path, final_path)
            fsync_directory(download_dir)
        except OSError as exc:
            update(status="failed", error_message=str(exc))
            raise TransferError(f"Could not finalize download: {exc}") from exc

        update(
            status="completed",
            downloaded_bytes=actual_size,
            total_bytes=actual_size,
            local_path=final_path,
            error_message=None,
        )
        return DownloadResult(
            transfer_id=transfer_id,
            path=final_path,
            sha256=actual_sha,
            bytes_downloaded=actual_size,
            resumed=resumed,
        )

    @staticmethod
    def _quarantine(part_path: str) -> Optional[str]:
        if not os.path.isfile(part_path):
            return None
        directory = os.path.dirname(part_path)
        quarantine = os.path.join(
            directory,
            f"{os.path.basename(part_path)}.corrupt-{int(time.time() * 1000)}",
        )
        try:
            os.replace(part_path, quarantine)
            return quarantine
        except OSError:
            try:
                os.remove(part_path)
            except OSError:
                return None
            return None
