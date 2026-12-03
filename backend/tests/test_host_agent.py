import os
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from host_agent import main as host_agent


def test_host_agent_requires_bearer_token(monkeypatch):
    monkeypatch.setenv("ASVRF_SANITIZER_AGENT_TOKEN", "a" * 40)
    with TestClient(host_agent.app) as client:
        response = client.get("/v1/scan")

    assert response.status_code == 401


def test_host_agent_scan_returns_host_inventory(monkeypatch):
    monkeypatch.setenv("ASVRF_SANITIZER_AGENT_TOKEN", "a" * 40)
    monkeypatch.setattr(
        host_agent,
        "scan_system_devices",
        lambda: ([{"device_id": "DEV-TEST"}], True, "one device"),
    )
    with TestClient(host_agent.app) as client:
        response = client.get("/v1/scan", headers={"Authorization": f"Bearer {'a' * 40}"})

    assert response.status_code == 200
    assert response.json()["devices"] == [{"device_id": "DEV-TEST"}]


def test_host_agent_erase_revalidates_exact_identity_and_delegates(monkeypatch):
    monkeypatch.setenv("ASVRF_SANITIZER_AGENT_TOKEN", "a" * 40)
    device = {
        "device_id": "DEV-HDD",
        "name": r"\\.\PHYSICALDRIVE2",
        "serial_number": "TEST-SERIAL",
    }
    monkeypatch.setattr(host_agent, "scan_system_devices", lambda: ([device], True, "ok"))
    monkeypatch.setattr(host_agent.platform, "system", lambda: "Windows")
    calls = []

    def fake_erase(**kwargs):
        calls.append(kwargs)
        return {"execution_status": "physical_command_completed_unverified"}, None, None

    monkeypatch.setattr(host_agent, "run_windows_hdd_clear", fake_erase)
    payload = {
        "device_id": "DEV-HDD",
        "device_node": r"\\.\PHYSICALDRIVE2",
        "serial_number": "TEST-SERIAL",
        "recommended_action": "Clear",
        "recommended_method": "NIST-800-88r2: Clear",
        "capability_compatible": True,
        "operator": "operator",
        "approver": "approver",
        "erase_confirmation": "ERASE DEV-HDD",
        "acknowledge_data_loss": True,
    }
    with TestClient(host_agent.app) as client:
        response = client.post(
            "/v1/erase",
            headers={"Authorization": f"Bearer {'a' * 40}"},
            json=payload,
        )

    assert response.status_code == 200
    assert response.json()["allowed"] is True
    assert len(calls) == 1
    assert calls[0]["device"] == device


def test_host_agent_rejects_stale_device_before_dispatch(monkeypatch):
    monkeypatch.setenv("ASVRF_SANITIZER_AGENT_TOKEN", "a" * 40)
    monkeypatch.setattr(
        host_agent,
        "scan_system_devices",
        lambda: ([{"device_id": "DEV-OTHER"}], True, "ok"),
    )
    monkeypatch.setattr(
        host_agent,
        "run_windows_hdd_clear",
        lambda **_: (_ for _ in ()).throw(AssertionError("erase must not be dispatched")),
    )
    payload = {
        "device_id": "DEV-HDD",
        "device_node": r"\\.\PHYSICALDRIVE2",
        "serial_number": "TEST-SERIAL",
        "recommended_action": "Clear",
        "recommended_method": "NIST-800-88r2: Clear",
        "capability_compatible": True,
        "operator": "operator",
        "approver": "approver",
        "erase_confirmation": "ERASE DEV-HDD",
        "acknowledge_data_loss": True,
    }
    with TestClient(host_agent.app) as client:
        response = client.post(
            "/v1/erase",
            headers={"Authorization": f"Bearer {'a' * 40}"},
            json=payload,
        )

    assert response.status_code == 200
    assert response.json()["allowed"] is False
    assert response.json()["error_code"] == "LIVE_TARGET_MISMATCH"
