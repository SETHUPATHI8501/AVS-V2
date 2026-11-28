import os
import sys
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import Base, get_db
from main import app
from models import StorageDevice
from services.fingerprint_service import (
    heuristic_fallback_predict,
    parse_capacity_to_gb,
    predict_device_fingerprint,
)

TEST_DATABASE_URL = "sqlite:///./test_asvrf_fp.db"

test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


def override_get_db():
    try:
        db = TestingSessionLocal()
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db

# Reset test DB
Base.metadata.drop_all(bind=test_engine)
Base.metadata.create_all(bind=test_engine)

client = TestClient(app)


def setup_module(module):
    """Seed test SQLite database with Module 1 storage devices."""
    db = TestingSessionLocal()
    dev1 = StorageDevice(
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
    )
    dev2 = StorageDevice(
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
    )
    dev3 = StorageDevice(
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
    )
    db.add_all([dev1, dev2, dev3])
    db.commit()
    db.close()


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
    assert result["model_version"] == "ASVRF-RF-v1.0"
    assert result["is_simulated_data"] is True


def test_predict_endpoint_success():
    """Tests POST /api/fingerprinting/predict endpoint for valid device."""
    res = client.post("/api/fingerprinting/predict", json={"device_id": "DEV-TEST-NVME"})
    assert res.status_code == 200
    data = res.json()

    assert data["device_id"] == "DEV-TEST-NVME"
    assert data["predicted_category"] == "NVMe Solid-State Storage"
    assert data["confidence"] > 0.50
    assert data["model_version"] == "ASVRF-RF-v1.0"


def test_predict_endpoint_unknown_device():
    """Tests POST /api/fingerprinting/predict with missing metadata triggers uncertainty warning."""
    res = client.post("/api/fingerprinting/predict", json={"device_id": "DEV-TEST-UNKNOWN"})
    assert res.status_code == 200
    data = res.json()

    assert data["device_id"] == "DEV-TEST-UNKNOWN"
    # Should flag uncertainty warning due to missing features
    assert data["uncertainty_warning"] is not None


def test_predict_endpoint_404():
    """Tests POST /api/fingerprinting/predict for non-existent device returns 404."""
    res = client.post("/api/fingerprinting/predict", json={"device_id": "DEV-NONEXISTENT-999"})
    assert res.status_code == 404
    assert "not found" in res.json()["detail"].lower()


def test_history_and_device_endpoints():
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


def teardown_module(module):
    """Clean up test database file."""
    if os.path.exists("test_asvrf_fp.db"):
        try:
            os.remove("test_asvrf_fp.db")
        except Exception:
            pass
