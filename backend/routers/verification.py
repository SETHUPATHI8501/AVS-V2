from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from database import get_db
from models import AuthUser, Fingerprint, RiskAssessment, VerificationCase
from schemas import VerificationCaseCreate, VerificationCaseRead, VerificationResult
from services.ai_service import AIService
from services.storage_service import generate_fingerprint
from services.auth import require_roles

router = APIRouter()
ai_service = AIService()


@router.get("/health")
def api_health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/verification/run", response_model=VerificationResult)
def run_verification(
    payload: VerificationCaseCreate,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator")),
):
    verification_case = VerificationCase(
        case_name=payload.case_name,
        target_path=payload.target_path,
        status="completed",
    )
    db.add(verification_case)
    db.flush()

    fingerprint_value = generate_fingerprint(payload.target_path)
    fingerprint = Fingerprint(
        case_id=verification_case.id,
        hash_value=fingerprint_value,
        source_path=payload.target_path,
    )
    db.add(fingerprint)

    prediction = ai_service.predict_risk({"fingerprints": 1.0, "files": 1.0})
    risk_assessment = RiskAssessment(
        case_id=verification_case.id,
        risk_score=prediction.score,
        explanation=prediction.explanation,
    )
    db.add(risk_assessment)
    db.commit()
    db.refresh(verification_case)
    db.refresh(fingerprint)
    db.refresh(risk_assessment)

    return {
        "case": verification_case,
        "fingerprints": [fingerprint],
        "risk_assessment": risk_assessment,
    }


@router.get("/verification/cases", response_model=list[VerificationCaseRead])
def list_cases(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(require_roles("admin", "operator", "approver", "auditor")),
):
    return db.query(VerificationCase).order_by(VerificationCase.id.desc()).all()
