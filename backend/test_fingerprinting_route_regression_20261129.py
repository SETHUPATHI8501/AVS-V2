import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

from database import Base, get_db
from main import app
from models import StorageDevice

DB_PATH = BACKEND / "fingerprinting_route_regression_20261129.db"

if DB_PATH.exists():
    raise RuntimeError(f"Refusing to overwrite existing database: {DB_PATH}")

engine = create_engine(
    f"sqlite:///{DB_PATH.as_posix()}",
    connect_args={"check_same_thread": False},
)
TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestSession()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db

try:
    Base.metadata.create_all(bind=engine)

    test_device_id = "ADFI-LIVE-ROUTE-NVME-001"

    with TestSession() as db:
        db.add(StorageDevice(
            device_id=test_device_id,
            name="Synthetic NVMe Route Test",
            model="Samsung 980 PRO 512GB",
            manufacturer="Samsung",
            device_type="NVMe SSD",
            capacity="512 GB",
            interface="NVMe",
            filesystem="ext4",
            mount_point="TEST-ONLY",
            read_only=False,
            health_info="PASSED",
            raw_metadata='{"rota": false, "smart_supported": true, "removable_flag": false, "power_on_hours": 1200, "wear_level_pct": 95}',
            metadata_completeness=1.0,
        ))
        db.commit()

    with TestClient(app) as client:
        response = client.post(
            "/api/fingerprinting/predict",
            json={"device_id": test_device_id},
        )
        print("POST PREDICTION HTTP:", response.status_code)
        print("POST RESPONSE:", response.text)
        assert response.status_code == 200, response.text

        result = response.json()
        required_fields = {
            "id", "device_id", "device_name", "predicted_category",
            "confidence", "model_version", "is_simulated_data",
            "created_at",
        }
        assert required_fields.issubset(result.keys()), result
        assert result["device_id"] == test_device_id, result
        assert result["model_version"] == "ASVRF-ADFI-v2.2", result
        assert result["predicted_category"] == "NVMe Solid-State Storage", result
        assert 0.0 <= result["confidence"] <= 1.0, result
        assert result["is_simulated_data"] is True, result
        print("TEST 1 - POST prediction and response schema: PASS")

        history_response = client.get("/api/fingerprinting/history")
        print("GET HISTORY HTTP:", history_response.status_code)
        assert history_response.status_code == 200, history_response.text

        history = history_response.json()
        assert history["count"] == 1, history
        assert len(history["history"]) == 1, history
        assert history["history"][0]["id"] == result["id"], history
        print("TEST 2 - History persistence and retrieval: PASS")

        device_response = client.get(f"/api/fingerprinting/{test_device_id}")
        print("GET DEVICE HISTORY HTTP:", device_response.status_code)
        assert device_response.status_code == 200, device_response.text

        device_history = device_response.json()
        assert len(device_history) == 1, device_history
        assert device_history[0]["id"] == result["id"], device_history
        print("TEST 3 - Device-specific history retrieval: PASS")

        missing_response = client.post(
            "/api/fingerprinting/predict",
            json={"device_id": "ADFI-DOES-NOT-EXIST"},
        )
        assert missing_response.status_code == 404, missing_response.text
        print("TEST 4 - Unknown device returns HTTP 404: PASS")

    print("\n======================================")
    print("FINGERPRINT ROUTE REGRESSION: 4/4 PASSED")
    print("DATABASE:", DB_PATH)
    print("Synthetic test data only; not real-hardware validation.")
    print("======================================")

finally:
    app.dependency_overrides.pop(get_db, None)
    engine.dispose()
