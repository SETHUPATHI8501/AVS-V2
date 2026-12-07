import hashlib
import json
import os
import platform
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from models import AuthUser, StorageDevice
from schemas import (
    StorageDeviceRead,
    StorageDeviceScanRequest,
    StorageDeviceScanResponse,
    LocalStorageDeviceRegistration,
)
from services.device_scanner import (
    compute_metadata_completeness,
    get_mock_devices,
    scan_system_devices,
)
from services.auth import require_roles
from services.sanitizer_agent_client import (
    SanitizerAgentError,
    is_agent_configured,
    scan_host_devices,
)

router = APIRouter(prefix="/devices", tags=["devices"])


@router.get("", response_model=List[StorageDeviceRead])
def list_devices(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator", "approver", "auditor")),
):
    """Retrieves all previously scanned storage device records from database."""
    return db.query(StorageDevice).order_by(StorageDevice.id.desc()).all()


@router.get("/physical-sanitization/status")
def physical_sanitization_status(
    _: AuthUser = Depends(require_roles("admin", "operator")),
):
    enabled = os.getenv("ASVRF_ALLOW_PHYSICAL_SANITIZATION", "").casefold() == "true"
    agent_configured = is_agent_configured()
    return {
        "enabled": enabled and agent_configured,
        "agent_configured": agent_configured,
        "message": (
            "Physical sanitization is available only for host-verified, supported devices."
            if enabled and agent_configured
            else "Physical sanitization is disabled or its authenticated HTTPS host agent is not configured."
        ),
    }


@router.post("/scan", response_model=StorageDeviceScanResponse)
def scan_devices(
    payload: StorageDeviceScanRequest = StorageDeviceScanRequest(),
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator")),
):
    """
    Triggers read-only storage device identification scan.
    Stores device metadata in database and returns detected records.
    """
    force_mock = payload.use_mock if payload else False
    current_os = platform.system()

    agent_configured = is_agent_configured()
    if force_mock:
        detected_list = get_mock_devices()
        platform_supported = False
        scan_msg = "Scan executed using mock hardware mode (explicitly requested)."
    elif agent_configured:
        try:
            agent_result = scan_host_devices()
        except SanitizerAgentError as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Host device scan failed: {error}",
            ) from error
        detected_list = agent_result.get("devices")
        if not isinstance(detected_list, list):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Host sanitizer agent returned an invalid device list.",
            )
        current_os = str(agent_result.get("platform") or "Unknown")
        platform_supported = True
        scan_msg = str(agent_result.get("message") or "Scanned devices through the host sanitizer agent.")
    else:
        detected_list, platform_supported, scan_msg = scan_system_devices()

    saved_devices: List[StorageDevice] = []

    for dev_data in detected_list:
        existing = (
            db.query(StorageDevice)
            .filter(StorageDevice.device_id == dev_data["device_id"])
            .first()
        )
        if existing:
            for key, val in dev_data.items():
                setattr(existing, key, val)
            saved_devices.append(existing)
        else:
            new_dev = StorageDevice(**dev_data)
            db.add(new_dev)
            saved_devices.append(new_dev)

    db.commit()
    for dev in saved_devices:
        db.refresh(dev)

    return StorageDeviceScanResponse(
        status="success",
        count=len(saved_devices),
        platform_supported=platform_supported,
        platform_name=current_os,
        message=scan_msg,
        devices=[StorageDeviceRead.model_validate(dev) for dev in saved_devices],
    )


@router.post("/register-local", response_model=StorageDeviceRead)
def register_local_device(
    payload: LocalStorageDeviceRegistration,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator")),
):
    """Stores a client-reported USB inventory record without trusting it for physical operations."""
    if (
        payload.interface.strip().casefold() != "usb"
        and "usb" not in payload.device_type.casefold()
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Only USB storage devices can be registered from a local scanner.",
        )

    client_instance_hash = hashlib.sha256(
        str(payload.client_instance_id).encode("ascii")
    ).hexdigest()
    device_id = "LOCAL-" + hashlib.sha256(
        f"{payload.client_instance_id}:{payload.local_device_id}".encode("ascii")
    ).hexdigest()[:32].upper()
    existing = (
        db.query(StorageDevice)
        .filter(StorageDevice.device_id == device_id)
        .first()
    )
    if existing and existing.discovery_source != "client_local_agent":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The generated local device identifier conflicts with a host-scanned device record.",
        )

    device_values = {
        "device_id": device_id,
        "name": "Client-reported USB storage device",
        "model": payload.model.strip() or "Unknown",
        "manufacturer": payload.manufacturer.strip() or "Unknown",
        "device_type": payload.device_type.strip() or "unknown",
        "capacity": payload.capacity.strip() or "Unknown",
        "interface": "USB",
        "filesystem": payload.filesystem.strip() or "unknown",
        "mount_point": "Client-local; not accessible to the hosted API",
        "read_only": payload.read_only,
        "health_info": "Client-reported; not independently verified by the hosted API",
        "raw_metadata": json.dumps({
            "source": "client_local_agent",
            "client_instance_id_sha256": client_instance_hash,
        }),
        "status": "client_reported",
        "serial_number": "Unknown",
        "discovery_source": "client_local_agent",
        "capabilities_json": json.dumps({
            "supports_nvme_sanitize": False,
            "supports_crypto_erase": False,
            "supports_ata_secure_erase": False,
            "supports_overwrite": False,
            "write_blocked": payload.read_only,
            "removable": True,
            "smart_failed": False,
            "wear_leveling_present": True,
            "client_reported": True,
        }),
    }
    device_values["metadata_completeness"] = compute_metadata_completeness(device_values)

    if existing:
        for key, value in device_values.items():
            setattr(existing, key, value)
        device = existing
    else:
        device = StorageDevice(**device_values)
        db.add(device)

    db.commit()
    db.refresh(device)
    return device


@router.get("/{device_id}", response_model=StorageDeviceRead)
def get_device(
    device_id: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator", "approver", "auditor")),
):
    """Retrieves detailed information for a single device by its unique ID or DB primary key."""
    device = None

    if device_id.isdigit():
        device = db.query(StorageDevice).filter(StorageDevice.id == int(device_id)).first()

    if not device:
        device = db.query(StorageDevice).filter(StorageDevice.device_id == device_id).first()

    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Storage device with ID '{device_id}' was not found.",
        )

    return device
