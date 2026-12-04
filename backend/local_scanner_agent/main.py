import asyncio
import hashlib
import hmac
import json
import logging
import os
import platform
import queue
import re
import secrets
import stat
import threading
from typing import Any, Callable

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from services.device_scanner import scan_system_devices


LOGGER = logging.getLogger("local_scanner_agent")
PAIRING_TOKEN = secrets.token_urlsafe(32)
HASH_CHUNK_BYTES = 1024 * 1024
PROGRESS_INTERVAL_BYTES = 16 * 1024 * 1024
SCAN_LOCK = threading.Lock()
END_OF_STREAM = object()

DEFAULT_ORIGINS = (
    "https://avs-v2.vercel.app,"
    "http://localhost:5173,"
    "http://127.0.0.1:5173,"
    "http://localhost:4173,"
    "http://127.0.0.1:4173"
)
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ASVRF_LOCAL_SCANNER_ORIGINS", DEFAULT_ORIGINS).split(",")
    if origin.strip()
]

app = FastAPI(
    title="ASVRF Local USB Scanner",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)


def require_pairing_token(authorization: str | None = Header(default=None)) -> None:
    expected_header = f"Bearer {PAIRING_TOKEN}"
    if not authorization or not hmac.compare_digest(authorization, expected_header):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Local scanner pairing token is invalid.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def is_usb_device(device: dict[str, Any]) -> bool:
    interface = str(device.get("interface") or "").casefold()
    device_type = str(device.get("device_type") or "").casefold()
    return interface == "usb" or "usb" in device_type


def _raw_metadata(device: dict[str, Any]) -> dict[str, Any]:
    try:
        value = json.loads(str(device.get("raw_metadata") or "{}"))
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _linux_mount_points(node: dict[str, Any]) -> list[str]:
    points: list[str] = []
    for key in ("mountpoint", "mountpoints"):
        value = node.get(key)
        values = value if isinstance(value, list) else [value]
        points.extend(
            point.strip()
            for point in values
            if isinstance(point, str)
            and point.strip()
            and point.strip().casefold() not in {"unmounted", "none"}
        )
    for child in node.get("children") or []:
        if isinstance(child, dict):
            points.extend(_linux_mount_points(child))
    return points


def get_device_mount_points(device: dict[str, Any]) -> list[str]:
    metadata = _raw_metadata(device)
    if platform.system() == "Windows":
        raw_points = metadata.get("DriveLetters") or []
        if isinstance(raw_points, str):
            raw_points = [raw_points]
        points = []
        for value in raw_points:
            match = re.fullmatch(r"\s*([A-Za-z]):\\?\s*", str(value))
            if match:
                points.append(f"{match.group(1).upper()}:\\")
    else:
        points = _linux_mount_points(metadata)

    if not points:
        fallback = str(device.get("mount_point") or "").strip()
        if fallback.casefold() not in {"", "unmounted", "none"}:
            points = [fallback]

    normalized: list[str] = []
    seen: set[str] = set()
    for point in points:
        if platform.system() == "Windows":
            match = re.fullmatch(r"\s*([A-Za-z]):\\?\s*", point)
            if not match:
                continue
            candidate = f"{match.group(1).upper()}:\\"
        else:
            if not os.path.isabs(point):
                continue
            candidate = os.path.normpath(point)
        key = os.path.normcase(candidate)
        if key not in seen and os.path.isdir(candidate):
            seen.add(key)
            normalized.append(candidate)
    return normalized


def _is_reparse_point(info: os.stat_result) -> bool:
    if os.name == "nt":
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        attributes = getattr(info, "st_file_attributes", 0)
        return bool(attributes & reparse_flag)
    return stat.S_ISLNK(info.st_mode)


def _is_inside(root: str, candidate: str) -> bool:
    try:
        return os.path.commonpath(
            [os.path.normcase(root), os.path.normcase(candidate)]
        ) == os.path.normcase(root)
    except ValueError:
        return False


def hash_mount_points(
    mount_points: list[str],
    cancelled: threading.Event,
    emit: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    summary = {
        "files_hashed": 0,
        "bytes_hashed": 0,
        "skipped_entries": 0,
        "cancelled": False,
    }
    visited_files: set[str] = set()
    last_progress_bytes = 0

    for volume_index, mount_point in enumerate(mount_points, start=1):
        if cancelled.is_set():
            summary["cancelled"] = True
            return summary

        root = os.path.realpath(mount_point)
        try:
            root_info = os.stat(root)
        except OSError:
            summary["skipped_entries"] += 1
            continue
        if not os.path.isdir(root):
            summary["skipped_entries"] += 1
            continue

        def record_walk_error(_: OSError) -> None:
            summary["skipped_entries"] += 1

        for current_root, directories, filenames in os.walk(
            root,
            topdown=True,
            followlinks=False,
            onerror=record_walk_error,
        ):
            if cancelled.is_set():
                summary["cancelled"] = True
                return summary

            safe_directories = []
            for directory in directories:
                directory_path = os.path.join(current_root, directory)
                try:
                    info = os.stat(directory_path, follow_symlinks=False)
                    resolved = os.path.realpath(directory_path)
                except OSError:
                    summary["skipped_entries"] += 1
                    continue
                if (
                    _is_reparse_point(info)
                    or info.st_dev != root_info.st_dev
                    or not _is_inside(root, resolved)
                ):
                    summary["skipped_entries"] += 1
                    continue
                safe_directories.append(directory)
            directories[:] = safe_directories

            for filename in filenames:
                if cancelled.is_set():
                    summary["cancelled"] = True
                    return summary

                file_path = os.path.join(current_root, filename)
                try:
                    info = os.stat(file_path, follow_symlinks=False)
                    resolved = os.path.realpath(file_path)
                    if (
                        _is_reparse_point(info)
                        or not stat.S_ISREG(info.st_mode)
                        or info.st_dev != root_info.st_dev
                        or not _is_inside(root, resolved)
                    ):
                        summary["skipped_entries"] += 1
                        continue
                    file_key = os.path.normcase(resolved)
                    if file_key in visited_files:
                        continue
                    visited_files.add(file_key)

                    hasher = hashlib.sha256()
                    file_bytes_hashed = 0
                    with open(file_path, "rb") as file_handle:
                        before = os.fstat(file_handle.fileno())
                        while True:
                            if cancelled.is_set():
                                summary["cancelled"] = True
                                return summary
                            chunk = file_handle.read(HASH_CHUNK_BYTES)
                            if not chunk:
                                break
                            hasher.update(chunk)
                            file_bytes_hashed += len(chunk)
                            summary["bytes_hashed"] += len(chunk)
                            if summary["bytes_hashed"] - last_progress_bytes >= PROGRESS_INTERVAL_BYTES:
                                emit({
                                    "type": "progress",
                                    "files_hashed": summary["files_hashed"],
                                    "bytes_hashed": summary["bytes_hashed"],
                                    "current_file": os.path.relpath(file_path, root).replace(os.sep, "/"),
                                })
                                last_progress_bytes = summary["bytes_hashed"]
                        after = os.fstat(file_handle.fileno())

                    if (
                        before.st_size != after.st_size
                        or before.st_mtime_ns != after.st_mtime_ns
                        or file_bytes_hashed != before.st_size
                    ):
                        summary["skipped_entries"] += 1
                        emit({"type": "warning", "message": "A file changed during hashing and was skipped."})
                        continue

                    relative_path = os.path.relpath(file_path, root).replace(os.sep, "/")
                    displayed_path = (
                        relative_path
                        if len(mount_points) == 1
                        else f"Volume {volume_index}/{relative_path}"
                    )
                    summary["files_hashed"] += 1
                    emit({
                        "type": "file",
                        "path": displayed_path,
                        "size_bytes": after.st_size,
                        "last_modified": after.st_mtime,
                        "sha256": hasher.hexdigest(),
                        "files_hashed": summary["files_hashed"],
                        "bytes_hashed": summary["bytes_hashed"],
                    })
                    last_progress_bytes = summary["bytes_hashed"]
                except OSError:
                    summary["skipped_entries"] += 1

    return summary


def _public_device(device: dict[str, Any]) -> dict[str, Any]:
    mount_points = get_device_mount_points(device)
    return {
        "device_id": str(device.get("device_id") or ""),
        "name": str(device.get("name") or ""),
        "model": str(device.get("model") or "Unknown"),
        "manufacturer": str(device.get("manufacturer") or "Unknown"),
        "device_type": str(device.get("device_type") or "unknown"),
        "capacity": str(device.get("capacity") or "Unknown"),
        "interface": str(device.get("interface") or "unknown"),
        "filesystem": str(device.get("filesystem") or "unknown"),
        "mount_points": mount_points,
        "read_only": bool(device.get("read_only", False)),
        "status": str(device.get("status") or "unknown"),
    }


def _scan_usb_devices() -> list[dict[str, Any]]:
    devices, supported, message = scan_system_devices()
    if not supported:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=message,
        )
    return [_public_device(device) for device in devices if is_usb_device(device)]


@app.get("/v1/health", dependencies=[Depends(require_pairing_token)])
def health() -> dict[str, str]:
    return {"status": "ok", "platform": platform.system()}


@app.get("/v1/devices", dependencies=[Depends(require_pairing_token)])
def list_usb_devices() -> dict[str, Any]:
    return {
        "platform": platform.system(),
        "devices": _scan_usb_devices(),
    }


@app.post("/v1/devices/{device_id}/hash", dependencies=[Depends(require_pairing_token)])
def hash_usb_device(device_id: str) -> StreamingResponse:
    if not SCAN_LOCK.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A local USB scan is already running.",
        )

    try:
        device = next(
            (
                item
                for item in _scan_usb_devices()
                if item["device_id"] == device_id
            ),
            None,
        )
        if device is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The selected USB device is no longer connected. Refresh the device list.",
            )
        if not device["mount_points"]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The selected USB device has no readable mounted volume.",
            )
    except Exception:
        SCAN_LOCK.release()
        raise

    event_queue: queue.Queue[Any] = queue.Queue()
    cancelled = threading.Event()

    def worker() -> None:
        try:
            event_queue.put({"type": "started", "device_id": device_id})
            summary = hash_mount_points(
                device["mount_points"],
                cancelled,
                event_queue.put,
            )
            event_queue.put({"type": "complete", "summary": summary})
        except Exception:
            LOGGER.exception("Local USB hashing failed.")
            event_queue.put({
                "type": "error",
                "message": "The local USB scan failed. Check that the selected drive is mounted and readable.",
            })
        finally:
            SCAN_LOCK.release()
            event_queue.put(END_OF_STREAM)

    threading.Thread(target=worker, daemon=True).start()

    async def stream_events():
        try:
            while True:
                try:
                    event = await asyncio.to_thread(event_queue.get, True, 1)
                except queue.Empty:
                    continue
                if event is END_OF_STREAM:
                    break
                yield json.dumps(event, ensure_ascii=False) + "\n"
        finally:
            cancelled.set()

    return StreamingResponse(
        stream_events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store"},
    )


if __name__ == "__main__":
    import uvicorn

    print("ASVRF local USB scanner is bound to 127.0.0.1:8765.")
    print(f"Pairing token: {PAIRING_TOKEN}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False)
