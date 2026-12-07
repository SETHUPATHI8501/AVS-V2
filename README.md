# ASVRF Platform

ASVRF is a self-hosted case-management and research application built with FastAPI, PostgreSQL, React, and Docker Compose.

## Capabilities and limitations

- Records device inventory, case workflows, policy decisions, verification, evidence manifests, risk assessments, certificates, and audit events.
- Provides built-in accounts with role-based API access and separate approver-password confirmation for sanitization runs.
- Keeps access tokens in browser memory only. Sessions expire after 30 minutes; reloading the page requires signing in again.
- Supports read-only Windows and Linux device inventory scans when the API runs on the device-owning host. A hosted Render API can only see its own host, not USB devices plugged into a user's PC.
- Provides an optional read-only local USB scanner for Windows and Linux. It detects USB storage attached to the visitor's PC, streams SHA-256 results to that PC's browser, and never uploads file paths, hashes, or contents to the hosted API.
- Provides dry-run and simulated modes by default. Real physical sanitization is opt-in and requires a separately installed, elevated host agent.
- Generated demo evidence is a manifest, not a media acquisition. Simulation does not write to storage; verification remains unknown unless independent read-back evidence exists.
- Experimental classifier and risk-scoring outputs are not validated forensic conclusions. Validate model artifacts and runtime versions before any research or operational use.
- Forensic tool links are references only; the application does not download, run, or validate those tools.

## Roles

| Role | Permissions |
| --- | --- |
| Administrator | All workflow operations, audit access, and account management |
| Operator | Register cases, scan devices, plan and run non-destructive steps, acquire evidence, assess risk |
| Approver | Review plans, authenticate separately before an operator's sanitization run, record verification, issue certificates |
| Auditor | Read-only access to case, device, risk, certificate, research, and audit records |

Every workflow write is authorized by the API. Audit actors are taken from the authenticated account, not actor-name fields supplied by the browser. Sanitization requires an operator/admin session and a separate active approver account password; the approver must not be the same account as the operator.

## Self-hosted deployment

Use a private server with Docker Engine and the Docker Compose plugin. Put a TLS reverse proxy in front of the frontend for remote access. The Compose frontend binds to loopback by default, while the API and database have no published host ports.

1. Copy the environment template and create unique URL-safe secrets:

   ```powershell
   Copy-Item .env.example .env
   py -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

   Use separate generated values for `POSTGRES_PASSWORD` and `ASVRF_BOOTSTRAP_ADMIN_PASSWORD` in `.env`. The bootstrap admin password must be at least 20 characters. Keep `.env` private and out of source control.

2. Start the stack and inspect service health:

   ```powershell
   docker compose up --build -d
   docker compose ps
   ```

   By default, the backend uses the local Compose PostgreSQL service. To use the linked Neon database instead, keep `.env` for the local Compose and application settings, and let `.env.local` override `DATABASE_URL`:

   ```powershell
   docker compose --env-file .env --env-file .env.local up --build -d
   docker compose ps
   ```

   The local `db` container still starts, but the backend connects to Neon. `DATABASE_URL` is passed only to the backend; do not expose it through a `VITE_` variable.

3. Open `http://localhost:3000` from the server and sign in with the bootstrap username/password. Create named operator, approver, and auditor accounts under **Settings & Audit Logs**.

4. After the first successful bootstrap, remove `ASVRF_BOOTSTRAP_ADMIN_PASSWORD` from `.env`. Existing accounts are kept in PostgreSQL; do not remove or recreate the database volume.

5. Configure the host's TLS reverse proxy to forward requests to `http://127.0.0.1:3000`. If a proxy runs in another container, deliberately change the bind/network configuration and restrict access to that proxy.

The production frontend is a static Nginx image; it proxies `/api/` to the backend and rate-limits sign-in requests. The backend runs as a non-root user on a read-only filesystem. The PostgreSQL service is on a private internal network.

## Deploy frontend to Vercel and API to Render

The repository includes `frontend/vercel.json` for Vite single-page routing and a root `render.yaml` Blueprint for the FastAPI service. Connect the GitHub repository to both providers:

1. In Vercel, create a project for this repository and set **Root Directory** to `frontend`. Keep the detected Vite build settings (`npm run build`, output directory `dist`).
2. In Render, create a Blueprint from the repository and review the `asvrf-api` web service. Its health check is `/health`; it starts Uvicorn on Render's `$PORT`.
3. Set the Render service's `DATABASE_URL` to the Neon pooled PostgreSQL connection string in Render's secret environment settings. Do not put database credentials in Vercel or any `VITE_` variable.
4. After the first Vercel deployment, set `ASVRF_CORS_ORIGINS` in Render to the exact Vercel production origin, for example `https://your-project.vercel.app` (no path or trailing slash). Add any custom production domain explicitly. Redeploy the Render service after changing it.
5. In Vercel's production environment variables, set `VITE_API_BASE_URL` to the Render API origin followed by `/api`, for example `https://asvrf-api.onrender.com/api`. Redeploy Vercel after setting it.
6. Set a unique `ASVRF_BOOTSTRAP_ADMIN_PASSWORD` of at least 20 characters in Render's secret settings if the Neon database has no users yet. Existing migrated users keep their current passwords. Keep `ASVRF_ALLOW_PHYSICAL_SANITIZATION` set to `false` unless the separately secured host agent is installed and configured.

The Render Blueprint marks `DATABASE_URL`, CORS origins, and the bootstrap password as dashboard-provided values; it does not put secrets in the repository. The frontend and API are separate origins, so the API only allows the production Vercel origin configured in Render. Free Render services may sleep when idle and take longer to answer the first request after inactivity. Keep physical sanitization disabled on Render: a cloud service is not the trusted, disk-owning host required for the local elevated host agent.

The **Scan API Host Devices** action runs on Render in this deployment and does not enumerate storage attached to a visitor's computer. To detect and scan a USB drive on your own Windows or Linux computer, install and start the read-only local scanner there:

**Windows (PowerShell):**

```powershell
powershell -ExecutionPolicy Bypass -File .\backend\local_scanner_agent\install_windows.ps1
powershell -ExecutionPolicy Bypass -File .\backend\local_scanner_agent\start_windows.ps1
```

**Linux:**

```bash
bash backend/local_scanner_agent/install_linux.sh
bash backend/local_scanner_agent/start_linux.sh
```

The scanner requires Python 3.10 or newer and runs as the current user, bound only to `127.0.0.1:8765`. Keep its terminal open; it displays an ephemeral pairing token each time it starts. In the HTTPS web app, paste that token into **Connect local scanner** and approve the browser's loopback/local-network permission. USB storage detection refreshes every five seconds. By default, select a mounted USB drive and click **Scan USB files** to hash it. You can instead opt in to **Automatically scan newly detected USB drives**; while enabled on the page, this also scans already-connected drives. Both modes read files without modifying them and can be canceled. The app displays up to 50 results and lets you download a local CSV manifest after completion.

To use a detected drive in **Case Workflow** and **Forensic Fingerprinting**, click **Register for other phases** in Device Management. This explicitly sends a limited client-reported inventory record (device model/type, capacity, interface, filesystem, and a generated local record ID) to the application database. It does not send the drive serial number, local mount path, file names, file contents, or file hashes. These records are marked as client-reported and are not independently verified by the hosted API; they must not be used to authorize physical sanitization. The record can be selected in a case and used for metadata profiling, policy review, and workflow documentation.

Run the scanner separately on every computer that needs USB detection. Only mounted, readable volumes are scanned. The scanner skips symbolic links/reparse points, nested filesystems, and files that change while being hashed; it does not erase, modify, or upload files. Hashes and paths remain in that browser session unless you explicitly download the manifest. Stop the local scanner with Ctrl+C. If your Vercel site uses a custom domain, set `ASVRF_LOCAL_SCANNER_ORIGINS` before starting the agent to a comma-separated list of exact trusted origins, including the production origin; do not use `*`.

## Physical sanitization (advanced)

Physical erasure is disabled by default. Do not enable it until the host agent is installed on the machine that owns the disks, a trusted TLS certificate is configured, and the host firewall restricts the agent port to the Compose backend. The backend container remains non-root and is never given raw host-disk access.

The host agent requires Windows Administrator or Linux root privileges and a TLS certificate/key. Run it from `backend/` after installing its small dependency set (`py -m pip install -r host_agent/requirements.txt`):

```powershell
$env:ASVRF_SANITIZER_AGENT_TOKEN = "<same unique 32+ character token as the backend .env>"
$env:ASVRF_SANITIZER_AGENT_CERT_FILE = "C:\secure\agent.crt"
$env:ASVRF_SANITIZER_AGENT_KEY_FILE = "C:\secure\agent.key"
$env:ASVRF_SANITIZER_AGENT_HOST = "0.0.0.0"
py -m host_agent.main
```

For Linux, set the same variables in a root-readable service environment and run `python -m host_agent.main` as root. The default listener is `127.0.0.1:8765`; a Docker deployment must bind the agent to a host interface reachable through `host.docker.internal`, then firewall port 8765 so only the backend can connect. The TLS certificate must be valid for that hostname. Use an organization-trusted certificate; if it uses a private CA, mount that CA certificate read-only into the backend and set `ASVRF_SANITIZER_AGENT_CA_FILE` to its container path.

Only after the agent is reachable over verified HTTPS, set these root `.env` values and restart Compose:

```text
ASVRF_ALLOW_PHYSICAL_SANITIZATION=true
ASVRF_SANITIZER_AGENT_URL=https://host.docker.internal:8765
ASVRF_SANITIZER_AGENT_TOKEN=<same token configured on the host agent>
ASVRF_SANITIZER_AGENT_CA_FILE=
```

The host agent re-scans the device immediately before execution, requires separate operator/approver identities, exact device ID/node/serial confirmation, and typed `ERASE <device-id>` plus explicit data-loss acknowledgement. It rejects system/boot, mounted, active-swap, read-only, unknown, and unsupported targets. Current generic methods are limited to Windows HDD Clear, Linux HDD logical Clear, and Linux NVMe Block Erase Sanitize when the controller advertises that capability and exactly one namespace/controller is present. USB is conditional: positively identified HDDs may use logical Clear; an NVMe USB bridge is eligible only if it exposes the native controller and passes the same capability/scope checks. Generic USB flash, unsupported bridges, Windows SSD/NVMe, and Linux SATA SSD are rejected; there is no overwrite fallback for flash media. Physical command completion is not independent read-back verification and does not by itself prove sanitization.

Never run real erasure in tests or against a production/system disk. The test suite mocks command execution; hardware-specific capability and compliance claims require separate validation for each model and firmware.

## Operations

- Check readiness and logs with `docker compose ps` and `docker compose logs --tail=100 backend frontend db`.
- Back up PostgreSQL before upgrades:

  ```powershell
  docker compose exec -T db pg_dump -U asvrf asvrf > asvrf-backup.sql
  ```

- Store backups encrypted and off-host, and periodically test a restore. Keep the named `postgres_data` volume; never use `docker compose down -v` for routine upgrades.
- The Compose file uses the `ard_postgres_data` volume name by default to preserve the existing local demo database. Set `POSTGRES_VOLUME_NAME` intentionally when deploying a separate instance.
- Apply upgrades with `docker compose up --build -d` after backing up. Review release notes and test schema changes against a restored copy before production updates.
- The application currently creates missing SQLAlchemy tables at startup and has a small additive compatibility helper; it does not yet provide a versioned database-migration workflow. Treat schema-changing upgrades as maintenance requiring a tested backup/restore.
- Physical sanitization remains disabled unless explicitly enabled as documented above. Enabling it does not make unsupported hardware eligible.
- Terminate TLS at the reverse proxy. Do not expose the database or backend ports directly to the internet.

## Development and validation

Run the backend tests and production frontend build from the repository root:

```powershell
py -m pytest -q
npm --prefix frontend run build
npm --prefix frontend audit
```

For local development, set `DATABASE_URL`, `ASVRF_BOOTSTRAP_ADMIN_USERNAME`, and a bootstrap password of at least 20 characters before starting FastAPI. To load the Neon variables from `.env.local`, run this from `backend/`:

```powershell
py -m uvicorn main:app --reload --env-file ..\.env.local
```

The Vite development server proxies `/api` to `http://localhost:8000`; set `API_PROXY_TARGET` if the backend is elsewhere.

## API

Business endpoints under `/api/` require a bearer session obtained from `POST /api/auth/login`. The public health endpoints are `GET /health` and `GET /api/health`. API and database ports are intentionally not published by Docker Compose.
