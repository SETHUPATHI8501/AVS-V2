import base64
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import time
from pathlib import Path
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
    if str(device.get("device_type") or "").strip().casefold() != "hdd":
        return blocked("UNSUPPORTED_MEDIA", "Software Clear is restricted to positively identified rotating HDD media.")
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
    allowed_buses = {"sata", "scsi", "sas", "ata", "usb"}
    stored_bus = str(stored_metadata.get("BusType") or "").strip().casefold()
    stored_media = str(stored_metadata.get("MediaType") or "").strip().casefold()
    if stored_bus not in allowed_buses or stored_media != "hdd":
        return blocked("UNSUPPORTED_MEDIA", "Only positively identified rotating HDDs on supported storage buses are supported.")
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
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    diskpart_path = os.path.join(system_root, "System32", "diskpart.exe")
    powershell_path = os.path.join(
        system_root,
        "System32",
        "WindowsPowerShell",
        "v1.0",
        "powershell.exe",
    )
    if not os.path.isfile(diskpart_path):
        return blocked("DISKPART_UNAVAILABLE", "Windows DiskPart could not be located.")
    if not os.path.isfile(powershell_path):
        return blocked("POWERSHELL_UNAVAILABLE", "Windows PowerShell is required for final target revalidation.")

    expected_serial = base64.b64encode(serial_number.encode("utf-8")).decode("ascii")
    escaped_diskpart = diskpart_path.replace("'", "''")
    script = f"""
$ErrorActionPreference = 'Stop'
$diskNumber = {disk_number}
$expectedSerial = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{expected_serial}'))
$disk = Get-Disk -Number $diskNumber -ErrorAction Stop
$physical = Get-CimInstance -ClassName Win32_DiskDrive -Filter "Index = $diskNumber" -ErrorAction Stop
$serial = if ($physical -and $physical.SerialNumber) {{ $physical.SerialNumber.Trim() }} else {{ '' }}
if ($serial -cne $expectedSerial) {{ Write-Output 'ASVRF_BLOCKED:LIVE_TARGET_MISMATCH'; exit 20 }}
if ([string]$disk.BusType -notin @('SATA', 'SCSI', 'SAS', 'ATA', 'USB') -or [string]$disk.MediaType -ne 'HDD') {{ Write-Output 'ASVRF_BLOCKED:UNSUPPORTED_MEDIA'; exit 20 }}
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


def _linux_confirmation_failure(
    device: Dict[str, Any],
    operator: str,
    approver: str,
    confirmed_serial: str | None,
    erase_confirmation: str | None,
    acknowledge_data_loss: bool,
) -> tuple[str, str] | None:
    device_id = str(device.get("device_id") or "")
    serial_number = str(device.get("serial_number") or "").strip()
    if operator.strip().casefold() == approver.strip().casefold():
        return "DUAL_CONTROL_REQUIRED", "Physical sanitization requires a different approver from the operator."
    if not acknowledge_data_loss:
        return "DATA_LOSS_ACK_REQUIRED", "Explicit acknowledgement of irreversible data loss is required."
    if (erase_confirmation or "").strip() != f"ERASE {device_id}":
        return "ERASE_CONFIRMATION_MISMATCH", f"Type 'ERASE {device_id}' exactly to confirm the target."
    if not serial_number or serial_number.casefold() == "unknown":
        return "SERIAL_NUMBER_REQUIRED", "A known hardware serial number is required for physical target confirmation."
    if (confirmed_serial or "").strip() != serial_number:
        return "SERIAL_CONFIRMATION_MISMATCH", "The confirmed serial number does not match the scanned device."
    return None


def _linux_device_in_use(device_path: str) -> tuple[bool, str | None]:
    lsblk_path = shutil.which("lsblk")
    findmnt_path = shutil.which("findmnt")
    swapon_path = shutil.which("swapon")
    if not lsblk_path or not findmnt_path or not swapon_path:
        return True, "Required Linux mount and block-device inspection tools are unavailable."

    commands = [
        [findmnt_path, "--evaluate", "--noheadings", "--raw", "--output", "SOURCE"],
        [swapon_path, "--noheadings", "--raw", "--show=NAME"],
    ]
    for command in commands:
        try:
            result = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as error:
            return True, f"Could not inspect mounted or swap devices: {error}"
        if result.returncode != 0:
            return True, "Could not reliably inspect mounted or swap devices."

        for source in result.stdout.splitlines():
            source = source.strip().split("[", 1)[0]
            if not source.startswith("/dev/"):
                continue
            ancestry = subprocess.run(
                [
                    lsblk_path,
                    "--inverse",
                    "--noheadings",
                    "--paths",
                    "--output",
                    "PATH",
                    source,
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if ancestry.returncode != 0:
                return True, "Could not verify whether a mounted device depends on the target."
            if device_path in {line.strip() for line in ancestry.stdout.splitlines()}:
                return True, "The target disk backs a mounted filesystem or active swap and is blocked."
    return False, None


def _linux_serial_for_fd(device_fd: int) -> str | None:
    device_stat = os.fstat(device_fd)
    if not stat.S_ISBLK(device_stat.st_mode):
        return None
    device_number = f"{os.major(device_stat.st_rdev)}:{os.minor(device_stat.st_rdev)}"
    sysfs_path = Path("/sys/dev/block") / device_number
    try:
        resolved = sysfs_path.resolve(strict=True)
    except OSError:
        return None
    for parent in (resolved, *resolved.parents):
        serial_path = parent / "serial"
        try:
            serial = serial_path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if serial:
            return serial
    return None


def _run_linux_hdd_clear(device_path: str, device_fd: int) -> tuple[Dict[str, Any] | None, str | None, str | None]:
    blockdev_path = shutil.which("blockdev")
    dd_path = shutil.which("dd")
    if not blockdev_path or not dd_path:
        return None, "SANITIZE_TOOLS_UNAVAILABLE", "The required Linux blockdev and dd tools are unavailable."

    fd_path = f"/proc/self/fd/{device_fd}"
    try:
        size_result = subprocess.run(
            [blockdev_path, "--getsize64", fd_path],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            pass_fds=(device_fd,),
        )
    except (OSError, subprocess.SubprocessError) as error:
        return None, "DEVICE_SIZE_QUERY_FAILED", f"Could not safely query the target size: {error}"
    if size_result.returncode != 0 or not size_result.stdout.strip().isdigit():
        return None, "DEVICE_SIZE_QUERY_FAILED", "Could not safely query the target size."

    size_bytes = int(size_result.stdout.strip())
    if size_bytes <= 0:
        return None, "DEVICE_SIZE_INVALID", "The target reported an invalid capacity."
    try:
        sector_result = subprocess.run(
            [blockdev_path, "--getss", fd_path],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            pass_fds=(device_fd,),
        )
    except (OSError, subprocess.SubprocessError) as error:
        return None, "DEVICE_SECTOR_SIZE_QUERY_FAILED", f"Could not safely query the target sector size: {error}"
    if sector_result.returncode != 0 or not sector_result.stdout.strip().isdigit():
        return None, "DEVICE_SECTOR_SIZE_QUERY_FAILED", "Could not safely query the target sector size."
    sector_size = int(sector_result.stdout.strip())
    if sector_size <= 0 or size_bytes % sector_size:
        return None, "DEVICE_SECTOR_SIZE_INVALID", "The target reported an invalid logical sector size."
    block_size = 16 * 1024 * 1024
    full_blocks, remainder = divmod(size_bytes, block_size)
    if remainder % sector_size:
        return None, "DEVICE_SIZE_INVALID", "The target capacity is not aligned to its reported logical sector size."
    command_preview = f"dd zero overwrite on revalidated Linux HDD ({size_bytes} bytes)"
    commands = []
    if full_blocks:
        commands.append(
            [
                dd_path,
                "if=/dev/zero",
                f"of={fd_path}",
                f"bs={block_size}",
                f"count={full_blocks}",
                "conv=fdatasync",
                "status=none",
            ]
        )
    if remainder:
        commands.append(
            [
                dd_path,
                "if=/dev/zero",
                f"of={fd_path}",
                f"bs={sector_size}",
                f"count={remainder // sector_size}",
                f"seek={(full_blocks * block_size) // sector_size}",
                "conv=notrunc,fdatasync",
                "status=none",
            ]
        )

    deadline = time.monotonic() + PHYSICAL_CLEAR_TIMEOUT_SECONDS
    output = []
    for command in commands:
        try:
            result = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=max(1, deadline - time.monotonic()),
                check=False,
                pass_fds=(device_fd,),
            )
        except subprocess.TimeoutExpired as error:
            return {
                "execution_status": "failed",
                "error_code": "PHYSICAL_CLEAR_TIMEOUT",
                "command_preview": command_preview,
                "execution_log": (
                    "The overwrite timed out. The target may be partially overwritten; do not treat it as sanitized. "
                    "No independent read-back verification was performed."
                ),
            }, None, None
        except (OSError, subprocess.SubprocessError) as error:
            return {
                "execution_status": "failed",
                "error_code": "PHYSICAL_CLEAR_START_FAILED",
                "command_preview": command_preview,
                "execution_log": f"The overwrite could not be completed: {error}. No sanitization result is claimed.",
            }, None, None
        output.extend(item for item in (result.stdout, result.stderr) if item)
        if result.returncode != 0:
            return {
                "execution_status": "failed",
                "error_code": "PHYSICAL_CLEAR_FAILED",
                "command_preview": command_preview,
                "execution_log": (
                    "The overwrite command reported a failure. The target may be partially overwritten; "
                    "do not treat it as sanitized. No independent read-back verification was performed.\n"
                    + "\n".join(output)[-4000:]
                ),
            }, None, None

    return {
        "execution_status": "physical_command_completed_unverified",
        "error_code": None,
        "command_preview": command_preview,
        "execution_log": (
            "The exact reported logical capacity was overwritten with zeros. This confirms command completion only; "
            "no independent read-back verification was performed, and controller-hidden or remapped areas are not covered."
        ),
    }, None, None


def _run_linux_nvme_block_erase(
    device_path: str,
    device_fd: int,
) -> tuple[Dict[str, Any] | None, str | None, str | None]:
    match = re.fullmatch(r"/dev/nvme([0-9]+)n([0-9]+)", device_path)
    nvme_path = shutil.which("nvme")
    if not match or not nvme_path:
        return None, "NVME_SANITIZE_UNAVAILABLE", "A directly addressable NVMe controller and nvme-cli are required."

    controller_path = f"/dev/nvme{match.group(1)}"
    namespace_id = int(match.group(2))
    try:
        namespaces_result = subprocess.run(
            [nvme_path, "list-ns", controller_path, "--all", "--output-format=json"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        namespace_info = json.loads(namespaces_result.stdout) if namespaces_result.returncode == 0 else {}
        namespace_ids = [int(value) for value in namespace_info.get("nsid_list", [])]
        controllers_result = subprocess.run(
            [nvme_path, "list-ctrl", controller_path, "--output-format=json"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        controller_info = json.loads(controllers_result.stdout) if controllers_result.returncode == 0 else {}
        controller_ids = controller_info.get("ctrl_list", [])
    except (OSError, subprocess.SubprocessError, TypeError, ValueError, json.JSONDecodeError):
        return None, "NVME_SANITIZE_SCOPE_QUERY_FAILED", "NVMe namespace and controller scope could not be verified."
    if (
        namespace_ids != [namespace_id]
        or not isinstance(controller_ids, list)
        or len(controller_ids) != 1
    ):
        return (
            None,
            "NVME_SHARED_SCOPE_BLOCKED",
            "NVMe Sanitize affects the controller subsystem; multiple or unverified namespaces/controllers are blocked.",
        )

    try:
        identify = subprocess.run(
            [nvme_path, "id-ctrl", "--output-format=json", controller_path],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        controller = json.loads(identify.stdout) if identify.returncode == 0 else {}
        raw_capabilities = controller.get("sanicap", 0)
        sanitize_capabilities = (
            int(raw_capabilities, 0) if isinstance(raw_capabilities, str) else int(raw_capabilities)
        )
    except (OSError, subprocess.SubprocessError, ValueError, json.JSONDecodeError):
        return None, "NVME_CAPABILITY_QUERY_FAILED", "NVMe sanitize capabilities could not be verified."
    expected_serial = _linux_serial_for_fd(device_fd)
    if not expected_serial or str(controller.get("sn") or "").strip() != expected_serial.strip():
        return None, "LIVE_SERIAL_MISMATCH", "The NVMe controller serial does not match the confirmed namespace serial."
    if not sanitize_capabilities & 0x02:
        return None, "NVME_BLOCK_ERASE_UNSUPPORTED", "The NVMe controller does not report Block Erase Sanitize support."

    try:
        start = subprocess.run(
            [nvme_path, "sanitize", controller_path, "--sanact=0x02", "--force"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return None, "NVME_SANITIZE_START_FAILED", f"Could not start NVMe Block Erase Sanitize: {error}"
    if start.returncode != 0:
        return None, "NVME_SANITIZE_START_FAILED", f"NVMe Sanitize was rejected: {start.stderr[-1000:]}"

    deadline = time.monotonic() + PHYSICAL_CLEAR_TIMEOUT_SECONDS
    idle_status_polls = 0
    while time.monotonic() < deadline:
        try:
            status_result = subprocess.run(
                [nvme_path, "sanitize-log", "--output-format=json", controller_path],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            status = json.loads(status_result.stdout) if status_result.returncode == 0 else {}
            raw_status = status.get("sstat", 0)
            sanitize_status = (
                int(raw_status, 0) if isinstance(raw_status, str) else int(raw_status)
            ) & 0x07
        except (OSError, subprocess.SubprocessError, ValueError, json.JSONDecodeError):
            return {
                "execution_status": "failed",
                "error_code": "NVME_SANITIZE_STATUS_UNAVAILABLE",
                "command_preview": f"nvme sanitize {controller_path} --sanact=0x02",
                "execution_log": "Sanitize started, but completion status could not be determined. Do not treat it as sanitized.",
            }, None, None
        if sanitize_status == 1:
            return {
                "execution_status": "physical_command_completed_unverified",
                "error_code": None,
                "command_preview": f"nvme sanitize {controller_path} --sanact=0x02",
                "execution_log": (
                    "The controller reports NVMe Block Erase Sanitize completed successfully. "
                    "This is controller status, not independent read-back verification."
                ),
            }, None, None
        if sanitize_status == 3:
            return {
                "execution_status": "failed",
                "error_code": "NVME_SANITIZE_FAILED",
                "command_preview": f"nvme sanitize {controller_path} --sanact=0x02",
                "execution_log": "The controller reports NVMe Sanitize failed; do not treat the target as sanitized.",
            }, None, None
        if sanitize_status == 0:
            idle_status_polls += 1
            if idle_status_polls >= 3:
                return {
                    "execution_status": "failed",
                    "error_code": "NVME_SANITIZE_NOT_STARTED",
                    "command_preview": f"nvme sanitize {controller_path} --sanact=0x02",
                    "execution_log": "The controller did not report an active or completed sanitize operation.",
                }, None, None
        elif sanitize_status != 2:
            return {
                "execution_status": "failed",
                "error_code": "NVME_SANITIZE_STATUS_UNEXPECTED",
                "command_preview": f"nvme sanitize {controller_path} --sanact=0x02",
                "execution_log": f"The controller returned unexpected sanitize status {sanitize_status}.",
            }, None, None
        time.sleep(5)

    return {
        "execution_status": "failed",
        "error_code": "NVME_SANITIZE_TIMEOUT",
        "command_preview": f"nvme sanitize {controller_path} --sanact=0x02",
        "execution_log": "NVMe Sanitize did not report completion before timeout; do not treat the target as sanitized.",
    }, None, None


def run_linux_physical_sanitization(
    device: Dict[str, Any],
    policy: Dict[str, Any],
    operator: str,
    approver: str,
    confirmed_serial: str | None,
    erase_confirmation: str | None,
    acknowledge_data_loss: bool,
) -> tuple[Dict[str, Any] | None, str | None, str | None]:
    def blocked(code: str, reason: str) -> tuple[None, str, str]:
        return None, code, f"BLOCKED: {reason}"

    confirmation_error = _linux_confirmation_failure(
        device,
        operator,
        approver,
        confirmed_serial,
        erase_confirmation,
        acknowledge_data_loss,
    )
    if confirmation_error:
        return blocked(*confirmation_error)
    if platform.system() != "Linux":
        return blocked("LINUX_REQUIRED", "This physical sanitization adapter is available only on Linux.")
    if os.geteuid() != 0:
        return blocked("ROOT_REQUIRED", "The host-side sanitizer agent must run as root.")
    if policy.get("capability_compatible") is False:
        return blocked("CAPABILITY_INCOMPATIBLE", "Policy marks device capabilities incompatible.")

    name = str(device.get("name") or "")
    if not re.fullmatch(r"/dev/(?:sd[a-z]+|nvme[0-9]+n[0-9]+|mmcblk[0-9]+)", name):
        return blocked("DEVICE_PATH_UNSUPPORTED", "Only whole, directly identified Linux block devices are supported.")
    if device.get("discovery_source") != "lsblk":
        return blocked("LIVE_LINUX_SCAN_REQUIRED", "Physical sanitization requires a live Linux inventory scan.")

    live_devices, scan_supported, scan_message = scan_system_devices()
    if not scan_supported:
        return blocked("FRESH_SCAN_FAILED", f"Fresh target validation failed: {scan_message}")
    live_device = next(
        (
            item
            for item in live_devices
            if item.get("device_id") == device.get("device_id") and item.get("name") == name
        ),
        None,
    )
    serial_number = str(device.get("serial_number") or "").strip()
    if (
        live_device is None
        or str(live_device.get("serial_number") or "").strip() != serial_number
        or serial_number.casefold() == "unknown"
    ):
        return blocked("LIVE_TARGET_MISMATCH", "The live device ID, node, or serial number no longer matches the approved target.")

    try:
        live_metadata = json.loads(live_device.get("raw_metadata") or "{}")
    except (TypeError, json.JSONDecodeError):
        return blocked("LIVE_METADATA_INVALID", "Fresh live device metadata could not be validated.")
    if not isinstance(live_metadata, dict) or bool(live_metadata.get("ro")):
        return blocked("DEVICE_NOT_WRITABLE", "The target is read-only or its live attributes could not be validated.")

    action = str(policy.get("recommended_action") or "").casefold()
    method = str(policy.get("recommended_method") or "").casefold()
    device_type = str(live_device.get("device_type") or "").casefold()
    tran = str(live_metadata.get("tran") or "").casefold()
    rota = str(live_metadata.get("rota") or "").casefold()
    if (
        action == "clear"
        and device_type == "hdd"
        and rota in {"1", "true"}
        and tran in {"sata", "scsi", "sas", "ata", "usb"}
    ):
        if not method.startswith("nist-800-88r2: clear"):
            return blocked("POLICY_METHOD_UNSUPPORTED", "The current policy does not recommend an HDD Clear method.")
        safe_to_erase, use_reason = _linux_device_in_use(name)
        if safe_to_erase:
            return blocked("SYSTEM_OR_MOUNTED_DISK_BLOCKED", use_reason or "The target is in use.")
    elif (
        action == "purge"
        and device_type == "nvme ssd"
        and tran in {"nvme", "usb"}
        and "nvme sanitize block erase" in method
    ):
        safe_to_erase, use_reason = _linux_device_in_use(name)
        if safe_to_erase:
            return blocked("SYSTEM_OR_MOUNTED_DISK_BLOCKED", use_reason or "The target is in use.")
    else:
        return blocked(
            "HARDWARE_SANITIZE_METHOD_UNSUPPORTED",
            "No verified generic sanitize method is available for this device and policy. No overwrite fallback was attempted.",
        )

    try:
        device_fd = os.open(name, os.O_WRONLY | os.O_EXCL)
    except OSError as error:
        return blocked("DEVICE_OPEN_FAILED", f"The target could not be exclusively opened; it may be mounted or busy: {error}")
    try:
        fd_stat = os.fstat(device_fd)
        if not stat.S_ISBLK(fd_stat.st_mode):
            return blocked("TARGET_NOT_BLOCK_DEVICE", "The opened target is not a Linux block device.")
        actual_serial = _linux_serial_for_fd(device_fd)
        if not actual_serial or actual_serial.strip() != serial_number:
            return blocked("LIVE_SERIAL_MISMATCH", "The opened block device serial does not match the approved serial.")

        if action == "clear":
            result, error_code, reason = _run_linux_hdd_clear(name, device_fd)
        else:
            result, error_code, reason = _run_linux_nvme_block_erase(name, device_fd)
        if result is None:
            return blocked(error_code or "SANITIZATION_BLOCKED", reason or "The hardware safety check failed.")
        return result, None, None
    finally:
        os.close(device_fd)
