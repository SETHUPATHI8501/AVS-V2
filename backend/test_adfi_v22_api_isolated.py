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

DB_PATH = BACKEND / "adfi_v22_api_isolated_20261129.db"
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

    with TestSession() as db:
        device = StorageDevice(
            device_id="ADFI-V22-API-NVME-001",
            name="Synthetic NVMe Test Device",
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
        )
        db.add(device)
        db.commit()

    with TestClient(app) as client:
        response = client.post(
            "/api/fingerprinting/predict",
            json={"device_id": "ADFI-V22-API-NVME-001"},
        )
        print("PREDICTION HTTP:", response.status_code)
        print("PREDICTION RESPONSE:", response.text)
        assert response.status_code == 200, "Prediction endpoint failed"

        result = response.json()
        assert result["model_version"] == "ASVRF-ADFI-v2.2", result
        assert result["predicted_category"] == "NVMe Solid-State Storage", result
        assert result["calibrated"] is True, result
        assert result["is_simulated_data"] is True, result

        history_response = client.get("/api/fingerprinting/history")
        print("HISTORY HTTP:", history_response.status_code)
        assert history_response.status_code == 200
        history = history_response.json()
        assert history["count"] >= 1
        assert any(
            item["device_id"] == "ADFI-V22-API-NVME-001"
            and item["model_version"] == "ASVRF-ADFI-v2.2"
            for item in history["history"]
        )

    print("\nPASS: ADFI v2.2 API prediction, persistence, and history verified.")
    print("TEST DATABASE:", DB_PATH)
    print("NOTE: Synthetic test data only; not real-hardware validation.")

finally:
    app.dependency_overrides.pop(get_db, None)
    engine.dispose()

