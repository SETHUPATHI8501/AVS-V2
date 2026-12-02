import base64
import json
import os
import platform
import re
import shutil
import subprocess
from typing import Any, Dict

from services.device_scanner import scan_system_devices


PHYSICAL_CLEAR_TIMEOUT_SECONDS = 72 * 60 * 60


def _is_windows_admin() -> bool:
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def run_windows_hdd_clear(
    device: Dict[str, Any],
    policy: Dict[str, Any],
    operator: str,
    approver: str,
    confirmed_serial: str | None,
    erase_confirmation: str | None,
    acknowledge_data_loss: bool,
) -> tuple[Dict[str, Any] | None, str | None, str | None]:
    """Runs DiskPart Clear only for a freshly re-identified, non-system rotating HDD."""
    device_id = device["device_id"]
    serial_number = str(device.get("serial_number") or "").strip()
    method = str(policy.get("recommended_method") or "")

    def blocked(code: str, reason: str) -> tuple[None, str, str]:
        return None, code, f"BLOCKED: {reason}"

    if operator.strip().casefold() == approver.strip().casefold():
        return blocked("DUAL_CONTROL_REQUIRED", "Physical Clear requires a different approver from the operator.")
    if not acknowledge_data_loss:
        return blocked("DATA_LOSS_ACK_REQUIRED", "Explicit acknowledgement of irreversible data loss is required.")
    if (erase_confirmation or "").strip() != f"ERASE {device_id}":
        return blocked("ERASE_CONFIRMATION_MISMATCH", f"Type 'ERASE {device_id}' exactly to confirm the target.")
    if not serial_number or serial_number.casefold() == "unknown":
        return blocked("SERIAL_NUMBER_REQUIRED", "A known hardware serial number is required for physical target confirmation.")
    if (confirmed_serial or "").strip() != serial_number:
        return blocked("SERIAL_CONFIRMATION_MISMATCH", "The confirmed serial number does not match the scanned device.")
    if device.get("discovery_source") != "windows_powershell":
        return blocked("LIVE_WINDOWS_SCAN_REQUIRED", "Physical Clear requires a device from a live Windows inventory scan.")
    if str(device.get("interface") or "").strip().casefold() == "usb":
        return blocked("USB_SOFTWARE_ERASE_BLOCKED", "Software erasure of USB-connected media is blocked.")
    if str(device.get("device_type") or "").strip().casefold() != "hdd":
        return blocked("UNSUPPORTED_MEDIA", "Software Clear is restricted to rotating HDD media; USB flash, SSD, and NVMe devices are blocked.")
    if str(policy.get("recommended_action") or "").casefold() != "clear":
        return blocked("POLICY_METHOD_NOT_CLEAR", "The current policy does not recommend Clear for this device and case.")
    if not method.casefold().startswith("nist-800-88r2: clear"):
        return blocked("POLICY_METHOD_UNSUPPORTED", "The recommended sanitization method is not supported by this physical Clear adapter.")

    try:
        stored_metadata = json.loads(device.get("raw_metadata") or "{}")
    except (TypeError, json.JSONDecodeError):
        return blocked("DEVICE_METADATA_INVALID", "Stored live device metadata is invalid.")
    if not isinstance(stored_metadata, dict):
        return blocked("DEVICE_METADATA_INVALID", "Stored live device metadata is invalid.")
    allowed_buses = {"sata", "scsi", "sas", "ata"}
    stored_bus = str(stored_metadata.get("BusType") or "").strip().casefold()
    stored_media = str(stored_metadata.get("MediaType") or "").strip().casefold()
    if stored_bus == "usb":
        return blocked("USB_SOFTWARE_ERASE_BLOCKED", "Software erasure of USB-connected media is blocked.")
    if stored_bus not in allowed_buses or stored_media != "hdd":
        return blocked("UNSUPPORTED_MEDIA", "Only SATA/SCSI/SAS/ATA rotating HDDs are supported by this adapter.")
    if stored_metadata.get("IsSystem") is not False or stored_metadata.get("IsBoot") is not False:
        return blocked("SYSTEM_OR_BOOT_DISK_BLOCKED", "System or boot disks, and disks without confirmed non-system status, are blocked.")
    if bool(stored_metadata.get("IsReadOnly")) or bool(stored_metadata.get("IsOffline")):
        return blocked("DEVICE_NOT_WRITABLE", "The target is read-only or offline.")
    if platform.system() != "Windows":
        return blocked("WINDOWS_REQUIRED", "The physical HDD Clear adapter is available only on Windows.")

    if not _is_windows_admin():
        return blocked("ADMINISTRATOR_REQUIRED", "Run the backend with Windows administrator privileges to use physical Clear.")

    live_devices, scan_supported, scan_message = scan_system_devices()
    if not scan_supported:
        return blocked("FRESH_SCAN_FAILED", f"Fresh target validation failed: {scan_message}")
    live_device = next(
        (
            item
            for item in live_devices
            if item.get("device_id") == device_id and item.get("name") == device.get("name")
        ),
        None,
    )
    if not live_device or str(live_device.get("serial_number") or "").strip() != serial_number:
        return blocked("LIVE_TARGET_MISMATCH", "The live device ID, node, or serial number no longer matches the approved target.")
    try:
        live_metadata = json.loads(live_device.get("raw_metadata") or "{}")
    except (TypeError, json.JSONDecodeError):
        return blocked("LIVE_METADATA_INVALID", "Fresh live device metadata could not be validated.")
    if not isinstance(live_metadata, dict):
        return blocked("LIVE_METADATA_INVALID", "Fresh live device metadata could not be validated.")
    if (
        str(live_metadata.get("BusType") or "").strip().casefold() not in allowed_buses
        or str(live_metadata.get("MediaType") or "").strip().casefold() != "hdd"
        or live_metadata.get("IsSystem") is not False
        or live_metadata.get("IsBoot") is not False
        or bool(live_metadata.get("IsReadOnly"))
        or bool(live_metadata.get("IsOffline"))
    ):
        return blocked("LIVE_DEVICE_SAFETY_CHECK_FAILED", "Fresh device attributes failed the non-system HDD safety checks.")

    device_path = str(live_metadata.get("DeviceID") or "")
    physical_drive_prefix = r"\\.\PHYSICALDRIVE"
    disk_number_text = device_path[len(physical_drive_prefix):]
    if not device_path.casefold().startswith(physical_drive_prefix.casefold()) or not disk_number_text.isdigit():
        return blocked("PHYSICAL_DEVICE_PATH_INVALID", "The live Windows physical-drive identifier is invalid.")
    disk_number = int(disk_number_text)
    diskpart_path = shutil.which("diskpart.exe")
    if not diskpart_path:
        system_root = os.environ.get("SystemRoot", r"C:\Windows")
        candidate = os.path.join(system_root, "System32", "diskpart.exe")
        if os.path.isfile(candidate):
            diskpart_path = candidate
    if not diskpart_path:
        return blocked("DISKPART_UNAVAILABLE", "Windows DiskPart could not be located.")
    powershell_path = shutil.which("powershell.exe") or shutil.which("powershell")
    if not powershell_path:
        return blocked("POWERSHELL_UNAVAILABLE", "Windows PowerShell is required for final target revalidation.")

    expected_serial = serial_number.replace("'", "''")
    escaped_diskpart = diskpart_path.replace("'", "''")
    script = f"""
$ErrorActionPreference = 'Stop'
$diskNumber = {disk_number}
$expectedSerial = '{expected_serial}'
$disk = Get-Disk -Number $diskNumber -ErrorAction Stop
$physical = Get-CimInstance -ClassName Win32_DiskDrive -Filter "Index = $diskNumber" -ErrorAction Stop
$serial = if ($physical -and $physical.SerialNumber) {{ $physical.SerialNumber.Trim() }} else {{ '' }}
if ($serial -cne $expectedSerial) {{ Write-Output 'ASVRF_BLOCKED:LIVE_TARGET_MISMATCH'; exit 20 }}
if ([string]$disk.BusType -notin @('SATA', 'SCSI', 'SAS', 'ATA') -or [string]$disk.MediaType -ne 'HDD') {{ Write-Output 'ASVRF_BLOCKED:UNSUPPORTED_MEDIA'; exit 20 }}
if ($disk.IsSystem -ne $false -or $disk.IsBoot -ne $false) {{ Write-Output 'ASVRF_BLOCKED:SYSTEM_OR_BOOT_DISK_BLOCKED'; exit 20 }}
if ($disk.IsReadOnly -or $disk.IsOffline) {{ Write-Output 'ASVRF_BLOCKED:DEVICE_NOT_WRITABLE'; exit 20 }}
$scriptPath = Join-Path $env:TEMP ([guid]::NewGuid().ToString() + '.txt')
$exitCode = 1
try {{
    @("select disk $diskNumber", "clean all", "exit") | Set-Content -Path $scriptPath -Encoding ascii
    $output = & '{escaped_diskpart}' /s $scriptPath 2>&1
    $exitCode = $LASTEXITCODE
    $output | ForEach-Object {{ Write-Output $_ }}
}} finally {{
    Remove-Item -LiteralPath $scriptPath -Force -ErrorAction SilentlyContinue
}}
exit $exitCode
"""
    encoded_script = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    command_preview = f"PowerShell revalidation + DiskPart clean all (disk {disk_number})"
    try:
        result = subprocess.run(
            [powershell_path, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded_script],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=PHYSICAL_CLEAR_TIMEOUT_SECONDS,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as error:
        output = "\n".join(
            item for item in (error.stdout, error.stderr) if isinstance(item, str) and item
        )
        return {
            "execution_status": "failed",
            "error_code": "PHYSICAL_CLEAR_TIMEOUT",
            "command_preview": command_preview,
            "execution_log": (
                "The physical Clear command timed out. The target may have been partially overwritten; do not treat it as sanitized. "
                f"No independent read-back verification was performed.\n{output[-4000:]}"
            ),
        }, None, None
    except OSError as error:
        return {
            "execution_status": "failed",
            "error_code": "PHYSICAL_CLEAR_START_FAILED",
            "command_preview": command_preview,
            "execution_log": f"The physical Clear command could not be started: {error}. No sanitization result is claimed.",
        }, None, None

    output = "\n".join(item for item in (result.stdout, result.stderr) if item)
    output_lower = output.casefold()
    blocked_marker = re.search(r"ASVRF_BLOCKED:([A-Z_]+)", output)
    if blocked_marker:
        code = blocked_marker.group(1)
        messages = {
            "LIVE_TARGET_MISMATCH": "The target serial changed during final validation; no erase command was issued.",
            "UNSUPPORTED_MEDIA": "Fresh device attributes no longer match supported rotating HDD media.",
            "SYSTEM_OR_BOOT_DISK_BLOCKED": "Fresh validation identified a system or boot disk; no erase command was issued.",
            "DEVICE_NOT_WRITABLE": "Fresh validation identified a read-only or offline disk; no erase command was issued.",
        }
        return blocked(code, messages.get(code, "Fresh target validation failed; no erase command was issued."))
    known_failure = any(
        marker in output_lower
        for marker in ("diskpart has encountered an error", "virtual disk service error", "access is denied")
    )
    if result.returncode != 0 or known_failure:
        return {
            "execution_status": "failed",
            "error_code": "DISKPART_FAILED",
            "command_preview": command_preview,
            "execution_log": (
                "DiskPart reported a failure. The target may have been partially overwritten; do not treat it as sanitized. "
                f"No independent read-back verification was performed.\n{output[-4000:]}"
            ),
        }, None, None

    return {
        "execution_status": "physical_command_completed_unverified",
        "error_code": None,
        "command_preview": command_preview,
        "execution_log": (
            "DiskPart exited successfully after the Clear overwrite command. This confirms command completion only; "
            "no independent read-back verification was performed, so sanitization is not marked verified.\n"
            f"{output[-4000:]}"
        ),
    }, None, None
