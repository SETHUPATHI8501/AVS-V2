import os
import random
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from services.physical_sanitization import run_windows_hdd_clear

TEST_SANDBOX_DIR = Path(__file__).resolve().parent.parent / "test_media_sandbox"


def execute_sanitization_job(
    device_dict: Dict[str, Any],
    policy_decision: Dict[str, Any],
    operator: str,
    approver: str | None,
    approved: bool,
    approval_notes: str | None,
    confirmed_device_id: str | None,
    confirmed_device_node: str | None,
    confirmed_device_serial: str | None = None,
    erase_confirmation: str | None = None,
    acknowledge_data_loss: bool = False,
    execution_mode: str = "dry_run",
    test_file_path: str | None = None,
    simulate_failure: bool = False,
) -> tuple[Dict[str, Any], bool, str | None]:
    """
    Executes an approved plan behind authorization and target-confirmation gates.
    Physical mode is restricted to guarded Windows HDD Clear; it never claims read-back verification.
    Returns (job_record_dict, allowed_flag, block_reason).
    """
    job_id = f"JOB-{uuid.uuid4().hex[:10].upper()}"
    target_dev_id = device_dict["device_id"]
    target_node = device_dict["name"]
    method = policy_decision["recommended_method"]

    # Gate 1: Explicit operator/approver authorization
    if not approved or not approver or not approver.strip():
        reason = "BLOCKED: Explicit human approval and approver identity are required before execution."
        return (
            {
                "job_id": job_id,
                "approved_method": method,
                "operator": operator,
                "approver": approver,
                "approval_timestamp": None,
                "approval_notes": approval_notes or "",
                "target_confirmed": False,
                "confirmed_device_id": confirmed_device_id,
                "confirmed_device_node": confirmed_device_node,
                "execution_mode": execution_mode,
                "command_preview": "BLOCKED_BEFORE_DISPATCH",
                "tool_name": "asvrf-sanitizer-adapter",
                "tool_version": "1.0.0",
                "execution_status": "blocked",
                "error_code": "AUTH_APPROVAL_REQUIRED",
                "execution_log": reason,
                "completed_at": datetime.now(timezone.utc),
            },
            False,
            reason,
        )

    # Gate 2: Second matching target-device confirmation
    id_match = (confirmed_device_id or "").strip() == target_dev_id
    node_match = (confirmed_device_node or "").strip() == target_node
    if not (id_match and node_match):
        reason = (
            f"BLOCKED: Target-device confirmation mismatch. Expected device_id='{target_dev_id}' "
            f"and device_node='{target_node}', got device_id='{confirmed_device_id}' and node='{confirmed_device_node}'."
        )
        return (
            {
                "job_id": job_id,
                "approved_method": method,
                "operator": operator,
                "approver": approver.strip(),
                "approval_timestamp": datetime.now(timezone.utc),
                "approval_notes": approval_notes or "",
                "target_confirmed": False,
                "confirmed_device_id": confirmed_device_id,
                "confirmed_device_node": confirmed_device_node,
                "execution_mode": execution_mode,
                "command_preview": "BLOCKED_TARGET_MISMATCH",
                "tool_name": "asvrf-sanitizer-adapter",
                "tool_version": "1.0.0",
                "execution_status": "blocked",
                "error_code": "TARGET_CONFIRMATION_MISMATCH",
                "execution_log": reason,
                "completed_at": datetime.now(timezone.utc),
            },
            False,
            reason,
        )

    # Gate 3: Policy compatibility / write-block check
    incompatible = not policy_decision.get("capability_compatible", True)
    read_only_write_attempt = bool(device_dict.get("read_only")) and execution_mode != "dry_run"
    if incompatible or read_only_write_attempt:
        reason = (
            "BLOCKED: Policy marks device capabilities incompatible."
            if incompatible
            else "BLOCKED: Write-capable execution is prohibited for a read-only device."
        )
        return (
            {
                "job_id": job_id,
                "approved_method": method,
                "operator": operator,
                "approver": approver.strip(),
                "approval_timestamp": datetime.now(timezone.utc),
                "approval_notes": approval_notes or "",
                "target_confirmed": True,
                "confirmed_device_id": confirmed_device_id,
                "confirmed_device_node": confirmed_device_node,
                "execution_mode": execution_mode,
                "command_preview": "BLOCKED_INCOMPATIBLE_TARGET",
                "tool_name": "asvrf-sanitizer-adapter",
                "tool_version": "1.0.0",
                "execution_status": "blocked",
                "error_code": "CAPABILITY_INCOMPATIBLE",
                "execution_log": reason,
                "completed_at": datetime.now(timezone.utc),
            },
            False,
            reason,
        )

    now = datetime.now(timezone.utc)
    if execution_mode == "physical":
        if os.getenv("ASVRF_ALLOW_PHYSICAL_SANITIZATION", "").casefold() != "true":
            reason = "BLOCKED: Physical sanitization is disabled by the runtime configuration."
            return (
                {
                    "job_id": job_id,
                    "approved_method": method,
                    "operator": operator,
                    "approver": approver.strip(),
                    "approval_timestamp": now,
                    "approval_notes": approval_notes or "",
                    "target_confirmed": True,
                    "confirmed_device_id": confirmed_device_id,
                    "confirmed_device_node": confirmed_device_node,
                    "execution_mode": execution_mode,
                    "command_preview": "BLOCKED_PHYSICAL_MODE_DISABLED",
                    "tool_name": "asvrf-sanitizer-adapter",
                    "tool_version": "1.0.0",
                    "execution_status": "blocked",
                    "error_code": "PHYSICAL_MODE_DISABLED",
                    "execution_log": reason,
                    "completed_at": now,
                },
                False,
                reason,
            )

        if simulate_failure:
            reason = "BLOCKED: Physical Clear cannot be combined with the simulation-only failure flag."
            return (
                {
                    "job_id": job_id,
                    "approved_method": method,
                    "operator": operator,
                    "approver": approver.strip(),
                    "approval_timestamp": now,
                    "approval_notes": approval_notes or "",
                    "target_confirmed": True,
                    "confirmed_device_id": confirmed_device_id,
                    "confirmed_device_node": confirmed_device_node,
                    "execution_mode": execution_mode,
                    "command_preview": "BLOCKED_SIMULATION_FLAG",
                    "tool_name": "asvrf-sanitizer-adapter",
                    "tool_version": "1.0.0",
                    "execution_status": "blocked",
                    "error_code": "SIMULATION_FLAG_NOT_ALLOWED",
                    "execution_log": reason,
                    "completed_at": now,
                },
                False,
                reason,
            )

        physical_result, physical_code, physical_reason = run_windows_hdd_clear(
            device=device_dict,
            policy=policy_decision,
            operator=operator,
            approver=approver.strip(),
            confirmed_serial=confirmed_device_serial,
            erase_confirmation=erase_confirmation,
            acknowledge_data_loss=acknowledge_data_loss,
        )
        if physical_result is None:
            reason = physical_reason or "BLOCKED: Physical Clear failed a safety check."
            return (
                {
                    "job_id": job_id,
                    "approved_method": method,
                    "operator": operator,
                    "approver": approver.strip(),
                    "approval_timestamp": now,
                    "approval_notes": approval_notes or "",
                    "target_confirmed": True,
                    "confirmed_device_id": confirmed_device_id,
                    "confirmed_device_node": confirmed_device_node,
                    "execution_mode": execution_mode,
                    "command_preview": "BLOCKED_PHYSICAL_CLEAR_SAFETY_CHECK",
                    "tool_name": "asvrf-sanitizer-adapter",
                    "tool_version": "1.0.0",
                    "execution_status": "blocked",
                    "error_code": physical_code,
                    "execution_log": reason,
                    "completed_at": now,
                },
                False,
                reason,
            )

        return (
            {
                "job_id": job_id,
                "approved_method": method,
                "operator": operator,
                "approver": approver.strip(),
                "approval_timestamp": now,
                "approval_notes": approval_notes or "",
                "target_confirmed": True,
                "confirmed_device_id": confirmed_device_id,
                "confirmed_device_node": confirmed_device_node,
                "execution_mode": execution_mode,
                "command_preview": physical_result["command_preview"],
                "tool_name": "Microsoft DiskPart",
                "tool_version": "Windows inbox",
                "execution_status": physical_result["execution_status"],
                "error_code": physical_result["error_code"],
                "execution_log": physical_result["execution_log"],
                "completed_at": now,
            },
            True,
            None,
        )

    command_preview = f"asvrf-adapter --mode={execution_mode} --target={target_dev_id} --method=\"{method}\""

    if simulate_failure:
        return (
            {
                "job_id": job_id,
                "approved_method": method,
                "operator": operator,
                "approver": approver.strip(),
                "approval_timestamp": now,
                "approval_notes": approval_notes or "",
                "target_confirmed": True,
                "confirmed_device_id": confirmed_device_id,
                "confirmed_device_node": confirmed_device_node,
                "execution_mode": execution_mode,
                "command_preview": command_preview,
                "tool_name": "asvrf-sanitizer-adapter",
                "tool_version": "1.0.0",
                "execution_status": "failed",
                "error_code": "ERR_CONTROLLER_TIMEOUT",
                "execution_log": f"[{now.isoformat()}] Execution aborted with ERR_CONTROLLER_TIMEOUT on {target_dev_id}.",
                "completed_at": now,
            },
            True,
            None,
        )

    log_lines = [
        f"[{now.isoformat()}] Approval verified by '{approver.strip()}'.",
        f"[{now.isoformat()}] Dual target confirmation passed for {target_dev_id} ({target_node}).",
        f"[{now.isoformat()}] Mode: {execution_mode}. Method: {method}.",
    ]

    if execution_mode == "controlled_test_file":
        TEST_SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
        safe_name = os.path.basename(test_file_path or f"{target_dev_id.lower()}_test_image.bin")
        target_file = (TEST_SANDBOX_DIR / safe_name).resolve()
        if TEST_SANDBOX_DIR.resolve() not in target_file.parents:
            raise ValueError("Controlled test file must remain inside test_media_sandbox.")
        size = target_file.stat().st_size if target_file.exists() else 4096
        target_file.write_bytes(b"\x00" * size)
        log_lines.append(f"[{now.isoformat()}] Zero-filled controlled test artifact '{target_file.name}' ({size} bytes).")
    else:
        log_lines.append(f"[{now.isoformat()}] Non-destructive {execution_mode} completed without modifying host disks.")

    return (
        {
            "job_id": job_id,
            "approved_method": method,
            "operator": operator,
            "approver": approver.strip(),
            "approval_timestamp": now,
            "approval_notes": approval_notes or "",
            "target_confirmed": True,
            "confirmed_device_id": confirmed_device_id,
            "confirmed_device_node": confirmed_device_node,
            "execution_mode": execution_mode,
            "command_preview": command_preview,
            "tool_name": "asvrf-sanitizer-adapter",
            "tool_version": "1.0.0",
            "execution_status": ("test_artifact_completed" if execution_mode == "controlled_test_file" else "dry_run_completed" if execution_mode == "dry_run" else "simulated_completed"),
            "error_code": None,
            "execution_log": "\n".join(log_lines),
            "completed_at": now,
        },
        True,
        None,
    )


def run_verification_procedure(
    job_dict: Dict[str, Any],
    verification_procedure: str,
    verified_by: str,
    simulate_outcome: str | None = None,
    coverage_pct: float | None = None,
) -> Dict[str, Any]:
    """
    Executes a separately documented verification procedure after sanitization.
    Explicitly separates execution completion from verification coverage and limitations.
    """
    exec_status = job_dict.get("execution_status", "unknown")
    execution_mode = job_dict.get("execution_mode", "unknown")
    physical_completion = (
        exec_status == "completed"
        and execution_mode == "physical"
        and job_dict.get("readback_verified") is True
    )

    if not physical_completion:
        # Dry-run, simulated, and test-artifact jobs cannot prove sanitization.
        outcome = "unknown"
        cov = 0.0
    else:
        if simulate_outcome:
            outcome = simulate_outcome
        else:
            outcome = "passed"

        if coverage_pct is not None:
            cov = float(coverage_pct)
        elif outcome == "passed" and verification_procedure == "full_readback_zero_check":
            cov = 100.0
        elif outcome == "passed":
            cov = 85.0
        elif outcome == "partial":
            cov = 55.0
        else:
            cov = 15.0
    sampled_sectors = int(cov * 256)
    limitations = (
        "Verification checks addressable logical sectors only; controller-remapped/over-provisioned NAND blocks "
        "require forensic acquisition and evidence-quality gating before assessing recovery risk."
    )
    if not physical_completion:
        limitations = (
            "No verified physical sanitization execution is recorded. Dry-run, simulated, and test-artifact "
            "jobs cannot establish erasure; verification outcome is unknown and coverage is zero. "
        ) + limitations
    if cov < 100.0:
        limitations += f" Partial verification coverage ({cov:.1f}%) leaves unverified regions."

    return {
        "job_id": job_dict["job_id"],
        "verification_procedure": verification_procedure,
        "outcome": outcome,
        "coverage_pct": round(cov, 2),
        "sampled_sectors": sampled_sectors,
        "limitations": limitations,
        "verified_by": verified_by,
    }
