import hmac
import os
import platform
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from services.device_scanner import scan_system_devices
from services.physical_sanitization import (
    run_linux_physical_sanitization,
    run_windows_hdd_clear,
)

app = FastAPI(title="ASVRF Host Sanitizer Agent", docs_url=None, redoc_url=None, openapi_url=None)


class PhysicalEraseRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=64)
    device_node: str = Field(min_length=1, max_length=256)
    serial_number: str = Field(min_length=1, max_length=256)
    recommended_action: str = Field(min_length=1, max_length=32)
    recommended_method: str = Field(min_length=1, max_length=512)
    capability_compatible: bool
    operator: str = Field(min_length=1, max_length=120)
    approver: str = Field(min_length=1, max_length=120)
    erase_confirmation: str = Field(min_length=1, max_length=96)
    acknowledge_data_loss: bool


def require_agent_token(authorization: str | None = Header(default=None)) -> None:
    expected = os.getenv("ASVRF_SANITIZER_AGENT_TOKEN", "")
    if len(expected) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Host sanitizer agent authentication is not configured.",
        )
    supplied = authorization or ""
    expected_header = f"Bearer {expected}"
    if not hmac.compare_digest(supplied, expected_header):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Host sanitizer agent authentication failed.",
            headers={"WWW-Authenticate": "Bearer"},
        )


@app.get("/v1/health", dependencies=[Depends(require_agent_token)])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/scan", dependencies=[Depends(require_agent_token)])
def scan_devices() -> dict[str, Any]:
    devices, supported, message = scan_system_devices()
    if not supported:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=message,
        )
    return {"platform": platform.system(), "message": message, "devices": devices}


@app.post("/v1/erase", dependencies=[Depends(require_agent_token)])
def erase_device(payload: PhysicalEraseRequest) -> dict[str, Any]:
    devices, supported, message = scan_system_devices()
    if not supported:
        return {
            "allowed": False,
            "error_code": "FRESH_SCAN_FAILED",
            "reason": message,
            "result": None,
        }

    device = next(
        (
            item
            for item in devices
            if item.get("device_id") == payload.device_id
            and item.get("name") == payload.device_node
            and str(item.get("serial_number") or "").strip() == payload.serial_number.strip()
        ),
        None,
    )
    if device is None:
        return {
            "allowed": False,
            "error_code": "LIVE_TARGET_MISMATCH",
            "reason": "The live device ID, node, or serial number no longer matches the approved target.",
            "result": None,
        }

    policy = {
        "recommended_action": payload.recommended_action,
        "recommended_method": payload.recommended_method,
        "capability_compatible": payload.capability_compatible,
    }
    if platform.system() == "Windows":
        result, error_code, reason = run_windows_hdd_clear(
            device=device,
            policy=policy,
            operator=payload.operator,
            approver=payload.approver,
            confirmed_serial=payload.serial_number,
            erase_confirmation=payload.erase_confirmation,
            acknowledge_data_loss=payload.acknowledge_data_loss,
        )
    elif platform.system() == "Linux":
        result, error_code, reason = run_linux_physical_sanitization(
            device=device,
            policy=policy,
            operator=payload.operator,
            approver=payload.approver,
            confirmed_serial=payload.serial_number,
            erase_confirmation=payload.erase_confirmation,
            acknowledge_data_loss=payload.acknowledge_data_loss,
        )
    else:
        result, error_code, reason = (
            None,
            "HOST_OS_UNSUPPORTED",
            "Physical sanitization is supported only by the Windows and Linux host agents.",
        )

    if result is not None:
        result.setdefault(
            "tool_name",
            "Microsoft DiskPart" if platform.system() == "Windows" else "Linux block-device utilities",
        )
        result.setdefault("tool_version", "Host OS utilities; version not independently recorded")

    return {
        "allowed": result is not None,
        "error_code": error_code,
        "reason": reason,
        "result": result,
    }


def _is_elevated() -> bool:
    if platform.system() == "Windows":
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except (AttributeError, OSError):
            return False
    return hasattr(os, "geteuid") and os.geteuid() == 0


def _set_safe_system_path() -> None:
    if platform.system() == "Windows":
        system_root = os.environ.get("SystemRoot", r"C:\Windows")
        os.environ["PATH"] = os.pathsep.join(
            [
                os.path.join(system_root, "System32"),
                system_root,
                os.path.join(system_root, "System32", "WindowsPowerShell", "v1.0"),
            ]
        )
    else:
        os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"


def main() -> None:
    import uvicorn

    token = os.getenv("ASVRF_SANITIZER_AGENT_TOKEN", "")
    cert_file = os.getenv("ASVRF_SANITIZER_AGENT_CERT_FILE", "")
    key_file = os.getenv("ASVRF_SANITIZER_AGENT_KEY_FILE", "")
    if len(token) < 32:
        raise RuntimeError("ASVRF_SANITIZER_AGENT_TOKEN must contain at least 32 characters.")
    if not cert_file or not os.path.isfile(cert_file) or not key_file or not os.path.isfile(key_file):
        raise RuntimeError("A valid TLS certificate and private key are required for the host agent.")
    if not _is_elevated():
        raise RuntimeError("The host sanitizer agent must run as Windows Administrator or Linux root.")

    _set_safe_system_path()
    uvicorn.run(
        app,
        host=os.getenv("ASVRF_SANITIZER_AGENT_HOST", "127.0.0.1"),
        port=int(os.getenv("ASVRF_SANITIZER_AGENT_PORT", "8765")),
        ssl_certfile=cert_file,
        ssl_keyfile=key_file,
        proxy_headers=False,
        access_log=False,
    )


if __name__ == "__main__":
    main()
