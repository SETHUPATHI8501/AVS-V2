import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND))

from database import Base, get_db, ensure_schema_columns
import main as main_module
from models import StorageDevice

DB_PATH = BACKEND / "adfi_v22_multiclass_postpatch_isolated_20261129_140929.db"

if DB_PATH.exists():
    raise RuntimeError(
        f"Test database already exists; refusing to overwrite it: {DB_PATH}"
    )

engine = create_engine(
    f"sqlite:///{DB_PATH.as_posix()}",
    connect_args={"check_same_thread": False},
)
TestSession = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

def override_get_db():
    db = TestSession()
    try:
        yield db
    finally:
        db.close()

# Isolate both request-time DB access and application startup.
main_module.engine = engine
main_module.ensure_schema_columns = (
    lambda target_engine=None: ensure_schema_columns(engine)
)
main_module.app.dependency_overrides[get_db] = override_get_db

devices = [
    {
        "device_id": "ADFI-V22-MC-HDD-001",
        "name": "Synthetic HDD Test",
        "model": "Seagate BarraCuda 1TB",
        "manufacturer": "Seagate",
        "device_type": "HDD",
        "capacity": "1 TB",
        "interface": "SATA",
        "filesystem": "NTFS",
        "health_info": "PASSED",
        "raw_metadata": {
            "rota": True, "smart_supported": True,
            "removable_flag": False, "power_on_hours": 8000,
            "wear_level_pct": 90,
        },
        "expected": "Mechanical Hard Disk Drive",
    },
    {
        "device_id": "ADFI-V22-MC-SATA-001",
        "name": "Synthetic SATA SSD Test",
        "model": "Samsung 870 EVO 500GB",
        "manufacturer": "Samsung",
        "device_type": "SSD",
        "capacity": "500 GB",
        "interface": "SATA",
        "filesystem": "NTFS",
        "health_info": "PASSED",
        "raw_metadata": {
            "rota": False, "smart_supported": True,
            "removable_flag": False, "power_on_hours": 1800,
            "wear_level_pct": 96,
        },
        "expected": "SATA Solid-State Drive",
    },
    {
        "device_id": "ADFI-V22-MC-NVME-001",
        "name": "Synthetic NVMe Test",
        "model": "Samsung 980 PRO 512GB",
        "manufacturer": "Samsung",
        "device_type": "NVMe SSD",
        "capacity": "512 GB",
        "interface": "NVMe",
        "filesystem": "ext4",
        "health_info": "PASSED",
        "raw_metadata": {
            "rota": False, "smart_supported": True,
            "removable_flag": False, "power_on_hours": 1200,
            "wear_level_pct": 95,
        },
        "expected": "NVMe Solid-State Storage",
    },
    {
        "device_id": "ADFI-V22-MC-USB-001",
        "name": "Synthetic USB Test",
        "model": "SanDisk Cruzer Blade 16GB",
        "manufacturer": "SanDisk",
        "device_type": "USB Flash Drive",
        "capacity": "16 GB",
        "interface": "USB",
        "filesystem": "FAT32",
        "health_info": "PASSED",
        "raw_metadata": {
            "rota": False, "smart_supported": False,
            "removable_flag": True, "power_on_hours": 300,
            "wear_level_pct": 85,
        },
        "expected": "USB Removable Flash Storage",
    },
    {
        "device_id": "ADFI-V22-MC-UNKNOWN-001",
        "name": "Synthetic Unknown Device",
        "model": "Unknown",
        "manufacturer": "Unknown",
        "device_type": "Unknown",
        "capacity": "Unknown",
        "interface": "Unknown",
        "filesystem": "Unknown",
        "health_info": "UNKNOWN",
        "raw_metadata": {
            "rota": False, "smart_supported": False,
            "removable_flag": False, "power_on_hours": 0,
            "wear_level_pct": 0,
        },
        "expected": "Legacy / Unknown Storage Device",
    },
]

try:
    Base.metadata.create_all(bind=engine)

    with TestSession() as db:
        for item in devices:
            db.add(
                StorageDevice(
                    device_id=item["device_id"],
                    name=item["name"],
                    model=item["model"],
                    manufacturer=item["manufacturer"],
                    device_type=item["device_type"],
                    capacity=item["capacity"],
                    interface=item["interface"],
                    filesystem=item["filesystem"],
                    mount_point="TEST-ONLY",
                    read_only=False,
                    health_info=item["health_info"],
                    raw_metadata=json.dumps(item["raw_metadata"]),
                    metadata_completeness=1.0,
                )
            )
        db.commit()

    with TestClient(main_module.app) as client:
        passed = 0

        for item in devices:
            response = client.post(
                "/api/fingerprinting/predict",
                json={"device_id": item["device_id"]},
            )

            print(f"\nDEVICE: {item['device_id']}")
            print("HTTP:", response.status_code)
            assert response.status_code == 200, response.text

            result = response.json()
            print("PREDICTED:", result.get("predicted_category"))
            print("CONFIDENCE:", result.get("confidence"))
            print("MODEL:", result.get("model_version"))

            assert result["model_version"] == "ASVRF-ADFI-v2.2", result
            assert result["predicted_category"] == item["expected"], result
            assert result["calibrated"] is True, result
            assert result["is_simulated_data"] is True, result

            passed += 1

        history_response = client.get("/api/fingerprinting/history")
        print("\nHISTORY HTTP:", history_response.status_code)
        assert history_response.status_code == 200

        history = history_response.json()
        history_ids = {
            item["device_id"] for item in history["history"]
        }
        for item in devices:
            assert item["device_id"] in history_ids, (
                "Missing persisted history record: " + item["device_id"]
            )

        print("\nMULTICLASS API TEST:", passed, "/", len(devices), "PASSED")
        print("HISTORY RECORDS:", history["count"])
        print("PASS: five-class prediction, persistence, and history verified.")
        print("TEST DATABASE:", DB_PATH)
        print("NOTE: All five inputs are synthetic; this is not real-hardware validation.")

finally:
    main_module.app.dependency_overrides.pop(get_db, None)
    engine.dispose()


