# ASVRF Platform

ASVRF Platform is a fullstack scaffold for a forensic verification workflow built around FastAPI, PostgreSQL, and a React dashboard.

## Structure

- `backend/` FastAPI API, SQLAlchemy models, and service stubs
- `frontend/` React dashboard and risk report UI
- `docker-compose.yml` Local orchestration for app and database

## What It Does

- Scans live Windows and Linux storage inventories and supports case-based sanitization workflows.
- Creates a SHA-256 profile of normalized live device metadata; this is not a hash of disk contents or proof of device authenticity.
- Keeps simulated classifier predictions separate from forensic conclusions.
- Provides non-executing links to PhotoRec, TestDisk, Autopsy, and The Sleuth Kit; preserve an image first and recover to separate media.
- Defaults to non-destructive sanitization modes. Physical Clear is restricted to freshly re-identified, non-system Windows HDDs with separate operator/approver identities, exact device/serial confirmation, and explicit data-loss acknowledgement. USB-connected media, flash, SSD, and NVMe are blocked.
- Records physical command completion as unverified. The application does not claim successful sanitization without independent read-back evidence; no physical erase is run during development or tests.
- Provides a mock-device case demo that runs policy, simulated sanitization, verification, manifest-only evidence, risk assessment, and certificate issuance. Demo runs make no disk writes; verification remains unknown, and generated evidence manifests are not media acquisitions.

## Backend API

- `GET /` basic status
- `GET /api/health` API health check
- `POST /api/verification/run` create a verification case, fingerprint it, and generate a risk assessment
- `GET /api/verification/cases` list cases

Example request:

```bash
curl -X POST http://localhost:8000/api/verification/run \
	-H "Content-Type: application/json" \
	-d '{"case_name":"Disk image review","target_path":"C:/evidence/sample.img"}'
```

## Frontend

The frontend includes a dashboard, a case submission form with prefilled example details, and an explicitly authorized mock-device demo that runs the case workflow through certificate issuance. Issued case records can be downloaded as PDF files.

## Environment

- Copy `backend/.env.example` to `backend/.env` if you want to run the API outside Docker.
- Copy `frontend/.env.example` to `frontend/.env` if you want to point the UI at a different API base URL.

## Tests

Run the maintained backend suite and build the frontend from the repository root:

```bash
python -m pytest
npm --prefix frontend run build
```

Pytest is configured to run the isolated suite in `backend/tests`. Older validation scripts at the backend root are not part of routine test discovery.

## Run Locally

1. Start the full stack:

```bash
docker compose up --build
```

2. Open the UI at `http://localhost:3000` and the API at `http://localhost:8000`.

3. If you prefer to run services separately:

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8011 --reload
```

```bash
cd frontend
npm install
npm start
```

The separately run frontend defaults to the API at `http://localhost:8011/api`. Docker Compose keeps using port 8000.

## Notes

The legacy ML classifier and risk-scoring components remain experimental and must not be used as validated forensic conclusions. Forensic tool links are external references only; the application does not download, run, or validate them.
