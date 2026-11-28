import json
from typing import Any, Dict, List


def evaluate_evidence_quality(
    case_device_id: str,
    evidence_items: List[Dict[str, Any]],
    latest_job: Dict[str, Any] | None,
    latest_verification: Dict[str, Any] | None,
    latest_policy: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """
    M6 — Evidence Integrity & Quality Hard Gates (G1-G5).
    Evaluates hash validity, provenance, coverage/completeness, identity consistency,
    sanitization verification, and contradictions. Hard gates CANNOT be bypassed by averages.
    """
    failed_gates: List[str] = []
    contradiction_flags: List[str] = []
    limitations_list: List[str] = []

    if not evidence_items:
        return {
            "hash_valid": False,
            "provenance_complete": False,
            "acquisition_completeness": 0.0,
            "coverage_pct": 0.0,
            "identity_consistent": False,
            "sanitization_verified": bool(latest_verification and latest_verification.get("outcome") == "passed"),
            "contradiction_flags": ["NO_FORENSIC_EVIDENCE_ACQUIRED"],
            "hard_gate_status": "INSUFFICIENT_EVIDENCE",
            "failed_gates": ["G2_PROVENANCE_ABSENT", "G3_COVERAGE_BELOW_MINIMUM"],
            "limitations": "No forensic evidence items have been acquired for this case.",
        }

    hash_valid = all(bool(item.get("hash_verified", False)) for item in evidence_items)
    provenance_complete = all(bool(item.get("provenance_complete", False)) for item in evidence_items)
    max_coverage = max(float(item.get("coverage_pct", 0.0) or 0.0) for item in evidence_items)
    acq_completeness = round(min(max_coverage / 100.0, 1.0), 3)
    identity_consistent = all(
        str(item.get("device_id", "")).strip() == str(case_device_id).strip()
        for item in evidence_items
    )

    if latest_job and str(latest_job.get("device_id", "")).strip() != str(case_device_id).strip():
        identity_consistent = False
    if latest_verification and str(latest_verification.get("device_id", "")).strip() != str(case_device_id).strip():
        identity_consistent = False

    exec_ok = bool(latest_job and latest_job.get("execution_status") == "completed")
    verif_ok = bool(latest_verification and latest_verification.get("outcome") == "passed")
    sanitization_verified = exec_ok and verif_ok

    total_recovered = sum(int(item.get("recovered_artifact_count", 0) or 0) for item in evidence_items)
    total_sigs = 0
    for item in evidence_items:
        raw_hits = item.get("signature_hits_json")
        if isinstance(raw_hits, str) and raw_hits.strip():
            try:
                total_sigs += len(json.loads(raw_hits))
            except Exception:
                pass

    # Contradiction detection
    if not identity_consistent:
        contradiction_flags.append("DEVICE_IDENTITY_MISMATCH")
    if verif_ok and (total_recovered > 0 or total_sigs > 0):
        contradiction_flags.append("VERIFICATION_PASSED_BUT_ARTIFACTS_RECOVERED")
    if latest_policy and latest_policy.get("recommended_action") == "Destroy" and exec_ok and (total_recovered > 0 or total_sigs > 0):
        contradiction_flags.append("DESTRUCTION_RECORDED_BUT_ARTIFACTS_PRESENT")
    if max_coverage < 60.0 and total_recovered == 0:
        limitations_list.append(
            f"Negative artifact finding under partial coverage ({max_coverage:.1f}%) is NOT evidence of irrecoverability."
        )

    # Hard Gate checks (G1-G5)
    if not identity_consistent:
        failed_gates.append("G1_IDENTITY_CONFLICT")
    if not hash_valid:
        failed_gates.append("G2_HASH_INVALID")
    if not provenance_complete:
        failed_gates.append("G2_PROVENANCE_ABSENT")
    if acq_completeness < 0.60 or max_coverage < 60.0:
        failed_gates.append("G3_COVERAGE_BELOW_MINIMUM")
    if not sanitization_verified:
        failed_gates.append("G4_SANITIZATION_NOT_VERIFIED")
    if contradiction_flags:
        failed_gates.append("G5_CONTRADICTORY_EVIDENCE")

    if any(g in failed_gates for g in ("G2_HASH_INVALID", "G2_PROVENANCE_ABSENT", "G3_COVERAGE_BELOW_MINIMUM")):
        hard_gate_status = "INSUFFICIENT_EVIDENCE"
    elif any(g in failed_gates for g in ("G1_IDENTITY_CONFLICT", "G5_CONTRADICTORY_EVIDENCE")):
        hard_gate_status = "REVIEW_REQUIRED"
    elif "G4_SANITIZATION_NOT_VERIFIED" in failed_gates:
        hard_gate_status = "SANITIZATION_NOT_VERIFIED"
    else:
        hard_gate_status = "GATES_PASSED"

    if not limitations_list:
        limitations_list.append(
            f"All minimum quality gates evaluated across {len(evidence_items)} evidence item(s) at {max_coverage:.1f}% coverage."
        )

    return {
        "hash_valid": hash_valid,
        "provenance_complete": provenance_complete,
        "acquisition_completeness": acq_completeness,
        "coverage_pct": round(max_coverage, 2),
        "identity_consistent": identity_consistent,
        "sanitization_verified": sanitization_verified,
        "contradiction_flags": contradiction_flags,
        "hard_gate_status": hard_gate_status,
        "failed_gates": failed_gates,
        "limitations": " ".join(limitations_list),
    }
