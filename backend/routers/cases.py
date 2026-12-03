import json
import uuid
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from models import (
    AuditEvent,
    AuthUser,
    Certificate,
    DeviceFingerprint,
    EafraRiskAssessment,
    EvidenceItem,
    EvidenceQuality,
    PolicyDecision,
    SanitizationCase,
    SanitizationJob,
    StorageDevice,
    VerificationRecord,
)
from schemas import (
    AuditEventRead,
    CaseBundleResponse,
    CertificateRead,
    EafraRiskAssessmentRead,
    EafraRiskRunRequest,
    EvidenceItemRead,
    EvidenceQualityRead,
    ForensicAcquireRequest,
    GenericInfoResponse,
    PolicyDecisionRead,
    PolicyPlanRequest,
    SanitizationCaseCreate,
    SanitizationCaseRead,
    SanitizationExecuteRequest,
    SanitizationJobRead,
    VerificationRecordRead,
    VerificationRunRequest,
)
from services.eafra_service import assess_recovery_risk_eafra
from services.evidence_quality_service import evaluate_evidence_quality
from services.forensics_service import acquire_forensic_evidence
from services.governance_service import (
    generate_case_certificate,
    load_research_benchmarks,
    record_audit_event,
)
from services.policy_engine import evaluate_sanitization_policy
from services.sanitization_service import execute_sanitization_job, run_verification_procedure
from services.auth import require_roles, verify_password

router = APIRouter(tags=["asvrf-workflow"])


def _get_device_or_404(db: Session, device_id: str) -> StorageDevice:
    dev = db.query(StorageDevice).filter(StorageDevice.device_id == device_id.strip()).first()
    if not dev and device_id.strip().isdigit():
        dev = db.query(StorageDevice).filter(StorageDevice.id == int(device_id.strip())).first()
    if not dev:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Storage device '{device_id}' not found. Scan devices in Module 1 first.",
        )
    return dev


def _get_case_or_404(db: Session, case_id: str) -> SanitizationCase:
    case_obj = db.query(SanitizationCase).filter(SanitizationCase.case_id == case_id.strip()).first()
    if not case_obj:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Case '{case_id}' was not found.",
        )
    return case_obj


def _device_to_dict(dev: StorageDevice) -> Dict[str, Any]:
    return {
        "device_id": dev.device_id,
        "name": dev.name,
        "model": dev.model,
        "manufacturer": dev.manufacturer,
        "device_type": dev.device_type,
        "capacity": dev.capacity,
        "interface": dev.interface,
        "filesystem": dev.filesystem,
        "mount_point": dev.mount_point,
        "read_only": dev.read_only,
        "health_info": dev.health_info,
        "raw_metadata": dev.raw_metadata,
        "serial_number": dev.serial_number,
        "discovery_source": dev.discovery_source,
        "capabilities_json": dev.capabilities_json,
        "metadata_completeness": dev.metadata_completeness,
    }


@router.post("/cases", response_model=SanitizationCaseRead)
def create_case(
    payload: SanitizationCaseCreate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("admin", "operator")),
):
    """Registers a new ASVRF sanitization & forensic risk assessment case bound to a scanned device."""
    device = _get_device_or_404(db, payload.device_id)
    case_id = f"CASE-{uuid.uuid4().hex[:8].upper()}"

    case_obj = SanitizationCase(
        case_id=case_id,
        title=payload.title.strip(),
        owner=payload.owner.strip(),
        purpose=payload.purpose.strip(),
        data_sensitivity=payload.data_sensitivity,
        disposition=payload.disposition,
        encryption_status=payload.encryption_status,
        device_id=device.device_id,
        status="registered",
    )
    db.add(case_obj)
    db.commit()
    db.refresh(case_obj)

    record_audit_event(
        db=db,
        actor=user.username,
        action="CASE_REGISTERED",
        target_type="SanitizationCase",
        target_id=case_obj.case_id,
        case_id=case_obj.case_id,
        details={
            "device_id": device.device_id,
            "sensitivity": payload.data_sensitivity,
            "disposition": payload.disposition,
            "encryption_status": payload.encryption_status,
        },
    )
    return case_obj


@router.get("/cases", response_model=List[SanitizationCaseRead])
def list_cases(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator", "approver", "auditor")),
):
    return db.query(SanitizationCase).order_by(SanitizationCase.id.desc()).all()


@router.get("/cases/{case_id}", response_model=CaseBundleResponse)
def get_case_bundle(
    case_id: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("admin", "operator", "approver", "auditor")),
):
    """Returns the complete traceable artifact bundle for a case."""
    case_obj = _get_case_or_404(db, case_id)
    device = db.query(StorageDevice).filter(StorageDevice.device_id == case_obj.device_id).first()
    fp = (
        db.query(DeviceFingerprint)
        .filter(DeviceFingerprint.device_id == case_obj.device_id)
        .order_by(DeviceFingerprint.id.desc())
        .first()
    )
    policy = (
        db.query(PolicyDecision)
        .filter(PolicyDecision.case_id == case_obj.case_id)
        .order_by(PolicyDecision.id.desc())
        .first()
    )
    jobs = (
        db.query(SanitizationJob)
        .filter(SanitizationJob.case_id == case_obj.case_id)
        .order_by(SanitizationJob.id.desc())
        .all()
    )
    verifs = (
        db.query(VerificationRecord)
        .filter(VerificationRecord.case_id == case_obj.case_id)
        .order_by(VerificationRecord.id.desc())
        .all()
    )
    evidences = (
        db.query(EvidenceItem)
        .filter(EvidenceItem.case_id == case_obj.case_id)
        .order_by(EvidenceItem.id.desc())
        .all()
    )
    quality = (
        db.query(EvidenceQuality)
        .filter(EvidenceQuality.case_id == case_obj.case_id)
        .order_by(EvidenceQuality.id.desc())
        .first()
    )
    risk = (
        db.query(EafraRiskAssessment)
        .filter(EafraRiskAssessment.case_id == case_obj.case_id)
        .order_by(EafraRiskAssessment.id.desc())
        .first()
    )
    cert = (
        db.query(Certificate)
        .filter(Certificate.case_id == case_obj.case_id)
        .order_by(Certificate.id.desc())
        .first()
    )
    audits = []
    if user.role in {"admin", "auditor"}:
        audits = (
            db.query(AuditEvent)
            .filter(AuditEvent.case_id == case_obj.case_id)
            .order_by(AuditEvent.id.desc())
            .all()
        )

    return CaseBundleResponse(
        case=case_obj,
        device=device,
        fingerprint=fp,
        policy_decision=policy,
        sanitization_jobs=jobs,
        verifications=verifs,
        evidence_items=evidences,
        evidence_quality=quality,
        risk_assessment=risk,
        certificate=cert,
        audit_events=audits,
    )


@router.post("/policy/plan", response_model=PolicyDecisionRead)
def plan_sanitization_policy(
    payload: PolicyPlanRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("admin", "operator", "approver")),
):
    """M3 — Generates a deterministic NIST SP 800-88 Rev. 2 sanitization policy decision."""
    case_obj = _get_case_or_404(db, payload.case_id)
    device = _get_device_or_404(db, case_obj.device_id)
    fp = (
        db.query(DeviceFingerprint)
        .filter(DeviceFingerprint.device_id == device.device_id)
        .order_by(DeviceFingerprint.id.desc())
        .first()
    )

    sensitivity = payload.override_sensitivity or case_obj.data_sensitivity
    disposition = payload.override_disposition or case_obj.disposition

    plan = evaluate_sanitization_policy(
        device_dict=_device_to_dict(device),
        data_sensitivity=sensitivity,
        disposition=disposition,
        encryption_status=case_obj.encryption_status,
        predicted_category=fp.predicted_category if fp else None,
    )

    record = PolicyDecision(
        case_id=case_obj.case_id,
        device_id=device.device_id,
        policy_version=plan["policy_version"],
        data_sensitivity=sensitivity,
        disposition=disposition,
        device_capabilities_json=json.dumps(plan["device_capabilities"]),
        recommended_action=plan["recommended_action"],
        recommended_method=plan["recommended_method"],
        capability_compatible=plan["capability_compatible"],
        unsupported_capabilities_json=json.dumps(plan["unsupported_capabilities"]),
        baseline_action=plan["baseline_action"],
        baseline_compatible=plan["baseline_compatible"],
        rationale=plan["rationale"],
        standards_reference=plan["standards_reference"],
        reviewer=user.username,
    )
    db.add(record)
    case_obj.status = "planned"
    db.commit()
    db.refresh(record)

    record_audit_event(
        db=db,
        actor=user.username,
        action="POLICY_PLANNED",
        target_type="PolicyDecision",
        target_id=str(record.id),
        case_id=case_obj.case_id,
        details={
            "recommended_action": record.recommended_action,
            "capability_compatible": record.capability_compatible,
            "baseline_action": record.baseline_action,
            "baseline_compatible": record.baseline_compatible,
        },
    )
    return record


@router.post("/sanitization/execute", response_model=SanitizationJobRead)
def execute_sanitization(
    payload: SanitizationExecuteRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("admin", "operator")),
):
    """
    M4 — Executes approved sanitization ONLY after explicit approval and matching target-device confirmation.
    Blocked attempts are persisted to SanitizationJob and AuditEvent and return HTTP 403.
    """
    case_obj = _get_case_or_404(db, payload.case_id)
    device = _get_device_or_404(db, case_obj.device_id)
    approver = payload.approver
    if payload.approved:
        approver_user = (
            db.query(AuthUser)
            .filter(
                AuthUser.username == (payload.approver or "").strip().casefold(),
                AuthUser.role == "approver",
                AuthUser.is_active.is_(True),
            )
            .first()
        )
        if approver_user is None or approver_user.username == user.username:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Approval requires a separate active approver account.",
            )
        if not payload.approver_password or not verify_password(
            payload.approver_password,
            approver_user.password_hash,
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Approver authentication failed.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        approver = approver_user.username

    policy = (
        db.query(PolicyDecision)
        .filter(PolicyDecision.case_id == case_obj.case_id)
        .order_by(PolicyDecision.id.desc())
        .first()
    )
    if not policy:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Policy planning (Module 3) must be completed before sanitization execution.",
        )

    policy_dict = {
        "recommended_action": policy.recommended_action,
        "recommended_method": policy.recommended_method,
        "capability_compatible": policy.capability_compatible,
    }
    job_dict, allowed, block_reason = execute_sanitization_job(
        device_dict=_device_to_dict(device),
        policy_decision=policy_dict,
        operator=user.username,
        approver=approver,
        approved=payload.approved,
        approval_notes=payload.approval_notes,
        confirmed_device_id=payload.confirmed_device_id,
        confirmed_device_node=payload.confirmed_device_node,
        confirmed_device_serial=payload.confirmed_device_serial,
        erase_confirmation=payload.erase_confirmation,
        acknowledge_data_loss=payload.acknowledge_data_loss,
        execution_mode=payload.execution_mode,
        test_file_path=payload.test_file_path,
        simulate_failure=payload.simulate_failure,
    )

    job = SanitizationJob(
        case_id=case_obj.case_id,
        device_id=device.device_id,
        policy_decision_id=policy.id,
        **job_dict,
    )
    db.add(job)
    if allowed:
        if job.execution_status == "failed":
            case_obj.status = "execution_failed"
    db.commit()
    db.refresh(job)

    record_audit_event(
        db=db,
        actor=user.username,
        action=(
            "SANITIZATION_BLOCKED" if not allowed
            else "SANITIZATION_DRY_RUN" if job.execution_mode == "dry_run"
            else "SANITIZATION_SIMULATED" if job.execution_mode == "simulated_adapter"
            else "SANITIZATION_PHYSICAL_CLEAR" if job.execution_mode == "physical"
            else "SANITIZATION_TEST_ARTIFACT"
        ),
        target_type="SanitizationJob",
        target_id=job.job_id,
        case_id=case_obj.case_id,
        details={
            "execution_status": job.execution_status,
            "error_code": job.error_code,
            "approver": job.approver,
            "target_confirmed": job.target_confirmed,
            "execution_mode": job.execution_mode,
        },
    )

    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=block_reason or "Sanitization execution blocked by safety gate.",
        )

    return job


@router.post("/sanitization/verify", response_model=VerificationRecordRead)
def verify_sanitization(
    payload: VerificationRunRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("admin", "approver")),
):
    """M4 — Executes separate verification procedure on a sanitization job."""
    case_obj = _get_case_or_404(db, payload.case_id)
    job_q = db.query(SanitizationJob).filter(SanitizationJob.case_id == case_obj.case_id)
    if payload.job_id:
        job_q = job_q.filter(SanitizationJob.job_id == payload.job_id)
    job = job_q.order_by(SanitizationJob.id.desc()).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No sanitization job found for case '{case_obj.case_id}'.",
        )

    verif_dict = run_verification_procedure(
        job_dict={"job_id": job.job_id, "execution_status": job.execution_status, "execution_mode": job.execution_mode},
        verification_procedure=payload.verification_procedure,
        verified_by=user.username,
        simulate_outcome=payload.simulate_outcome,
        coverage_pct=payload.coverage_pct,
    )
    verif = VerificationRecord(
        case_id=case_obj.case_id,
        device_id=job.device_id,
        **verif_dict,
    )
    db.add(verif)
    case_obj.status = "verified" if verif.outcome == "passed" else "verification_incomplete"
    db.commit()
    db.refresh(verif)

    record_audit_event(
        db=db,
        actor=user.username,
        action=(
            "SANITIZATION_VERIFIED" if verif.outcome == "passed"
            else "SANITIZATION_VERIFICATION_UNKNOWN" if verif.outcome == "unknown"
            else "SANITIZATION_VERIFICATION_FAILED"
        ),
        target_type="VerificationRecord",
        target_id=str(verif.id),
        case_id=case_obj.case_id,
        details={"job_id": job.job_id, "outcome": verif.outcome, "coverage_pct": verif.coverage_pct},
    )
    return verif


@router.post("/forensics/acquire", response_model=dict)
def acquire_forensics_and_evaluate_quality(
    payload: ForensicAcquireRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("admin", "operator")),
):
    """
    M5 + M6 — Acquires forensic evidence with SHA-256 provenance and immediately evaluates
    EvidenceQuality hard gates (G1-G5).
    """
    case_obj = _get_case_or_404(db, payload.case_id)
    target_device_id = payload.device_id or case_obj.device_id
    device = _get_device_or_404(db, target_device_id)

    ev_dict = acquire_forensic_evidence(
        case_id=case_obj.case_id,
        device_dict=_device_to_dict(device),
        source_path=payload.source_path,
        acquisition_scope=payload.acquisition_scope,
        coverage_pct=payload.coverage_pct,
        expected_sha256=payload.expected_sha256,
        force_hash_mismatch=payload.force_hash_mismatch,
        omit_provenance=payload.omit_provenance,
        recovered_artifact_count=payload.recovered_artifact_count,
        residual_nonzero_ratio=payload.residual_nonzero_ratio,
        signature_hits=payload.signature_hits,
        metadata_remnants_found=payload.metadata_remnants_found,
        unallocated_entropy=payload.unallocated_entropy,
        acquired_by=user.username,
    )

    ev_item = EvidenceItem(**ev_dict)
    db.add(ev_item)
    db.commit()
    db.refresh(ev_item)

    all_ev = db.query(EvidenceItem).filter(EvidenceItem.case_id == case_obj.case_id).all()
    latest_job = db.query(SanitizationJob).filter(SanitizationJob.case_id == case_obj.case_id).order_by(SanitizationJob.id.desc()).first()
    latest_verif = db.query(VerificationRecord).filter(VerificationRecord.case_id == case_obj.case_id).order_by(VerificationRecord.id.desc()).first()
    latest_policy = db.query(PolicyDecision).filter(PolicyDecision.case_id == case_obj.case_id).order_by(PolicyDecision.id.desc()).first()

    ev_dicts = [
        {
            "evidence_id": e.evidence_id,
            "device_id": e.device_id,
            "hash_verified": e.hash_verified,
            "provenance_complete": e.provenance_complete,
            "coverage_pct": e.coverage_pct,
            "recovered_artifact_count": e.recovered_artifact_count,
            "signature_hits_json": e.signature_hits_json,
        }
        for e in all_ev
    ]
    q_res = evaluate_evidence_quality(
        case_device_id=case_obj.device_id,
        evidence_items=ev_dicts,
        latest_job={"device_id": latest_job.device_id, "execution_status": latest_job.execution_status} if latest_job else None,
        latest_verification={"device_id": latest_verif.device_id, "outcome": latest_verif.outcome} if latest_verif else None,
        latest_policy={"recommended_action": latest_policy.recommended_action} if latest_policy else None,
    )

    quality_rec = EvidenceQuality(
        case_id=case_obj.case_id,
        hash_valid=q_res["hash_valid"],
        provenance_complete=q_res["provenance_complete"],
        acquisition_completeness=q_res["acquisition_completeness"],
        coverage_pct=q_res["coverage_pct"],
        identity_consistent=q_res["identity_consistent"],
        sanitization_verified=q_res["sanitization_verified"],
        contradiction_flags_json=json.dumps(q_res["contradiction_flags"]),
        hard_gate_status=q_res["hard_gate_status"],
        failed_gates_json=json.dumps(q_res["failed_gates"]),
        limitations=q_res["limitations"],
    )
    db.add(quality_rec)
    case_obj.status = "evidence_collected"
    db.commit()
    db.refresh(quality_rec)

    record_audit_event(
        db=db,
        actor=user.username,
        action="FORENSIC_EVIDENCE_ACQUIRED",
        target_type="EvidenceItem",
        target_id=ev_item.evidence_id,
        case_id=case_obj.case_id,
        details={
            "sha256_hash": ev_item.sha256_hash,
            "hash_verified": ev_item.hash_verified,
            "coverage_pct": ev_item.coverage_pct,
            "hard_gate_status": quality_rec.hard_gate_status,
            "failed_gates": q_res["failed_gates"],
        },
    )

    return {
        "evidence_item": EvidenceItemRead.model_validate(ev_item),
        "evidence_quality": EvidenceQualityRead.model_validate(quality_rec),
    }


@router.post("/risk/assess", response_model=EafraRiskAssessmentRead)
def run_eafra_risk_assessment(
    payload: EafraRiskRunRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("admin", "operator")),
):
    """
    M7 + M8 — Runs EAFRA hybrid fusion [P_RF(X), P_XGB(X), E, Q], enforces hard evidence gates,
    computes calibrated probabilities & SHAP attributions, and abstains if evidence is inadequate.
    """
    case_obj = _get_case_or_404(db, payload.case_id)
    device = _get_device_or_404(db, case_obj.device_id)
    policy = db.query(PolicyDecision).filter(PolicyDecision.case_id == case_obj.case_id).order_by(PolicyDecision.id.desc()).first()
    job = db.query(SanitizationJob).filter(SanitizationJob.case_id == case_obj.case_id).order_by(SanitizationJob.id.desc()).first()
    verif = db.query(VerificationRecord).filter(VerificationRecord.case_id == case_obj.case_id).order_by(VerificationRecord.id.desc()).first()
    evidences = db.query(EvidenceItem).filter(EvidenceItem.case_id == case_obj.case_id).all()

    ev_dicts = [
        {
            "evidence_id": e.evidence_id,
            "device_id": e.device_id,
            "acquisition_scope": e.acquisition_scope,
            "hash_verified": e.hash_verified,
            "provenance_complete": e.provenance_complete,
            "coverage_pct": e.coverage_pct,
            "recovered_artifact_count": e.recovered_artifact_count,
            "residual_nonzero_ratio": e.residual_nonzero_ratio,
            "signature_hits_json": e.signature_hits_json,
            "metadata_remnants_found": e.metadata_remnants_found,
            "unallocated_entropy": e.unallocated_entropy,
        }
        for e in evidences
    ]
    q_res = evaluate_evidence_quality(
        case_device_id=case_obj.device_id,
        evidence_items=ev_dicts,
        latest_job={"device_id": job.device_id, "execution_status": job.execution_status} if job else None,
        latest_verification={"device_id": verif.device_id, "outcome": verif.outcome} if verif else None,
        latest_policy={"recommended_action": policy.recommended_action} if policy else None,
    )

    risk_res = assess_recovery_risk_eafra(
        device_dict=_device_to_dict(device),
        case_dict={
            "case_id": case_obj.case_id,
            "data_sensitivity": case_obj.data_sensitivity,
            "disposition": case_obj.disposition,
            "encryption_status": case_obj.encryption_status,
        },
        policy_dict={
            "policy_version": policy.policy_version,
            "recommended_action": policy.recommended_action,
            "recommended_method": policy.recommended_method,
            "capability_compatible": policy.capability_compatible,
            "rationale": policy.rationale,
        } if policy else None,
        job_dict={"execution_status": job.execution_status} if job else None,
        verification_dict={"outcome": verif.outcome, "coverage_pct": verif.coverage_pct} if verif else None,
        evidence_items=ev_dicts,
        quality_dict=q_res,
        abstention_threshold=payload.abstention_confidence_threshold,
    )

    rec = EafraRiskAssessment(
        case_id=case_obj.case_id,
        device_id=device.device_id,
        **risk_res,
    )
    db.add(rec)
    case_obj.status = "assessed" if not rec.abstained else rec.decision_state.lower()
    db.commit()
    db.refresh(rec)

    record_audit_event(
        db=db,
        actor=user.username,
        action="EAFRA_RISK_ASSESSED",
        target_type="EafraRiskAssessment",
        target_id=str(rec.id),
        case_id=case_obj.case_id,
        details={
            "decision_state": rec.decision_state,
            "predicted_risk_class": rec.predicted_risk_class,
            "confidence": rec.confidence,
            "abstained": rec.abstained,
        },
    )
    return rec


@router.post("/certificates/issue/{case_id}", response_model=CertificateRead)
def issue_certificate(
    case_id: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("admin", "approver")),
):
    """M9 — Generates a traceable evidence-linked platform report/certificate."""
    case_obj = _get_case_or_404(db, case_id)
    device = _get_device_or_404(db, case_obj.device_id)
    policy = db.query(PolicyDecision).filter(PolicyDecision.case_id == case_obj.case_id).order_by(PolicyDecision.id.desc()).first()
    job = db.query(SanitizationJob).filter(SanitizationJob.case_id == case_obj.case_id).order_by(SanitizationJob.id.desc()).first()
    verif = db.query(VerificationRecord).filter(VerificationRecord.case_id == case_obj.case_id).order_by(VerificationRecord.id.desc()).first()
    evidences = db.query(EvidenceItem).filter(EvidenceItem.case_id == case_obj.case_id).all()
    quality = db.query(EvidenceQuality).filter(EvidenceQuality.case_id == case_obj.case_id).order_by(EvidenceQuality.id.desc()).first()
    risk = db.query(EafraRiskAssessment).filter(EafraRiskAssessment.case_id == case_obj.case_id).order_by(EafraRiskAssessment.id.desc()).first()

    cert = generate_case_certificate(
        db=db,
        case_obj=case_obj,
        device_obj=device,
        policy_obj=policy,
        job_obj=job,
        verif_obj=verif,
        evidence_objs=evidences,
        quality_obj=quality,
        risk_obj=risk,
        issued_by=user.username,
    )
    case_obj.status = "certified"
    db.commit()

    record_audit_event(
        db=db,
        actor=user.username,
        action="CERTIFICATE_ISSUED",
        target_type="Certificate",
        target_id=cert.certificate_id,
        case_id=case_obj.case_id,
        details={"snapshot_hash": cert.snapshot_hash},
    )
    return cert


@router.get("/certificates/{certificate_id}", response_model=CertificateRead)
def get_certificate(
    certificate_id: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator", "approver", "auditor")),
):
    cert = db.query(Certificate).filter(Certificate.certificate_id == certificate_id).first()
    if not cert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Certificate '{certificate_id}' not found.")
    return cert


@router.get("/audit", response_model=List[AuditEventRead])
def list_audit_events(
    case_id: str | None = None,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "auditor")),
):
    q = db.query(AuditEvent)
    if case_id:
        q = q.filter(AuditEvent.case_id == case_id.strip())
    return q.order_by(AuditEvent.id.desc()).limit(100).all()


@router.get("/research/benchmarks", response_model=GenericInfoResponse)
def get_research_benchmarks(
    _: AuthUser = Depends(require_roles("admin", "operator", "approver", "auditor")),
):
    """M10 — Returns dataset provenance manifest, ADFI v2 comparison, and EAFRA B0-B6 ablation results."""
    return GenericInfoResponse(status="ok", data=load_research_benchmarks())
