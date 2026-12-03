import json
import base64
import subprocess

import services.physical_sanitization as physical_sanitization
from services.physical_sanitization import run_windows_hdd_clear
from services.sanitization_service import execute_sanitization_job, run_verification_procedure


def test_usb_flash_is_blocked_before_any_physical_command():
    result, error_code, reason = run_windows_hdd_clear(
        device={
            "device_id": "DEV-USB",
            "name": r"\\.\PHYSICALDRIVE1",
            "device_type": "USB flash drive",
            "interface": "USB",
            "serial_number": "USB-TEST-001",
            "discovery_source": "windows_powershell",
            "raw_metadata": json.dumps({"BusType": "USB", "MediaType": "HDD"}),
        },
        policy={
            "recommended_action": "Clear",
            "recommended_method": "NIST-800-88r2: Clear — Single-Pass Zero/Pattern Overwrite",
        },
        operator="operator",
        approver="approver",
        confirmed_serial="USB-TEST-001",
        erase_confirmation="ERASE DEV-USB",
        acknowledge_data_loss=True,
    )

    assert result is None
    assert error_code == "USB_SOFTWARE_ERASE_BLOCKED"
    assert "USB-connected media" in reason


def test_physical_command_without_readback_cannot_be_marked_verified():
    verification = run_verification_procedure(
        job_dict={
            "job_id": "JOB-TEST",
            "execution_status": "completed",
            "execution_mode": "physical",
        },
        verification_procedure="full_readback_zero_check",
        verified_by="verifier",
        simulate_outcome="passed",
        coverage_pct=100,
    )

    assert verification["outcome"] == "unknown"
    assert verification["coverage_pct"] == 0.0


def test_physical_mode_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("ASVRF_ALLOW_PHYSICAL_SANITIZATION", raising=False)

    def fail_if_called(**_):
        raise AssertionError("physical command must not run")

    monkeypatch.setattr(
        "services.sanitization_service.run_windows_hdd_clear",
        fail_if_called,
    )

    job, allowed, reason = execute_sanitization_job(
        device_dict={
            "device_id": "DEV-HDD",
            "name": r"\\.\PHYSICALDRIVE2",
            "device_type": "HDD",
            "interface": "SATA",
            "serial_number": "HDD-TEST-001",
            "discovery_source": "windows_powershell",
            "raw_metadata": "{}",
            "read_only": False,
        },
        policy_decision={
            "recommended_method": "Clear",
            "capability_compatible": True,
        },
        operator="operator",
        approver="approver",
        approved=True,
        approval_notes="Test only",
        confirmed_device_id="DEV-HDD",
        confirmed_device_node=r"\\.\PHYSICALDRIVE2",
        confirmed_device_serial="HDD-TEST-001",
        erase_confirmation="ERASE DEV-HDD",
        acknowledge_data_loss=True,
        execution_mode="physical",
    )

    assert allowed is False
    assert job["execution_status"] == "blocked"
    assert job["error_code"] == "PHYSICAL_MODE_DISABLED"
    assert "disabled by the runtime configuration" in reason


def test_supported_hdd_command_is_mocked_and_recorded_unverified(monkeypatch):
    raw_metadata = {
        "DeviceID": r"\\.\PHYSICALDRIVE2",
        "BusType": "SATA",
        "MediaType": "HDD",
        "IsSystem": False,
        "IsBoot": False,
        "IsReadOnly": False,
        "IsOffline": False,
    }
    device = {
        "device_id": "DEV-HDD",
        "name": r"\\.\PHYSICALDRIVE2",
        "device_type": "HDD",
        "interface": "SATA",
        "serial_number": "HDD-TEST-001",
        "discovery_source": "windows_powershell",
        "raw_metadata": json.dumps(raw_metadata),
    }
    calls = []

    monkeypatch.setattr(physical_sanitization.platform, "system", lambda: "Windows")
    monkeypatch.setattr(physical_sanitization, "_is_windows_admin", lambda: True)
    monkeypatch.setattr(
        physical_sanitization.shutil,
        "which",
        lambda name: rf"C:\Windows\System32\{name}",
    )
    monkeypatch.setattr(
        physical_sanitization,
        "scan_system_devices",
        lambda: ([{**device, "raw_metadata": json.dumps(raw_metadata)}], True, "ok"),
    )

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, stdout="DiskPart command completed", stderr="")

    monkeypatch.setattr(physical_sanitization.subprocess, "run", fake_run)
    result, error_code, reason = run_windows_hdd_clear(
        device=device,
        policy={
            "recommended_action": "Clear",
            "recommended_method": "NIST-800-88r2: Clear — Single-Pass Zero/Pattern Overwrite + Readback Verification",
        },
        operator="operator",
        approver="independent-approver",
        confirmed_serial="HDD-TEST-001",
        erase_confirmation="ERASE DEV-HDD",
        acknowledge_data_loss=True,
    )

    assert error_code is None
    assert reason is None
    assert result["execution_status"] == "physical_command_completed_unverified"
    assert "no independent read-back verification" in result["execution_log"]
    assert len(calls) == 1
    encoded_script = calls[0][0][-1]
    script = base64.b64decode(encoded_script).decode("utf-16le")
    assert "$diskNumber = 2" in script
    assert "Get-Disk -Number $diskNumber" in script
    assert "HDD-TEST-001" in script
    assert '"clean all"' in script
