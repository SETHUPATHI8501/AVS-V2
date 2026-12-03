import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import Base, get_db
from main import app
from models import AuthUser
from services.auth import hash_password


@pytest.fixture
def client():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    with testing_session() as db:
        db.add_all(
            [
                AuthUser(
                    username="test-admin",
                    password_hash=hash_password("test-password-with-enough-length"),
                    role="admin",
                    is_active=True,
                ),
                AuthUser(
                    username="test-approver",
                    password_hash=hash_password("test-password-with-enough-length"),
                    role="approver",
                    is_active=True,
                ),
            ]
        )
        db.commit()
    try:
        test_client = TestClient(app)
        login = test_client.post(
            "/api/auth/login",
            json={"username": "test-admin", "password": "test-password-with-enough-length"},
        )
        assert login.status_code == 200
        test_client.headers.update({"Authorization": f"Bearer {login.json()['access_token']}"})
        yield test_client
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


def test_case_workflow_completes_against_api(client):
    scan = client.post("/api/devices/scan", json={"use_mock": True})
    assert scan.status_code == 200
    device = scan.json()["devices"][0]

    created = client.post(
        "/api/cases",
        json={
            "title": "Workflow integration case",
            "owner": "operator",
            "purpose": "Exercise the case workflow API",
            "data_sensitivity": "high",
            "disposition": "external_transfer",
            "encryption_status": "none",
            "device_id": device["device_id"],
        },
    )
    assert created.status_code == 200
    case = created.json()
    case_id = case["case_id"]

    policy = client.post(
        "/api/policy/plan",
        json={"case_id": case_id, "reviewer": "reviewer"},
    )
    assert policy.status_code == 200

    invalid_approval = client.post(
        "/api/sanitization/execute",
        json={
            "case_id": case_id,
            "operator": "operator",
            "approver": "test-approver",
            "approver_password": "incorrect-password",
            "approved": True,
            "confirmed_device_id": device["device_id"],
            "confirmed_device_node": device["name"],
            "execution_mode": "dry_run",
        },
    )
    assert invalid_approval.status_code == 401

    execution = client.post(
        "/api/sanitization/execute",
        json={
            "case_id": case_id,
            "operator": "operator",
            "approver": "test-approver",
            "approver_password": "test-password-with-enough-length",
            "approved": True,
            "approval_notes": "Authorized dry run",
            "confirmed_device_id": device["device_id"],
            "confirmed_device_node": device["name"],
            "execution_mode": "dry_run",
        },
    )
    assert execution.status_code == 200
    assert execution.json()["execution_status"] == "dry_run_completed"

    verification = client.post(
        "/api/sanitization/verify",
        json={
            "case_id": case_id,
            "verification_procedure": "full_readback_zero_check",
            "verified_by": "verifier",
        },
    )
    assert verification.status_code == 200
    assert verification.json()["outcome"] == "unknown"

    evidence = client.post(
        "/api/forensics/acquire",
        json={
            "case_id": case_id,
            "device_id": device["device_id"],
            "acquisition_scope": "targeted_sample",
            "coverage_pct": 98,
            "acquired_by": "analyst",
        },
    )
    assert evidence.status_code == 200
    assert evidence.json()["evidence_item"]["tool_name"] == "asvrf-simulated-manifest"
    assert evidence.json()["evidence_item"]["hash_verified"] is False
    assert evidence.json()["evidence_item"]["coverage_pct"] == 0
    assert "no source media was opened or read" in evidence.json()["evidence_item"]["limitations"]

    risk = client.post(
        "/api/risk/assess",
        json={"case_id": case_id, "abstention_confidence_threshold": 0.6},
    )
    assert risk.status_code == 200

    certificate = client.post(
        f"/api/certificates/issue/{case_id}",
        params={"issued_by": "governance"},
    )
    assert certificate.status_code == 200

    bundle = client.get(f"/api/cases/{case_id}")
    assert bundle.status_code == 200
    data = bundle.json()
    assert data["case"]["case_id"] == case_id
    assert data["policy_decision"] is not None
    assert data["sanitization_jobs"][0]["execution_status"] == "dry_run_completed"
    assert data["verifications"][0]["outcome"] == "unknown"
    assert data["evidence_items"][0]["hash_verified"] is False
    assert "no source media was read" in data["certificate"]["forensic_summary"]
    assert "no source media was opened or read" in data["certificate"]["limitations"]
    assert data["risk_assessment"] is not None
    assert data["certificate"]["certificate_id"] == certificate.json()["certificate_id"]

    summary = client.get("/api/dashboard/summary")
    assert summary.status_code == 200
    dashboard = summary.json()
    assert dashboard["registered_devices"] == scan.json()["count"]
    assert dashboard["sanitization_runs"] == 1
    assert dashboard["trust_certificates"] == 1
    assert dashboard["average_recovery_risk"] is None
    assert dashboard["risk_assessments_in_average"] == 0
    media_row = next(row for row in dashboard["media_matrix"] if row["media_type"] == device["device_type"])
    assert media_row["cases"] == 1
    assert media_row["sanitization_runs"] == 1
    assert media_row["trust_certificates"] == 1
    assert dashboard["flowchart"][-1]["count"] == 1
