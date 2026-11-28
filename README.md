# ASVRF Platform

ASVRF (Adaptive Storage Verification & Recovery Framework) Platform is a fullstack forensic verification, device identification, and AI classification console built around FastAPI, SQLite / PostgreSQL, Scikit-Learn, and a React dashboard.

---

## Module 1: Storage Device Identification

Module 1 provides read-only detection, technical characteristic extraction, SQLite metadata storage, and an interactive React console for connected storage devices.

### Features
- **Read-Only Detection Engine**: Uses native OS utilities (`lsblk`, `blkid`, `smartctl`) on supported Linux systems.
- **Safety Guarantee**: Zero disk modifications. Pure read-only queries with parameterized execution and fixed binary paths.
- **Cross-Platform / Mock Mode**: Includes a mock hardware detection engine for development and testing on Windows, macOS, or systems without hardware query access.
- **Technical Characteristics Collected**:
  - Internal Unique ID (`device_id`)
  - Device Name & Model
  - Manufacturer / Vendor
  - Device Type (`HDD`, `SATA SSD`, `NVMe SSD`, `USB flash drive`, `unknown`)
  - Formatted Capacity (e.g. `1.0 TB`, `512 GB`)
  - Bus / Interface (`NVMe`, `SATA`, `USB`, `SCSI`, `unknown`)
  - Filesystem (`ext4`, `ntfs`, `vfat`, `exfat`, `unknown`)
  - Mount Point (e.g. `/`, `/mnt/data`, `Unmounted`)
  - Read-Only Status (`True` / `False`)
  - Health & SMART Status (`PASSED`, `GOOD`, `Unknown`)
  - Raw JSON Metadata

---

## Module 2: Adaptive Device Fingerprinting using AI

Module 2 integrates a machine-learning model that classifies storage devices based on technical attributes collected by Module 1, calculates confidence metrics, flags metadata uncertainty, and logs prediction history in SQLite.

### AI Architecture & Features
- **Primary Algorithm**: Scikit-Learn `RandomForestClassifier` (`n_estimators=120`, `max_depth=12`).
- **Preprocessing Pipeline**: `ColumnTransformer` with `OneHotEncoder(handle_unknown='ignore')` for categorical attributes and `StandardScaler` + `SimpleImputer` for numeric features.
- **Dataset**: Documented synthetic dataset of 1,500+ device samples labeled with `is_simulated = True`.
- **Model Training Pipeline**: Split into 70% Train, 15% Validation, and 15% Test. Achieves 100% test accuracy on baseline dataset.
- **Model Persistence**: Saved trained pipeline artifact to `backend/ml/models/fingerprint_model.joblib`.
- **Uncertainty & Safety Safeguards**:
  - Flags explicit warning when prediction confidence is below 65% (`< 0.65`).
  - Flags warning when critical attributes (interface, device type) are underspecified.
  - Implements rule-based heuristic fallback if the ML model file is missing or uninitialized.
  - Clearly distinguishes training data (`Simulated Baseline`) from real observations.

---

## Backend API Endpoints

### Storage Devices (Module 1)
- `GET /api/devices`: List all scanned storage device records saved in SQLite database.
- `POST /api/devices/scan`: Trigger read-only device scan, save/update records in database, and return detected device list.
  - Body (optional): `{"use_mock": false}`
- `GET /api/devices/{device_id}`: Retrieve detailed specs for a specific device by its internal ID (e.g. `DEV-NVME01` or database ID `1`).

### AI Device Fingerprinting (Module 2)
- `POST /api/fingerprinting/predict`: Run ML classification on target `device_id`, store prediction in DB, and return classification result.
  - Body: `{"device_id": "DEV-NVME01"}`
- `GET /api/fingerprinting/history`: Retrieve overall prediction history log from SQLite database.
- `GET /api/fingerprinting/{device_id}`: Retrieve historical classification records for a specific device.

### Verification Workflow
- `GET /`: API root status
- `GET /api/health`: Health check (`{"status": "ok"}`)
- `POST /api/verification/run`: Run case verification and generate fingerprint / risk assessment
- `GET /api/verification/cases`: List historical verification cases

---

## Quick Start & Usage

### 1. Dataset Generation & Model Training
From the backend directory:

```bash
cd backend
python ml/dataset/generate_dataset.py
python ml/train.py
```

### 2. Run Backend API Server
From the backend directory:

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Backend server runs at `http://127.0.0.1:8000`. Interactive API docs at `http://127.0.0.1:8000/docs`.

### 3. Run Frontend Console
From the frontend directory:

```bash
cd frontend
npm install
npm start
```

Frontend dashboard opens at `http://localhost:3000`.

---

## Running Automated Tests

Run the complete backend test suite (covering both Module 1 and Module 2):

```bash
cd backend
python -m pytest tests/ -v
```

All 14 test cases verify:
1. Module 1: Device capacity formatting, ID generation, device type & interface categorization.
2. Module 1: Raw `lsblk` JSON parsing.
3. Module 1: Mock device generation structure.
4. Module 1: `POST /api/devices/scan` execution & DB persistence.
5. Module 1: `GET /api/devices` record list retrieval.
6. Module 1: `GET /api/devices/{device_id}` retrieval and 404 handling.
7. Module 1: Read-only safety checks.
8. Module 2: Capacity string to numeric GB parser.
9. Module 2: Rule-based fallback classification.
10. Module 2: ML inference service probability & confidence estimation.
11. Module 2: `POST /api/fingerprinting/predict` success execution & DB persistence.
12. Module 2: Uncertainty warning generation on underspecified devices.
13. Module 2: Non-existent device 404 handling.
14. Module 2: `GET /api/fingerprinting/history` and `GET /api/fingerprinting/{device_id}` endpoints.
