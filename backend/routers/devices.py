import platform
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from models import StorageDevice
from schemas import (
    StorageDeviceRead,
    StorageDeviceScanRequest,
    StorageDeviceScanResponse,
)
from services.device_scanner import (
    get_mock_devices,
    is_linux_supported,
    scan_system_devices,
)

router = APIRouter(prefix="/devices", tags=["devices"])


@router.get("", response_model=List[StorageDeviceRead])
def list_devices(db: Session = Depends(get_db)):
    """Retrieves all previously scanned storage device records from database."""
    return db.query(StorageDevice).order_by(StorageDevice.id.desc()).all()


@router.post("/scan", response_model=StorageDeviceScanResponse)
def scan_devices(
    payload: StorageDeviceScanRequest = StorageDeviceScanRequest(),
    db: Session = Depends(get_db),
):
    """
    Triggers read-only storage device identification scan.
    Stores device metadata in database and returns detected records.
    """
    force_mock = payload.use_mock if payload else False
    current_os = platform.system()
    native_supported = is_linux_supported()

    if force_mock or not native_supported:
        detected_list = get_mock_devices()
        platform_supported = False
        scan_msg = (
            "Scan executed using mock hardware mode (requested or unsupported host OS)."
            if force_mock
            else f"Native utility (lsblk) not available on platform '{current_os}'. Operating in mock hardware mode."
        )
    else:
        detected_list, platform_supported, scan_msg = scan_system_devices()
        if not detected_list and not platform_supported:
            detected_list = get_mock_devices()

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


@router.get("/{device_id}", response_model=StorageDeviceRead)
def get_device(device_id: str, db: Session = Depends(get_db)):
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
