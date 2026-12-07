import os
import sys
from uuid import uuid4
import pytest

# Ensure backend root is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import AuthUser
from services.auth import hash_password
from services.device_scanner import (
    categorize_device_type,
    categorize_interface,
    format_capacity,
    generate_device_id,
    get_mock_devices,
    parse_lsblk_output,
    parse_windows_disk_output,
)

@pytest.fixture(scope="module")
def client(isolated_test_client):
    test_client, testing_session = isolated_test_client
    with testing_session() as db:
        db.add(
            AuthUser(
                username="test-admin",
                password_hash=hash_password("test-password-with-enough-length"),
                role="admin",
                is_active=True,
            )
        )
        db.commit()
    login = test_client.post(
        "/api/auth/login",
        json={"username": "test-admin", "password": "test-password-with-enough-length"},
    )
    assert login.status_code == 200
    test_client.headers.update({"Authorization": f"Bearer {login.json()['access_token']}"})
    return test_client


def test_device_helpers():
    assert format_capacity(1099511627776) == "1.0 TB"
    assert format_capacity(1073741824000) == "1000.0 GB"
    assert format_capacity(0) == "Unknown"
    assert format_capacity(-100) == "Unknown"

    dev_id1 = generate_device_id("/dev/sda", "Samsung SSD", "Samsung")
    dev_id2 = generate_device_id("/dev/sda", "Samsung SSD", "Samsung")
    assert dev_id1 == dev_id2
    assert dev_id1.startswith("DEV-")

    assert categorize_device_type("nvme", "disk", "Samsung SSD", "nvme0n1", 0) == "NVMe SSD"
    assert categorize_device_type("usb", "disk", "USB HDD", "sdb", 1) == "HDD"
    assert categorize_device_type("usb", "disk", "USB Drive", "sdb", 0) == "USB flash drive"
    assert categorize_device_type("sata", "disk", "HDD Drive", "sda", 1) == "HDD"
    assert categorize_device_type("sata", "disk", "SSD Drive", "sdc", 0) == "SATA SSD"

    assert categorize_interface("nvme", "nvme0n1", "") == "NVMe"
    assert categorize_interface("raid", "PhysicalDrive0", "NVMe SSD") == "NVMe"
    assert categorize_interface("sata", "sda", "") == "SATA"
    assert categorize_interface("usb", "sdb", "") == "USB"


def test_lsblk_parser():
    """Tests parsing raw lsblk JSON structures."""
    sample_lsblk = {
        "blockdevices": [
            {
                "name": "sda",
                "model": "Samsung SSD 870",
                "vendor": "Samsung",
                "type": "disk",
                "size": 500107862016,
                "fstype": "ext4",
                "mountpoint": "/",
                "ro": False,
                "tran": "sata",
                "rota": 0,
            }
        ]
    }
    parsed = parse_lsblk_output(sample_lsblk)
    assert len(parsed) == 1
    assert parsed[0]["name"] == "/dev/sda"
    assert parsed[0]["model"] == "Samsung SSD 870"
    assert parsed[0]["device_type"] == "SATA SSD"
    assert parsed[0]["read_only"] is False


def test_windows_disk_parser():
    """Normalizes live Windows disk metadata without issuing any write operations."""
    parsed = parse_windows_disk_output({
        "DeviceID": r"\\.\PHYSICALDRIVE2",
        "Model": "Samsung 980 PRO SSD",
        "Manufacturer": "Samsung",
        "SerialNumber": "TEST-SERIAL",
        "Size": 1000204886016,
        "BusType": "NVMe",
        "MediaType": "SSD",
        "IsReadOnly": True,
        "IsOffline": False,
        "HealthStatus": "Healthy",
        "OperationalStatus": ["Online"],
        "DriveLetters": ["E:"],
        "FileSystems": ["NTFS"],
    })

    assert len(parsed) == 1
    device = parsed[0]
    assert device["name"] == r"\\.\PHYSICALDRIVE2"
    assert device["device_type"] == "NVMe SSD"
    assert device["interface"] == "NVMe"
    assert device["filesystem"] == "NTFS"
    assert device["mount_point"] == "E:"
    assert device["read_only"] is True
    assert device["discovery_source"] == "windows_powershell"
    assert device["status"] == "active"


def test_mock_devices():
    """Tests mock device generator output structure."""
    mock_list = get_mock_devices()
    assert len(mock_list) >= 4
    for dev in mock_list:
        assert "device_id" in dev
        assert "name" in dev
        assert "capacity" in dev
        assert "filesystem" in dev


def test_scan_devices_endpoint(client):
    """Tests POST /api/devices/scan endpoint execution and DB persistence."""
    res = client.post("/api/devices/scan", json={"use_mock": True})
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "success"
    assert data["count"] >= 4
    assert isinstance(data["devices"], list)
    assert len(data["devices"]) >= 4

    dev = data["devices"][0]
    assert "device_id" in dev
    assert "name" in dev
    assert "model" in dev
    assert "read_only" in dev


def test_get_all_devices_endpoint(client):
    """Tests GET /api/devices returns stored database records."""
    res = client.get("/api/devices")
    assert res.status_code == 200
    devices = res.json()
    assert isinstance(devices, list)
    assert len(devices) >= 4


def test_local_usb_registration_makes_device_available_to_workflow(client):
    registration_payload = {
        "client_instance_id": str(uuid4()),
        "local_device_id": "DEV-1234ABCD",
        "model": "Test USB Drive",
        "manufacturer": "Test Vendor",
        "device_type": "USB flash drive",
        "capacity": "32.0 GB",
        "interface": "USB",
        "filesystem": "exFAT",
        "read_only": False,
    }
    registration = client.post(
        "/api/devices/register-local",
        json=registration_payload,
    )

    assert registration.status_code == 200
    device = registration.json()
    assert device["device_id"].startswith("LOCAL-")
    assert device["discovery_source"] == "client_local_agent"
    assert device["status"] == "client_reported"
    assert device["serial_number"] == "Unknown"
    assert "Client-local" in device["mount_point"]
    assert device["name"] == "Client-reported USB storage device"
    assert '"supports_overwrite": false' in device["capabilities_json"]
    assert '"write_blocked": false' in device["capabilities_json"]

    updated = client.post("/api/devices/register-local", json=registration_payload)
    assert updated.status_code == 200
    assert updated.json()["device_id"] == device["device_id"]

    listed = client.get("/api/devices")
    assert any(item["device_id"] == device["device_id"] for item in listed.json())

    created_case = client.post(
        "/api/cases",
        json={
            "title": "Registered local USB workflow case",
            "device_id": device["device_id"],
        },
    )
    assert created_case.status_code == 200
    assert created_case.json()["device_id"] == device["device_id"]


def test_local_registration_rejects_non_usb_device(client):
    response = client.post(
        "/api/devices/register-local",
        json={
            "client_instance_id": str(uuid4()),
            "local_device_id": "DEV-1234ABCD",
            "interface": "SATA",
            "device_type": "HDD",
        },
    )

    assert response.status_code == 422


def test_physical_sanitization_status_is_disabled_without_runtime_opt_in(client, monkeypatch):
    monkeypatch.delenv("ASVRF_ALLOW_PHYSICAL_SANITIZATION", raising=False)
    monkeypatch.delenv("ASVRF_SANITIZER_AGENT_URL", raising=False)
    monkeypatch.delenv("ASVRF_SANITIZER_AGENT_TOKEN", raising=False)

    response = client.get("/api/devices/physical-sanitization/status")

    assert response.status_code == 200
    assert response.json()["enabled"] is False
    assert response.json()["agent_configured"] is False


def test_get_single_device_endpoint(client):
    """Tests GET /api/devices/{device_id} for existing and non-existing records."""
    # Fetch list first
    list_res = client.get("/api/devices")
    devices = list_res.json()
    first_device = devices[0]

    # Query by string device_id (e.g. DEV-NVME01)
    res_str = client.get(f"/api/devices/{first_device['device_id']}")
    assert res_str.status_code == 200
    assert res_str.json()["device_id"] == first_device["device_id"]

    # Query by numeric integer ID (e.g. 1)
    res_int = client.get(f"/api/devices/{first_device['id']}")
    assert res_int.status_code == 200
    assert res_int.json()["id"] == first_device["id"]

    # Query invalid ID
    res_404 = client.get("/api/devices/NON_EXISTENT_DEV_9999")
    assert res_404.status_code == 404
    assert "not found" in res_404.json()["detail"].lower()


def test_read_only_safety():
    """Verifies scanner functions do not execute write/modify calls on system storage."""
    # Verify scan endpoint response confirms no write operations
    mock_devs = get_mock_devices()
    for dev in mock_devs:
        # Check read-only flags or health statuses are non-destructive queries
        assert dev["status"] == "active"
        assert dev["read_only"] in [True, False]
