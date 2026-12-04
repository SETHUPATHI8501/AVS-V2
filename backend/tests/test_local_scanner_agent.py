import hashlib
import json
import os
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from local_scanner_agent import main as local_scanner


PAIRING_TOKEN = "test-pairing-token"
AUTH_HEADERS = {"Authorization": f"Bearer {PAIRING_TOKEN}"}


def _usb_device(mount_point):
    return {
        "device_id": "DEV-USB-TEST",
        "name": "USB test drive",
        "model": "Test USB",
        "device_type": "USB flash drive",
        "interface": "USB",
        "capacity": "1 GB",
        "filesystem": "testfs",
        "mount_point": str(mount_point),
        "raw_metadata": json.dumps({"mountpoints": [str(mount_point)]}),
    }


def test_local_scanner_requires_pairing_token(monkeypatch):
    monkeypatch.setattr(local_scanner, "PAIRING_TOKEN", PAIRING_TOKEN)

    with TestClient(local_scanner.app) as client:
        response = client.get("/v1/health")

    assert response.status_code == 401


def test_device_list_contains_only_usb_storage(monkeypatch, tmp_path):
    monkeypatch.setattr(local_scanner, "PAIRING_TOKEN", PAIRING_TOKEN)
    usb = _usb_device(tmp_path)
    internal = {
        **usb,
        "device_id": "DEV-INTERNAL",
        "interface": "SATA",
        "device_type": "HDD",
    }
    monkeypatch.setattr(
        local_scanner,
        "scan_system_devices",
        lambda: ([internal, usb], True, "two devices"),
    )
    monkeypatch.setattr(local_scanner.platform, "system", lambda: "Linux")

    with TestClient(local_scanner.app) as client:
        response = client.get("/v1/devices", headers=AUTH_HEADERS)

    assert response.status_code == 200
    assert [device["device_id"] for device in response.json()["devices"]] == ["DEV-USB-TEST"]


def test_hash_endpoint_streams_read_only_sha256_results(monkeypatch, tmp_path):
    monkeypatch.setattr(local_scanner, "PAIRING_TOKEN", PAIRING_TOKEN)
    monkeypatch.setattr(local_scanner.platform, "system", lambda: "Linux")
    content = b"temporary test evidence only"
    test_file = tmp_path / "sample.txt"
    test_file.write_bytes(content)
    monkeypatch.setattr(
        local_scanner,
        "scan_system_devices",
        lambda: ([_usb_device(tmp_path)], True, "one USB device"),
    )

    with TestClient(local_scanner.app) as client:
        response = client.post(
            "/v1/devices/DEV-USB-TEST/hash",
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 200
    events = [json.loads(line) for line in response.text.splitlines()]
    file_event = next(event for event in events if event["type"] == "file")
    complete_event = next(event for event in events if event["type"] == "complete")
    assert file_event["path"] == "sample.txt"
    assert file_event["sha256"] == hashlib.sha256(content).hexdigest()
    assert complete_event["summary"]["files_hashed"] == 1
    assert complete_event["summary"]["bytes_hashed"] == len(content)
    assert test_file.read_bytes() == content
