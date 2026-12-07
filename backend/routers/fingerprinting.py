import hashlib
import json
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from models import AuthUser, DeviceFingerprint, StorageDevice
from schemas import (
    DeviceMetadataProfileRead,
    DeviceMetadataProfileRequest,
    DeviceFingerprintPredictRequest,
    DeviceFingerprintRead,
    FingerprintHistoryResponse,
)
from services.fingerprint_service import predict_device_fingerprint
from services.auth import require_roles

router = APIRouter(prefix="/fingerprinting", tags=["fingerprinting"])


@router.post("/metadata-profile", response_model=DeviceMetadataProfileRead)
def create_metadata_profile(
    payload: DeviceMetadataProfileRequest,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator")),
):
    """Hashes the latest live inventory metadata; it does not inspect media contents."""
    device_id = payload.device_id.strip()
    device = db.query(StorageDevice).filter(StorageDevice.device_id == device_id).first()
    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Storage device '{device_id}' was not found. Scan live devices first.",
        )
    if device.discovery_source not in {"windows_powershell", "lsblk", "client_local_agent"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Metadata profiles require a device from a live operating-system scan; mock records are not accepted.",
        )
    if device.scanned_at is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The live device record has no scan timestamp. Scan devices again before creating a profile.",
        )

    attributes = {
        "device_id": device.device_id,
        "device_node": device.name,
        "model": device.model,
        "manufacturer": device.manufacturer,
        "device_type": device.device_type,
        "capacity": device.capacity,
        "interface": device.interface,
        "filesystem": device.filesystem,
        "mount_point": device.mount_point,
        "read_only": device.read_only,
        "health_info": device.health_info,
        "serial_number": (
            device.serial_number
            if device.discovery_source != "client_local_agent"
            else "Unknown"
        ),
        "discovery_source": device.discovery_source,
        "captured_at": device.scanned_at.isoformat(),
    }
    canonical_record = json.dumps(
        {"profile_type": "live_device_metadata", "attributes": attributes},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")

    limitations = [
        "The digest covers normalized inventory metadata only; it is not a hash of storage-media contents.",
        "Operating-system metadata can be incomplete or altered and does not prove device authenticity.",
        (
            f"Values reflect the last client-local registration at {device.scanned_at.isoformat()}."
            if device.discovery_source == "client_local_agent"
            else f"Values reflect the last live scan at {device.scanned_at.isoformat()}."
        ),
    ]
    if device.discovery_source == "client_local_agent":
        limitations.append(
            "This device record was reported by the user's local scanner and was not independently verified by the hosted API."
        )

    return {
        "profile_type": "live_device_metadata",
        "device_id": device.device_id,
        "metadata_sha256": hashlib.sha256(canonical_record).hexdigest(),
        "hash_scope": "normalized_inventory_metadata",
        "captured_at": device.scanned_at,
        "generated_at": datetime.now(timezone.utc),
        "attributes": attributes,
        "limitations": limitations,
    }


@router.post("/predict", response_model=DeviceFingerprintRead)
def predict_fingerprint(
    payload: DeviceFingerprintPredictRequest,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator")),
):
    """Legacy experimental classifier; predictions are not validated forensic conclusions."""
    device_id_str = payload.device_id.strip()

    device = None
    if device_id_str.isdigit():
        device = db.query(StorageDevice).filter(StorageDevice.id == int(device_id_str)).first()
    if not device:
        device = db.query(StorageDevice).filter(StorageDevice.device_id == device_id_str).first()

    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Storage device with ID '{device_id_str}' was not found. Please scan devices in Module 1 first.",
        )

    dev_dict = {
        "device_id": device.device_id,
        "name": device.name,
        "model": device.model,
        "manufacturer": device.manufacturer,
        "device_type": device.device_type,
        "capacity": device.capacity,
        "interface": device.interface,
        "filesystem": device.filesystem,
        "read_only": device.read_only,
        "health_info": device.health_info,
        "raw_metadata": device.raw_metadata,
        "metadata_completeness": device.metadata_completeness,
    }

    ml_result = predict_device_fingerprint(dev_dict)

    fingerprint_record = DeviceFingerprint(
        device_id=device.device_id,
        device_name=f"{device.name} ({device.model})" if device.model != "Unknown" else device.name,
        predicted_category=ml_result["predicted_category"],
        confidence=ml_result["confidence"],
        model_version=ml_result["model_version"],
        is_simulated_data=ml_result["is_simulated_data"],
        uncertainty_warning=ml_result["uncertainty_warning"],
        input_attributes=ml_result["input_attributes"],
        feature_importance=ml_result["feature_importance"],
        recognition_status=ml_result.get("recognition_status", "RECOGNIZED"),
        metadata_completeness=ml_result.get("metadata_completeness", 1.0),
        calibrated=ml_result.get("calibrated", True),
        probabilities_json=ml_result.get("probabilities_json"),
    )

    db.add(fingerprint_record)
    db.commit()
    db.refresh(fingerprint_record)

    return fingerprint_record


@router.get("/history", response_model=FingerprintHistoryResponse)
def get_fingerprint_history(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator", "approver", "auditor")),
):
    """Retrieves all historical AI device fingerprint predictions from database."""
    history = db.query(DeviceFingerprint).order_by(DeviceFingerprint.id.desc()).all()
    return FingerprintHistoryResponse(
        count=len(history),
        history=[DeviceFingerprintRead.model_validate(h) for h in history],
    )


@router.get("/{device_id}", response_model=List[DeviceFingerprintRead])
def get_device_fingerprints(
    device_id: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator", "approver", "auditor")),
):
    """Retrieves all fingerprint prediction records for a specific device."""
    target_id = device_id.strip()

    records = (
        db.query(DeviceFingerprint)
        .filter(DeviceFingerprint.device_id == target_id)
        .order_by(DeviceFingerprint.id.desc())
        .all()
    )

    if not records and target_id.isdigit():
        dev = db.query(StorageDevice).filter(StorageDevice.id == int(target_id)).first()
        if dev:
            records = (
                db.query(DeviceFingerprint)
                .filter(DeviceFingerprint.device_id == dev.device_id)
                .order_by(DeviceFingerprint.id.desc())
                .all()
            )

    return records
