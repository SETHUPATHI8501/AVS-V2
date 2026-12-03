import json
import os
import platform
import subprocess
import uuid
from typing import Any, Dict, List, Tuple

def _trusted_linux_tool(name: str) -> str:
    for directory in ("/usr/bin", "/usr/sbin", "/bin", "/sbin"):
        candidate = os.path.join(directory, name)
        if os.path.isfile(candidate):
            return candidate
    return os.path.join("/usr/bin", name)


LSBLK_PATH = _trusted_linux_tool("lsblk")
BLKID_PATH = _trusted_linux_tool("blkid")
SMARTCTL_PATH = _trusted_linux_tool("smartctl")


def is_linux_supported() -> bool:
    """Checks if current OS is Linux and required tools are accessible."""
    return platform.system() == "Linux" and os.path.exists(LSBLK_PATH)


def format_capacity(size_bytes: int) -> str:
    """Formats byte count to human readable capacity string."""
    if not size_bytes or size_bytes <= 0:
        return "Unknown"
    for unit in ["B", "KB", "MB", "GB", "TB", "PB"]:
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}" if unit in ["GB", "TB", "PB"] else f"{int(size_bytes)} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} EB"


def generate_device_id(name: str, model: str, vendor: str) -> str:
    """Generates a deterministic unique internal ID for a detected device."""
    seed = f"{name}-{model}-{vendor}".encode("utf-8")
    return f"DEV-{uuid.uuid5(uuid.NAMESPACE_DNS, seed.hex()).hex[:8].upper()}"


def categorize_device_type(tran: str, dev_type: str, model: str, name: str, rota: Any) -> str:
    """Categorizes hardware device type safely based on system attributes."""
    tran_str = (tran or "").lower()
    model_str = (model or "").lower()
    name_str = (name or "").lower()

    if "nvme" in tran_str or "nvme" in model_str or "nvme" in name_str:
        return "NVMe SSD"
    if "usb" in tran_str:
        return "HDD" if rota == 1 or rota == "1" else "USB flash drive"
    if rota == 0 or rota == "0" or "ssd" in model_str:
        return "SATA SSD"
    if rota == 1 or rota == "1" or "hdd" in model_str or "hard" in model_str:
        return "HDD"
    if dev_type and dev_type.lower() in ["disk", "part", "loop"]:
        return "HDD" if rota != 0 else "SATA SSD"
    return "unknown"


def categorize_interface(tran: str, name: str, model: str) -> str:
    """Extracts device interface protocol."""
    tran_str = (tran or "").lower()
    model_str = (model or "").lower()
    name_str = (name or "").lower()

    if "nvme" in tran_str or "nvme" in name_str or "nvme" in model_str:
        return "NVMe"
    if "sata" in tran_str or "sata" in model_str:
        return "SATA"
    if "usb" in tran_str:
        return "USB"
    if "scsi" in tran_str:
        return "SCSI"
    return "unknown"


def compute_metadata_completeness(dev: Dict[str, Any]) -> float:
    """Calculates fraction of normalized metadata fields that are explicitly known."""
    fields = [
        "model",
        "manufacturer",
        "device_type",
        "capacity",
        "interface",
        "filesystem",
        "health_info",
        "serial_number",
    ]
    known = 0
    for f in fields:
        val = str(dev.get(f) or "").strip()
        if val and val.lower() not in {"unknown", "n/a", "none"}:
            known += 1
    return round(known / len(fields), 3)


def infer_device_capabilities(dev: Dict[str, Any]) -> Dict[str, Any]:
    """Derives conservative hardware sanitization capabilities from normalized device metadata."""
    dtype = (dev.get("device_type") or "").lower()
    iface = (dev.get("interface") or "").lower()
    read_only = bool(dev.get("read_only", False))
    health = (dev.get("health_info") or "").lower()

    is_nvme = "nvme" in dtype or "nvme" in iface
    is_sata_ssd = "sata ssd" in dtype
    is_hdd = "hdd" in dtype
    is_usb = "usb" in dtype or "usb" in iface
    is_unknown = dtype == "unknown" or iface == "unknown"

    smart_failed = any(tok in health for tok in ["fail", "warning", "critical", "reallocated"])

    return {
        "supports_nvme_sanitize": bool(is_nvme and not read_only and not is_unknown),
        "supports_crypto_erase": bool((is_nvme or is_sata_ssd) and not read_only and not is_unknown),
        "supports_ata_secure_erase": bool((is_sata_ssd or is_hdd) and not is_usb and not read_only and not is_unknown),
        "supports_overwrite": bool(not read_only and not is_unknown),
        "write_blocked": read_only,
        "removable": is_usb,
        "smart_failed": smart_failed,
        "wear_leveling_present": bool(is_nvme or is_sata_ssd or is_usb),
    }


def parse_lsblk_output(lsblk_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Parses lsblk JSON output safely into structured device dictionaries."""
    devices: List[Dict[str, Any]] = []
    block_devices = lsblk_data.get("blockdevices", [])

    for block in block_devices:
        name = block.get("name", "")
        if not name:
            continue
        dev_name = f"/dev/{name}" if not name.startswith("/dev") else name
        model = block.get("model") or "Unknown"
        vendor = block.get("vendor") or "Unknown"
        serial = block.get("serial") or "Unknown"
        dev_type_raw = block.get("type") or "disk"
        size_bytes = int(block.get("size") or 0)
        fstype = block.get("fstype") or "unknown"
        mountpoint = block.get("mountpoint") or block.get("mountpoints", ["Unmounted"])
        if isinstance(mountpoint, list):
            mountpoint = [m for m in mountpoint if m]
            mountpoint = mountpoint[0] if mountpoint else "Unmounted"
        if not mountpoint:
            mountpoint = "Unmounted"

        read_only = bool(block.get("ro", False))
        tran = block.get("tran") or "unknown"
        rota = block.get("rota", None)

        device_type = categorize_device_type(tran, dev_type_raw, model, dev_name, rota)
        interface_type = categorize_interface(tran, dev_name, model)
        capacity_str = format_capacity(size_bytes)
        dev_id = generate_device_id(dev_name, model, vendor)

        item: Dict[str, Any] = {
            "device_id": dev_id,
            "name": dev_name,
            "model": model.strip(),
            "manufacturer": vendor.strip(),
            "device_type": device_type,
            "capacity": capacity_str,
            "interface": interface_type,
            "filesystem": fstype if fstype else "unknown",
            "mount_point": mountpoint,
            "read_only": read_only,
            "health_info": "Unknown",
            "raw_metadata": json.dumps(block),
            "status": "active",
            "serial_number": str(serial).strip(),
            "discovery_source": "lsblk",
        }
        item["metadata_completeness"] = compute_metadata_completeness(item)
        item["capabilities_json"] = json.dumps(infer_device_capabilities(item))
        devices.append(item)

    return devices


WINDOWS_SCAN_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$disks = @(Get-Disk | ForEach-Object {
    $disk = $_
    $physical = Get-CimInstance -ClassName Win32_DiskDrive -Filter "Index = $($disk.Number)" -ErrorAction SilentlyContinue | Select-Object -First 1
    $volumes = @(Get-Partition -DiskNumber $disk.Number -ErrorAction SilentlyContinue | Get-Volume -ErrorAction SilentlyContinue)
    $model = if ($physical -and $physical.Model) { $physical.Model.Trim() } else { $disk.FriendlyName }
    $manufacturer = if ($physical -and $physical.Manufacturer) { $physical.Manufacturer.Trim() } else { 'Unknown' }
    $serial = if ($physical -and $physical.SerialNumber) { $physical.SerialNumber.Trim() } else { $disk.SerialNumber }
    [PSCustomObject]@{
        DeviceID = "\\.\PHYSICALDRIVE$($disk.Number)"
        Model = $model
        Manufacturer = $manufacturer
        SerialNumber = $serial
        Size = [long]$disk.Size
        BusType = [string]$disk.BusType
        MediaType = [string]$disk.MediaType
        IsReadOnly = [bool]$disk.IsReadOnly
        IsOffline = [bool]$disk.IsOffline
        IsSystem = [bool]$disk.IsSystem
        IsBoot = [bool]$disk.IsBoot
        HealthStatus = [string]$disk.HealthStatus
        OperationalStatus = @($disk.OperationalStatus | ForEach-Object { [string]$_ })
        DriveLetters = @($volumes | Where-Object DriveLetter | ForEach-Object { "$($_.DriveLetter):" })
        FileSystems = @($volumes | Where-Object FileSystem | ForEach-Object { [string]$_.FileSystem } | Select-Object -Unique)
    }
})
ConvertTo-Json -InputObject $disks -Depth 4 -Compress
"""


def windows_powershell_path() -> str | None:
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    candidate = os.path.join(
        system_root,
        "System32",
        "WindowsPowerShell",
        "v1.0",
        "powershell.exe",
    )
    return candidate if os.path.isfile(candidate) else None


def parse_windows_disk_output(windows_data: Any) -> List[Dict[str, Any]]:
    """Normalizes read-only Get-Disk output into the common storage-device schema."""
    if isinstance(windows_data, dict):
        windows_disks = [windows_data]
    elif isinstance(windows_data, list):
        windows_disks = windows_data
    else:
        return []

    devices: List[Dict[str, Any]] = []
    for disk in windows_disks:
        if not isinstance(disk, dict):
            continue

        name = str(disk.get("DeviceID") or "").strip()
        if not name:
            continue
        model = str(disk.get("Model") or "Unknown").strip()
        vendor = str(disk.get("Manufacturer") or "Unknown").strip()
        serial = str(disk.get("SerialNumber") or "Unknown").strip() or "Unknown"
        bus_type = str(disk.get("BusType") or "unknown").strip()
        media_type = str(disk.get("MediaType") or "").strip().lower()
        rota = 0 if media_type in {"ssd", "scm"} else 1 if media_type == "hdd" else None
        size_bytes = int(disk.get("Size") or 0)
        filesystems = disk.get("FileSystems") or []
        if isinstance(filesystems, str):
            filesystems = [filesystems]
        filesystems = [str(item).strip() for item in filesystems if str(item).strip()]
        drive_letters = disk.get("DriveLetters") or []
        if isinstance(drive_letters, str):
            drive_letters = [drive_letters]
        drive_letters = [str(item).strip() for item in drive_letters if str(item).strip()]
        statuses = disk.get("OperationalStatus") or []
        if isinstance(statuses, str):
            statuses = [statuses]
        status_text = ", ".join(str(item).strip() for item in statuses if str(item).strip())
        health_status = str(disk.get("HealthStatus") or "Unknown").strip()
        health_info = f"Health: {health_status}"
        if status_text:
            health_info = f"{health_info}; Status: {status_text}"

        item: Dict[str, Any] = {
            "device_id": generate_device_id(name, model, vendor),
            "name": name,
            "model": model,
            "manufacturer": vendor,
            "device_type": categorize_device_type(bus_type, "disk", model, name, rota),
            "capacity": format_capacity(size_bytes),
            "interface": categorize_interface(bus_type, name, model),
            "filesystem": ", ".join(filesystems) if filesystems else "unknown",
            "mount_point": ", ".join(drive_letters) if drive_letters else "Unmounted",
            "read_only": bool(disk.get("IsReadOnly", False)),
            "health_info": health_info,
            "raw_metadata": json.dumps(disk),
            "status": "inactive" if disk.get("IsOffline") else "active",
            "serial_number": serial,
            "discovery_source": "windows_powershell",
        }
        item["metadata_completeness"] = compute_metadata_completeness(item)
        item["capabilities_json"] = json.dumps(infer_device_capabilities(item))
        devices.append(item)

    return devices


def scan_system_devices() -> Tuple[List[Dict[str, Any]], bool, str]:
    """
    Executes read-only system device scanning using native platform utilities.
    Returns tuple of (detected_devices_list, platform_supported_flag, message).
    """
    current_os = platform.system()
    if current_os == "Windows":
        powershell_path = windows_powershell_path()
        if not powershell_path:
            return [], False, "Windows PowerShell is unavailable; no native storage devices were scanned."
        try:
            result = subprocess.run(
                [
                    powershell_path,
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    WINDOWS_SCAN_SCRIPT,
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=30,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if result.returncode:
                error = result.stderr.strip() or f"PowerShell exited with status {result.returncode}."
                return [], False, f"Failed to execute native Windows storage scan: {error}"
            windows_data = json.loads(result.stdout) if result.stdout.strip() else []
            devices = parse_windows_disk_output(windows_data)
            return devices, True, f"Successfully scanned {len(devices)} storage device(s) via Windows Storage."
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError, ValueError) as err:
            return [], False, f"Failed to execute native Windows storage scan: {err}"

    if current_os != "Linux" or not is_linux_supported():
        return (
            [],
            False,
            f"Native storage scanning is not supported on platform '{current_os}'. No mock devices were substituted.",
        )

    try:
        # Safe read-only command execution with fixed binary path and strict list arguments
        cmd = [LSBLK_PATH, "-J", "--tree", "-b", "-o", "NAME,MODEL,VENDOR,SERIAL,TYPE,SIZE,FSTYPE,MOUNTPOINTS,RO,TRAN,ROTA"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=True)
        lsblk_json = json.loads(res.stdout)
        devices = parse_lsblk_output(lsblk_json)
        return devices, True, f"Successfully scanned {len(devices)} storage device(s) via system utilities."
    except Exception as err:
        return [], False, f"Failed to execute native storage scan command: {str(err)}"


def get_mock_devices() -> List[Dict[str, Any]]:
    """Generates realistic mock storage devices for development & non-Linux platforms."""
    raw_items = [
        {
            "device_id": "DEV-NVME01",
            "name": "/dev/nvme0n1",
            "model": "Samsung SSD 980 PRO 1TB",
            "manufacturer": "Samsung",
            "device_type": "NVMe SSD",
            "capacity": "1.0 TB",
            "interface": "NVMe",
            "filesystem": "ext4",
            "mount_point": "/",
            "read_only": False,
            "health_info": "PASSED (Health: 99%)",
            "serial_number": "S67ANS0W102934X",
            "raw_metadata": json.dumps({
                "serial": "S67ANS0W102934X",
                "smart_status": "PASSED",
                "temperature": "34°C",
                "power_on_hours": 1420,
                "wear_level_pct": 4,
                "source_type": "mock",
            }),
            "status": "active",
            "discovery_source": "mock",
        },
        {
            "device_id": "DEV-SATA02",
            "name": "/dev/sda",
            "model": "WDC WD20EZAZ-00L9GB0",
            "manufacturer": "Western Digital",
            "device_type": "HDD",
            "capacity": "2.0 TB",
            "interface": "SATA",
            "filesystem": "ntfs",
            "mount_point": "/mnt/storage",
            "read_only": False,
            "health_info": "GOOD (Health: 100%)",
            "serial_number": "WD-WCC6Y7KP8L12",
            "raw_metadata": json.dumps({
                "serial": "WD-WCC6Y7KP8L12",
                "smart_status": "GOOD",
                "rotation_speed": 5400,
                "power_on_hours": 4820,
                "source_type": "mock",
            }),
            "status": "active",
            "discovery_source": "mock",
        },
        {
            "device_id": "DEV-USB03",
            "name": "/dev/sdb",
            "model": "Ultra USB 3.0 64GB",
            "manufacturer": "SanDisk",
            "device_type": "USB flash drive",
            "capacity": "64.0 GB",
            "interface": "USB",
            "filesystem": "vfat",
            "mount_point": "/media/evidence",
            "read_only": True,
            "health_info": "Unknown",
            "serial_number": "04018374628194",
            "raw_metadata": json.dumps({
                "serial": "04018374628194",
                "write_protected": True,
                "bus_type": "USB 3.0",
                "source_type": "mock",
            }),
            "status": "active",
            "discovery_source": "mock",
        },
        {
            "device_id": "DEV-SSD04",
            "name": "/dev/sdc",
            "model": "Crucial MX500 500GB",
            "manufacturer": "Crucial",
            "device_type": "SATA SSD",
            "capacity": "500.0 GB",
            "interface": "SATA",
            "filesystem": "exfat",
            "mount_point": "Unmounted",
            "read_only": False,
            "health_info": "PASSED (Health: 95%)",
            "serial_number": "2104E4B9C81F",
            "raw_metadata": json.dumps({
                "serial": "2104E4B9C81F",
                "smart_status": "PASSED",
                "wear_leveling_count": 95,
                "wear_level_pct": 5,
                "source_type": "mock",
            }),
            "status": "active",
            "discovery_source": "mock",
        },
    ]

    for item in raw_items:
        item["metadata_completeness"] = compute_metadata_completeness(item)
        item["capabilities_json"] = json.dumps(infer_device_capabilities(item))
    return raw_items
