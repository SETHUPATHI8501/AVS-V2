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

TEST_PASSWORD = "test-password-with-enough-length"


@pytest.fixture(scope="module")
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

    with testing_session() as db:
        for username, role in (
            ("test-admin", "admin"),
            ("test-operator", "operator"),
            ("test-approver", "approver"),
            ("test-auditor", "auditor"),
        ):
            db.add(
                AuthUser(
                    username=username,
                    password_hash=hash_password(TEST_PASSWORD),
                    role=role,
                    is_active=True,
                )
            )
        db.commit()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


def authenticated_headers(client, username):
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": TEST_PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_business_api_requires_login(client):
    assert client.get("/api/cases").status_code == 401


def test_roles_restrict_writes_and_audit_access(client):
    auditor_headers = authenticated_headers(client, "test-auditor")
    assert client.get("/api/devices", headers=auditor_headers).status_code == 200
    assert client.post(
        "/api/devices/scan",
        json={"use_mock": True},
        headers=auditor_headers,
    ).status_code == 403
    assert client.get("/api/audit", headers=auditor_headers).status_code == 200

    operator_headers = authenticated_headers(client, "test-operator")
    assert client.get("/api/audit", headers=operator_headers).status_code == 403


def test_admin_can_create_and_deactivate_an_account(client):
    admin_headers = authenticated_headers(client, "test-admin")
    created = client.post(
        "/api/auth/users",
        json={
            "username": "new-auditor",
            "password": TEST_PASSWORD,
            "role": "auditor",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201
    user_id = created.json()["id"]

    user_headers = authenticated_headers(client, "new-auditor")
    assert client.get("/api/auth/me", headers=user_headers).status_code == 200
    disabled = client.patch(
        f"/api/auth/users/{user_id}",
        json={"is_active": False},
        headers=admin_headers,
    )
    assert disabled.status_code == 200
    assert client.get("/api/auth/me", headers=user_headers).status_code == 401


def test_audit_actor_comes_from_authenticated_user(client):
    operator_headers = authenticated_headers(client, "test-operator")
    scan = client.post(
        "/api/devices/scan",
        json={"use_mock": True},
        headers=operator_headers,
    )
    assert scan.status_code == 200
    device_id = scan.json()["devices"][0]["device_id"]

    created = client.post(
        "/api/cases",
        json={
            "title": "Actor identity test",
            "owner": "forged-owner-name",
            "purpose": "Verify audit identity derives from the session",
            "data_sensitivity": "high",
            "disposition": "external_transfer",
            "encryption_status": "none",
            "device_id": device_id,
        },
        headers=operator_headers,
    )
    assert created.status_code == 200
    bundle = client.get(f"/api/cases/{created.json()['case_id']}", headers=operator_headers)
    assert bundle.status_code == 200
    assert bundle.json()["audit_events"] == []
    events = client.get("/api/audit", headers=authenticated_headers(client, "test-admin"))
    assert events.status_code == 200
    case_event = next(event for event in events.json() if event["action"] == "CASE_REGISTERED")
    assert case_event["actor"] == "test-operator"
    assert case_event["actor"] != "forged-owner-name"
