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
from models import AuthUser, StorageDevice
from services.auth import hash_password
from services.fingerprint_service import (
    heuristic_fallback_predict,
    parse_capacity_to_gb,
    predict_device_fingerprint,
)

@pytest.fixture(scope="module")
def client():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=test_engine)

    with testing_session() as db:
        db.add(
            AuthUser(
                username="test-admin",
                password_hash=hash_password("test-password-with-enough-length"),
                role="admin",
                is_active=True,
            )
        )
        db.add_all([
            StorageDevice(
                device_id="DEV-TEST-NVME",
                name="/dev/nvme0n1",
                model="Samsung SSD 980 1TB",
                manufacturer="Samsung",
                device_type="NVMe SSD",
                capacity="1.0 TB",
                interface="NVMe",
                filesystem="ext4",
                mount_point="/",
                read_only=False,
                health_info="PASSED",
            ),
            StorageDevice(
                device_id="DEV-TEST-HDD",
                name="/dev/sda",
                model="WDC WD20EZAZ",
                manufacturer="Western Digital",
                device_type="HDD",
                capacity="2.0 TB",
                interface="SATA",
                filesystem="ntfs",
                mount_point="/mnt/data",
                read_only=False,
                health_info="GOOD",
                serial_number="WD-TEST-001",
                discovery_source="windows_powershell",
                raw_metadata='{"BusType":"SATA","MediaType":"HDD"}',
            ),
            StorageDevice(
                device_id="DEV-TEST-UNKNOWN",
                name="/dev/sdz",
                model="Unknown",
                manufacturer="Unknown",
                device_type="unknown",
                capacity="Unknown",
                interface="unknown",
                filesystem="unknown",
                mount_point="Unmounted",
                read_only=False,
                health_info="Unknown",
            ),
        ])
        db.commit()

    test_client = TestClient(app)
    try:
        login = test_client.post(
            "/api/auth/login",
            json={"username": "test-admin", "password": "test-password-with-enough-length"},
        )
        assert login.status_code == 200
        test_client.headers.update({"Authorization": f"Bearer {login.json()['access_token']}"})
        yield test_client
    finally:
        test_client.close()
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


def test_capacity_parser():
    """Tests parsing capacity strings into float gigabytes."""
    assert parse_capacity_to_gb("1.0 TB") == 1024.0
    assert parse_capacity_to_gb("500 GB") == 500.0
    assert parse_capacity_to_gb("Unknown") == 0.0
    assert parse_capacity_to_gb("") == 0.0


def test_heuristic_fallback():
    """Tests rule-based fallback when ML model is unavailable or encounters out-of-bounds input."""
    cat, conf, warn = heuristic_fallback_predict({"interface": "nvme", "device_type": "NVMe SSD"})
    assert "NVMe" in cat
    assert conf >= 0.80
    assert warn is not None


def test_ml_fingerprint_inference():
    """Tests ML inference service output formatting and confidence calculation."""
    sample_dev = {
        "device_id": "DEV-TEST-NVME",
        "name": "/dev/nvme0n1",
        "model": "Samsung SSD 980",
        "manufacturer": "Samsung",
        "device_type": "NVMe SSD",
        "capacity": "1.0 TB",
        "interface": "NVMe",
        "filesystem": "ext4",
        "read_only": False,
        "health_info": "PASSED",
    }
    result = predict_device_fingerprint(sample_dev)

    assert "predicted_category" in result
    assert "confidence" in result
    assert isinstance(result["confidence"], float)
    assert result["model_version"] == "ASVRF-ADFI-v2.2"
    assert result["is_simulated_data"] is True


def test_predict_endpoint_success(client):
    """Tests POST /api/fingerprinting/predict endpoint for valid device."""
    res = client.post("/api/fingerprinting/predict", json={"device_id": "DEV-TEST-NVME"})
    assert res.status_code == 200
    data = res.json()

    assert data["device_id"] == "DEV-TEST-NVME"
    assert data["predicted_category"] == "NVMe Solid-State Storage"
    assert data["confidence"] > 0.50
    assert data["model_version"] == "ASVRF-ADFI-v2.2"


def test_predict_endpoint_unknown_device(client):
    """Tests POST /api/fingerprinting/predict with missing metadata triggers uncertainty warning."""
    res = client.post("/api/fingerprinting/predict", json={"device_id": "DEV-TEST-UNKNOWN"})
    assert res.status_code == 200
    data = res.json()

    assert data["device_id"] == "DEV-TEST-UNKNOWN"
    # Should flag uncertainty warning due to missing features
    assert data["uncertainty_warning"] is not None


def test_predict_endpoint_404(client):
    """Tests POST /api/fingerprinting/predict for non-existent device returns 404."""
    res = client.post("/api/fingerprinting/predict", json={"device_id": "DEV-NONEXISTENT-999"})
    assert res.status_code == 404
    assert "not found" in res.json()["detail"].lower()


def test_live_metadata_profile_is_stable_and_explicitly_scoped(client):
    first = client.post(
        "/api/fingerprinting/metadata-profile",
        json={"device_id": "DEV-TEST-HDD"},
    )
    second = client.post(
        "/api/fingerprinting/metadata-profile",
        json={"device_id": "DEV-TEST-HDD"},
    )

    assert first.status_code == 200
    assert second.status_code == 200
    profile = first.json()
    assert profile["profile_type"] == "live_device_metadata"
    assert profile["hash_scope"] == "normalized_inventory_metadata"
    assert profile["metadata_sha256"] == second.json()["metadata_sha256"]
    assert len(profile["metadata_sha256"]) == 64
    assert profile["attributes"]["serial_number"] == "WD-TEST-001"
    assert any("not a hash of storage-media contents" in item for item in profile["limitations"])


def test_live_metadata_profile_rejects_mock_device(client):
    response = client.post(
        "/api/fingerprinting/metadata-profile",
        json={"device_id": "DEV-TEST-UNKNOWN"},
    )

    assert response.status_code == 409
    assert "live operating-system scan" in response.json()["detail"]


def test_history_and_device_endpoints(client):
    """Tests GET /api/fingerprinting/history and GET /api/fingerprinting/{device_id}."""
    # Query history
    hist_res = client.get("/api/fingerprinting/history")
    assert hist_res.status_code == 200
    hist_data = hist_res.json()
    assert hist_data["count"] >= 2
    assert isinstance(hist_data["history"], list)

    # Query device fingerprints by ID
    dev_res = client.get("/api/fingerprinting/DEV-TEST-NVME")
    assert dev_res.status_code == 200
    dev_data = dev_res.json()
    assert isinstance(dev_data, list)
    assert len(dev_data) >= 1
    assert dev_data[0]["device_id"] == "DEV-TEST-NVME"
