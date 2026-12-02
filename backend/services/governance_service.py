import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from models import AuditEvent, Certificate

ML_BASE = os.path.join(os.path.dirname(__file__), "..", "ml")
MANIFEST_PATH = os.path.join(ML_BASE, "datasets", "provenance_manifest.json")
ADFI_REPORT_PATH = os.path.join(ML_BASE, "reports", "adfi_evaluation_report.json")
EAFRA_REPORT_PATH = os.path.join(ML_BASE, "reports", "eafra_evaluation_report.json")
POLICY_REPORT_PATH = os.path.join(ML_BASE, "reports", "policy_evaluation_report.json")


def record_audit_event(
    db: Session,
    actor: str,
    action: str,
    target_type: str,
    target_id: str,
    details: Dict[str, Any],
    case_id: str | None = None,
) -> AuditEvent:
    """Appends an immutable SHA-256 hashed audit event to the governance trail."""
    event_id = f"AUD-{uuid.uuid4().hex[:12].upper()}"
    details_json = json.dumps(details, sort_keys=True, default=str)
    prev = db.query(AuditEvent).order_by(AuditEvent.id.desc()).first()
    prev_hash = prev.event_hash if prev else "GENESIS"
    payload = f"{prev_hash}|{event_id}|{case_id}|{actor}|{action}|{target_type}|{target_id}|{details_json}"
    event_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()

    evt = AuditEvent(
        event_id=event_id,
        case_id=case_id,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details_json=details_json,
        event_hash=event_hash,
    )
    db.add(evt)
    db.commit()
    db.refresh(evt)
    return evt


def generate_case_certificate(
    db: Session,
    case_obj: Any,
    device_obj: Any,
    policy_obj: Any | None,
    job_obj: Any | None,
    verif_obj: Any | None,
    evidence_objs: List[Any],
    quality_obj: Any | None,
    risk_obj: Any | None,
    issued_by: str = "asvrf-governance",
) -> Certificate:
    """
    M9 — Generates a traceable evidence-linked platform report/certificate.
    Explicitly separates execution completion, sanitization verification, forensic assessment,
    and AI risk estimate, and states that this is a platform record, not external compliance certification.
    """
    cert_id = f"ASVRF-CERT-{uuid.uuid4().hex[:10].upper()}"

    exec_summary = (
        f"Job {job_obj.job_id}: status={job_obj.execution_status}, mode={job_obj.execution_mode}, "
        f"method={job_obj.approved_method}, approver={job_obj.approver}, target_confirmed={job_obj.target_confirmed}."
        if job_obj
        else "Execution has not been performed."
    )
    verif_summary = (
        f"Procedure={verif_obj.verification_procedure}, outcome={verif_obj.outcome}, "
        f"coverage={verif_obj.coverage_pct}%, sampled_sectors={verif_obj.sampled_sectors}."
        if verif_obj
        else "Sanitization verification has not been recorded."
    )
    if evidence_objs:
        simulated_manifests = [
            item for item in evidence_objs if item.tool_name == "asvrf-simulated-manifest"
        ]
        acquired_items = [item for item in evidence_objs if item not in simulated_manifests]
        if simulated_manifests and not acquired_items:
            forensic_summary = (
                f"{len(simulated_manifests)} simulated evidence manifest(s) recorded; no source media was read; "
                f"hard_gate_status={quality_obj.hard_gate_status if quality_obj else 'NOT_EVALUATED'}."
            )
        else:
            forensic_summary = (
                f"{len(acquired_items)} evidence item(s) acquired and "
                f"{len(simulated_manifests)} simulated manifest(s) recorded; "
                f"total_recovered_artifacts={sum(e.recovered_artifact_count for e in evidence_objs)}; "
                f"hard_gate_status={quality_obj.hard_gate_status if quality_obj else 'NOT_EVALUATED'}."
            )
    else:
        forensic_summary = "No forensic evidence items acquired."

    if risk_obj:
        if risk_obj.abstained:
            ai_summary = (
                f"Decision State: {risk_obj.decision_state} (ABSTAINED). "
                f"Reason: {risk_obj.abstention_reason}"
            )
        else:
            ai_summary = (
                f"Predicted Recovery Risk: {risk_obj.predicted_risk_class} "
                f"(Calibrated Confidence: {risk_obj.confidence * 100:.1f}%, "
                f"Decision State: {risk_obj.decision_state})."
            )
    else:
        ai_summary = "EAFRA risk assessment has not been executed."

    limitations = (
        "Platform Evidence Record Notice: This certificate is a traceable ASVRF operational/forensic record and "
        "does NOT constitute third-party NIST SP 800-88 Rev. 2 or ISO/IEC 27040:2024 compliance certification, "
        "nor an absolute guarantee of physical non-recoverability. "
        + (quality_obj.limitations if quality_obj else "")
        + " "
        + " ".join(
            item.limitations for item in evidence_objs
            if item.tool_name == "asvrf-simulated-manifest"
        )
    ).strip()

    evidence_refs = [
        {
            "evidence_id": e.evidence_id,
            "sha256": e.sha256_hash,
            "hash_verified": e.hash_verified,
            "scope": e.acquisition_scope,
            "simulated_manifest": e.tool_name == "asvrf-simulated-manifest",
        }
        for e in evidence_objs
    ]
    snapshot_payload = json.dumps(
        {
            "cert_id": cert_id,
            "case_id": case_obj.case_id,
            "device_id": device_obj.device_id,
            "exec": exec_summary,
            "verif": verif_summary,
            "forensic": forensic_summary,
            "ai": ai_summary,
            "evidence_refs": evidence_refs,
            "issued_at": datetime.now(timezone.utc).isoformat(),
        },
        sort_keys=True,
    )
    snapshot_hash = hashlib.sha256(snapshot_payload.encode("utf-8")).hexdigest()

    cert = Certificate(
        certificate_id=cert_id,
        case_id=case_obj.case_id,
        device_id=device_obj.device_id,
        snapshot_hash=snapshot_hash,
        execution_summary=exec_summary,
        verification_summary=verif_summary,
        forensic_summary=forensic_summary,
        ai_risk_summary=ai_summary,
        limitations=limitations,
        model_version=risk_obj.model_version if risk_obj else "N/A",
        policy_version=policy_obj.policy_version if policy_obj else "N/A",
        evidence_refs_json=json.dumps(evidence_refs),
        issued_by=issued_by,
    )
    db.add(cert)
    db.commit()
    db.refresh(cert)
    return cert


def load_research_benchmarks() -> Dict[str, Any]:
    """Loads versioned dataset provenance manifest and ADFI/EAFRA evaluation reports for M10 view."""
    def _read_json(path: str) -> Any:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        return None

    return {
        "provenance_manifest": _read_json(MANIFEST_PATH),
        "adfi_evaluation": _read_json(ADFI_REPORT_PATH),
        "policy_evaluation": _read_json(POLICY_REPORT_PATH),
        "eafra_evaluation": _read_json(EAFRA_REPORT_PATH),
    }
