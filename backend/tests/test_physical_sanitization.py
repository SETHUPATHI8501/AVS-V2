import json
import base64
import os
import pytest
import stat
import subprocess
from types import SimpleNamespace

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
    assert error_code == "UNSUPPORTED_MEDIA"
    assert "rotating HDD" in reason


def test_windows_ssd_is_rejected_without_using_hdd_clear(monkeypatch):
    monkeypatch.setattr(physical_sanitization.platform, "system", lambda: "Windows")
    monkeypatch.setattr(physical_sanitization, "_is_windows_admin", lambda: True)
    monkeypatch.setattr(
        physical_sanitization.subprocess,
        "run",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("erase command must not run")),
    )
    result, error_code, reason = run_windows_hdd_clear(
        device={
            "device_id": "DEV-SSD",
            "name": r"\\.\PHYSICALDRIVE2",
            "device_type": "NVMe SSD",
            "interface": "NVMe",
            "serial_number": "SSD-TEST-001",
            "discovery_source": "windows_powershell",
            "raw_metadata": json.dumps({"BusType": "NVMe", "MediaType": "SSD"}),
        },
        policy={
            "recommended_action": "Purge",
            "recommended_method": "NIST-800-88r2: Purge — NVMe Sanitize",
        },
        operator="operator",
        approver="approver",
        confirmed_serial="SSD-TEST-001",
        erase_confirmation="ERASE DEV-SSD",
        acknowledge_data_loss=True,
    )

    assert result is None
    assert error_code == "UNSUPPORTED_MEDIA"
    assert "rotating HDD" in reason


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
        "services.sanitization_service.erase_host_device",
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


def test_client_reported_usb_cannot_be_used_for_physical_sanitization(monkeypatch):
    monkeypatch.setenv("ASVRF_ALLOW_PHYSICAL_SANITIZATION", "true")

    def fail_if_called(**_):
        raise AssertionError("a client-reported target must never reach the host agent")

    monkeypatch.setattr("services.sanitization_service.erase_host_device", fail_if_called)

    job, allowed, reason = execute_sanitization_job(
        device_dict={
            "device_id": "LOCAL-TEST",
            "name": "USB test device",
            "device_type": "USB flash drive",
            "serial_number": "Unknown",
            "discovery_source": "client_local_agent",
            "read_only": False,
        },
        policy_decision={
            "recommended_method": "NIST-800-88r2: Destroy",
            "capability_compatible": True,
        },
        operator="operator",
        approver="approver",
        approved=True,
        approval_notes="Test only",
        confirmed_device_id="LOCAL-TEST",
        confirmed_device_node="USB test device",
        confirmed_device_serial="",
        erase_confirmation="ERASE LOCAL-TEST",
        acknowledge_data_loss=True,
        execution_mode="physical",
    )

    assert allowed is False
    assert job["execution_status"] == "blocked"
    assert job["error_code"] == "CLIENT_DEVICE_NOT_HOST_VERIFIED"
    assert "not a host-verified target" in reason


@pytest.mark.parametrize("bus_type", ["SATA", "USB"])
def test_supported_hdd_command_is_mocked_and_recorded_unverified(monkeypatch, bus_type):
    raw_metadata = {
        "DeviceID": r"\\.\PHYSICALDRIVE2",
        "BusType": bus_type,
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
        "interface": bus_type,
        "serial_number": "HDD-TEST-001",
        "discovery_source": "windows_powershell",
        "raw_metadata": json.dumps(raw_metadata),
    }
    calls = []

    monkeypatch.setattr(physical_sanitization.platform, "system", lambda: "Windows")
    monkeypatch.setattr(physical_sanitization, "_is_windows_admin", lambda: True)
    monkeypatch.setattr(physical_sanitization.os.path, "isfile", lambda _: True)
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
    assert base64.b64encode(b"HDD-TEST-001").decode("ascii") in script
    assert "HDD-TEST-001" not in script
    assert '"clean all"' in script


def test_linux_usb_hdd_clear_is_dispatched_only_after_fresh_identity_checks(monkeypatch):
    device = {
        "device_id": "DEV-USB-HDD",
        "name": "/dev/sdb",
        "device_type": "HDD",
        "interface": "USB",
        "serial_number": "USB-HDD-001",
        "discovery_source": "lsblk",
        "raw_metadata": json.dumps({"tran": "usb", "rota": 1, "ro": False}),
    }
    monkeypatch.setattr(physical_sanitization.platform, "system", lambda: "Linux")
    monkeypatch.setattr(physical_sanitization.os, "geteuid", lambda: 0, raising=False)
    monkeypatch.setattr(physical_sanitization, "scan_system_devices", lambda: ([device], True, "ok"))
    monkeypatch.setattr(physical_sanitization, "_linux_device_in_use", lambda _: (False, None))
    monkeypatch.setattr(physical_sanitization.os, "open", lambda *_: 23)
    monkeypatch.setattr(
        physical_sanitization.os,
        "fstat",
        lambda _: SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=0),
    )
    monkeypatch.setattr(physical_sanitization, "_linux_serial_for_fd", lambda _: "USB-HDD-001")
    monkeypatch.setattr(
        physical_sanitization,
        "_run_linux_hdd_clear",
        lambda *_: (
            {"execution_status": "physical_command_completed_unverified"},
            None,
            None,
        ),
    )
    monkeypatch.setattr(physical_sanitization.os, "close", lambda _: None)

    result, error_code, reason = physical_sanitization.run_linux_physical_sanitization(
        device=device,
        policy={
            "recommended_action": "Clear",
            "recommended_method": "NIST-800-88r2: Clear — Single-Pass Zero/Pattern Overwrite",
            "capability_compatible": True,
        },
        operator="operator",
        approver="approver",
        confirmed_serial="USB-HDD-001",
        erase_confirmation="ERASE DEV-USB-HDD",
        acknowledge_data_loss=True,
    )

    assert error_code is None
    assert reason is None
    assert result["execution_status"] == "physical_command_completed_unverified"


def test_linux_serial_lookup_reads_sysfs_for_open_block_device(monkeypatch):
    class FakeSysfsPath:
        def __init__(self, parts=()):
            self.parts = parts

        def __truediv__(self, part):
            return FakeSysfsPath(self.parts + (str(part),))

        def resolve(self, strict=False):
            return self

        @property
        def parents(self):
            return tuple(FakeSysfsPath(self.parts[:index]) for index in range(len(self.parts) - 1, -1, -1))

        def read_text(self, encoding):
            if self.parts[-1:] == ("serial",) and "8:16" in self.parts:
                return "HDD-TEST-001"
            raise OSError("serial not found")

    monkeypatch.setattr(
        physical_sanitization,
        "Path",
        lambda value: FakeSysfsPath(("sys", "dev", "block")) if value == "/sys/dev/block" else FakeSysfsPath(),
    )
    monkeypatch.setattr(
        physical_sanitization.os,
        "fstat",
        lambda _: SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=0),
    )
    monkeypatch.setattr(physical_sanitization.os, "major", lambda _: 8, raising=False)
    monkeypatch.setattr(physical_sanitization.os, "minor", lambda _: 16, raising=False)

    assert physical_sanitization._linux_serial_for_fd(23) == "HDD-TEST-001"


def test_linux_nvme_without_advertised_block_erase_is_rejected(monkeypatch):
    device = {
        "device_id": "DEV-NVME",
        "name": "/dev/nvme0n1",
        "device_type": "NVMe SSD",
        "interface": "NVMe",
        "serial_number": "NVME-001",
        "discovery_source": "lsblk",
        "raw_metadata": json.dumps({"tran": "nvme", "rota": 0, "ro": False}),
    }
    monkeypatch.setattr(physical_sanitization.platform, "system", lambda: "Linux")
    monkeypatch.setattr(physical_sanitization.os, "geteuid", lambda: 0, raising=False)
    monkeypatch.setattr(physical_sanitization, "scan_system_devices", lambda: ([device], True, "ok"))
    monkeypatch.setattr(physical_sanitization, "_linux_device_in_use", lambda _: (False, None))
    monkeypatch.setattr(physical_sanitization.os, "open", lambda *_: 23)
    monkeypatch.setattr(
        physical_sanitization.os,
        "fstat",
        lambda _: SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=0),
    )
    monkeypatch.setattr(physical_sanitization, "_linux_serial_for_fd", lambda _: "NVME-001")
    monkeypatch.setattr(physical_sanitization.os, "close", lambda _: None)
    monkeypatch.setattr(physical_sanitization.shutil, "which", lambda _: "/usr/sbin/nvme")
    calls = []

    def fake_run(command, **_):
        calls.append(command)
        if command[1] == "list-ns":
            return subprocess.CompletedProcess(command, 0, stdout='{"nsid_list": [1]}', stderr="")
        if command[1] == "list-ctrl":
            return subprocess.CompletedProcess(command, 0, stdout='{"ctrl_list": [0]}', stderr="")
        return subprocess.CompletedProcess(command, 0, stdout='{"sanicap": 0, "sn": "NVME-001"}', stderr="")

    monkeypatch.setattr(physical_sanitization.subprocess, "run", fake_run)
    result, error_code, reason = physical_sanitization.run_linux_physical_sanitization(
        device=device,
        policy={
            "recommended_action": "Purge",
            "recommended_method": "NIST-800-88r2: Purge — NVMe Sanitize Block Erase",
            "capability_compatible": True,
        },
        operator="operator",
        approver="approver",
        confirmed_serial="NVME-001",
        erase_confirmation="ERASE DEV-NVME",
        acknowledge_data_loss=True,
    )

    assert result is None
    assert error_code == "NVME_BLOCK_ERASE_UNSUPPORTED"
    assert "does not report Block Erase" in reason
    assert len(calls) == 3
    assert calls[2][1] == "id-ctrl"


def test_linux_sata_ssd_without_a_verified_adapter_fails_closed(monkeypatch):
    device = {
        "device_id": "DEV-SATA-SSD",
        "name": "/dev/sdb",
        "device_type": "SATA SSD",
        "interface": "SATA",
        "serial_number": "SSD-001",
        "discovery_source": "lsblk",
        "raw_metadata": json.dumps({"tran": "sata", "rota": 0, "ro": False}),
    }
    monkeypatch.setattr(physical_sanitization.platform, "system", lambda: "Linux")
    monkeypatch.setattr(physical_sanitization.os, "geteuid", lambda: 0, raising=False)
    monkeypatch.setattr(physical_sanitization, "scan_system_devices", lambda: ([device], True, "ok"))
    monkeypatch.setattr(
        physical_sanitization.os,
        "open",
        lambda *_: (_ for _ in ()).throw(AssertionError("unsupported SSD must not be opened")),
    )

    result, error_code, reason = physical_sanitization.run_linux_physical_sanitization(
        device=device,
        policy={
            "recommended_action": "Purge",
            "recommended_method": "NIST-800-88r2: Purge — ATA Enhanced Security Erase",
            "capability_compatible": True,
        },
        operator="operator",
        approver="approver",
        confirmed_serial="SSD-001",
        erase_confirmation="ERASE DEV-SATA-SSD",
        acknowledge_data_loss=True,
    )

    assert result is None
    assert error_code == "HARDWARE_SANITIZE_METHOD_UNSUPPORTED"
    assert "No overwrite fallback" in reason


def test_linux_hdd_clear_writes_exact_capacity_in_sector_aligned_chunks(monkeypatch):
    calls = []

    def fake_run(command, **_):
        calls.append(command)
        if command[1] == "--getsize64":
            return subprocess.CompletedProcess(command, 0, stdout=str(32 * 1024 * 1024 + 4096), stderr="")
        if command[1] == "--getss":
            return subprocess.CompletedProcess(command, 0, stdout="4096", stderr="")
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(physical_sanitization.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(physical_sanitization.subprocess, "run", fake_run)

    result, error_code, reason = physical_sanitization._run_linux_hdd_clear("/dev/sdb", 23)

    assert error_code is None
    assert reason is None
    assert result["execution_status"] == "physical_command_completed_unverified"
    writes = calls[2:]
    assert len(writes) == 2
    assert "count=2" in writes[0]
    assert "bs=16777216" in writes[0]
    assert "count=1" in writes[1]
    assert "bs=4096" in writes[1]
    assert "seek=8192" in writes[1]


def test_linux_target_backing_mounted_filesystem_is_rejected(monkeypatch):
    calls = []

    def fake_run(command, **_):
        calls.append(command)
        if command[0].endswith("findmnt"):
            return subprocess.CompletedProcess(command, 0, stdout="/dev/sdb1\n", stderr="")
        if command[0].endswith("lsblk"):
            return subprocess.CompletedProcess(command, 0, stdout="/dev/sdb1\n/dev/sdb\n", stderr="")
        raise AssertionError("active swap inspection should not run after a mounted target is found")

    monkeypatch.setattr(physical_sanitization.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(physical_sanitization.subprocess, "run", fake_run)

    in_use, reason = physical_sanitization._linux_device_in_use("/dev/sdb")

    assert in_use is True
    assert "mounted filesystem" in reason
    assert len(calls) == 2


def test_physical_mode_uses_authenticated_host_agent(monkeypatch):
    monkeypatch.setenv("ASVRF_ALLOW_PHYSICAL_SANITIZATION", "true")
    calls = []

    def fake_agent(payload):
        calls.append(payload)
        return {
            "allowed": True,
            "result": {
                "execution_status": "physical_command_completed_unverified",
                "command_preview": "mocked host operation",
                "tool_name": "ASVRF Host Sanitizer Agent",
                "tool_version": "1.0.0",
                "error_code": None,
                "execution_log": "Mocked; no hardware command ran.",
            },
            "error_code": None,
            "reason": None,
        }

    monkeypatch.setattr("services.sanitization_service.erase_host_device", fake_agent)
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
            "recommended_action": "Clear",
            "recommended_method": "NIST-800-88r2: Clear — Single-Pass Zero/Pattern Overwrite",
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

    assert allowed is True
    assert reason is None
    assert job["execution_status"] == "physical_command_completed_unverified"
    assert calls[0]["device_id"] == "DEV-HDD"
    assert calls[0]["serial_number"] == "HDD-TEST-001"
