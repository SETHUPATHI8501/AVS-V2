import json
from collections import defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from database import get_db
from models import (
    AuthUser,
    Certificate,
    EafraRiskAssessment,
    EvidenceItem,
    SanitizationCase,
    SanitizationJob,
    StorageDevice,
    VerificationRecord,
)
from schemas import DashboardSummaryResponse
from services.auth import require_roles

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

RISK_SEVERITY = {
    "LOW": 0.0,
    "MEDIUM": 100.0 / 3.0,
    "HIGH": 200.0 / 3.0,
    "CRITICAL": 100.0,
}


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator", "approver", "auditor")),
):
    devices = db.query(StorageDevice).all()
    cases = db.query(SanitizationCase).all()
    jobs = db.query(SanitizationJob).all()
    verifications = db.query(VerificationRecord).all()
    evidence_items = db.query(EvidenceItem).all()
    assessments = db.query(EafraRiskAssessment).all()
    certificates = db.query(Certificate).all()

    media_types = {
        device.device_id: (device.device_type or "Unknown")
        for device in devices
    }
    matrix = defaultdict(
        lambda: {
            "registered_devices": 0,
            "cases": 0,
            "sanitization_runs": 0,
            "trust_certificates": 0,
        }
    )

    for device in devices:
        matrix[media_types[device.device_id]]["registered_devices"] += 1
    for case in cases:
        media_type = media_types.get(case.device_id, "Unknown")
        matrix[media_type]["cases"] += 1
    for job in jobs:
        media_type = media_types.get(job.device_id, "Unknown")
        matrix[media_type]["sanitization_runs"] += 1
    for certificate in certificates:
        media_type = media_types.get(certificate.device_id, "Unknown")
        matrix[media_type]["trust_certificates"] += 1

    risk_scores = []
    for assessment in assessments:
        if assessment.abstained:
            continue
        probabilities = json.loads(assessment.class_probabilities_json or "{}")
        recognized_probabilities = {
            risk_class: float(probabilities.get(risk_class, 0.0))
            for risk_class in RISK_SEVERITY
        }
        probability_total = sum(recognized_probabilities.values())
        if probability_total <= 0:
            continue
        expected_severity = sum(
            recognized_probabilities[risk_class] * severity
            for risk_class, severity in RISK_SEVERITY.items()
        ) / probability_total
        risk_scores.append(expected_severity)

    average_recovery_risk = (
        round(sum(risk_scores) / len(risk_scores), 1)
        if risk_scores
        else None
    )
    run_count = len(jobs)
    certificate_count = len(certificates)

    return {
        "registered_devices": len(devices),
        "sanitization_runs": run_count,
        "trust_certificates": certificate_count,
        "average_recovery_risk": average_recovery_risk,
        "risk_assessments_in_average": len(risk_scores),
        "media_matrix": [
            {"media_type": media_type, **counts}
            for media_type, counts in sorted(matrix.items())
        ],
        "flowchart": [
            {"key": "devices", "label": "Registered media", "count": len(devices)},
            {"key": "cases", "label": "Cases", "count": len(cases)},
            {"key": "sanitization", "label": "Sanitization runs", "count": run_count},
            {"key": "verification", "label": "Verifications", "count": len(verifications)},
            {"key": "evidence", "label": "Evidence records", "count": len(evidence_items)},
            {"key": "risk", "label": "Risk assessments", "count": len(assessments)},
            {"key": "certificates", "label": "Trust certificates", "count": certificate_count},
        ],
    }
