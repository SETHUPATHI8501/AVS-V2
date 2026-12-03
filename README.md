# ASVRF Platform

ASVRF is a self-hosted case-management and research application built with FastAPI, PostgreSQL, React, and Docker Compose.

## Capabilities and limitations

- Records device inventory, case workflows, policy decisions, verification, evidence manifests, risk assessments, certificates, and audit events.
- Provides built-in accounts with role-based API access and separate approver-password confirmation for sanitization runs.
- Keeps access tokens in browser memory only. Sessions expire after 30 minutes; reloading the page requires signing in again.
- Supports live Windows and Linux device inventory scans. A scan reads inventory metadata; it does not inspect media contents.
- Uses explicit simulated and dry-run modes. Physical sanitization is disabled in the production Compose configuration and is not exposed in the web interface.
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

3. Open `http://localhost:3000` from the server and sign in with the bootstrap username/password. Create named operator, approver, and auditor accounts under **Settings & Audit Logs**.

4. After the first successful bootstrap, remove `ASVRF_BOOTSTRAP_ADMIN_PASSWORD` from `.env`. Existing accounts are kept in PostgreSQL; do not remove or recreate the database volume.

5. Configure the host's TLS reverse proxy to forward requests to `http://127.0.0.1:3000`. If a proxy runs in another container, deliberately change the bind/network configuration and restrict access to that proxy.

The production frontend is a static Nginx image; it proxies `/api/` to the backend and rate-limits sign-in requests. The backend runs as a non-root user on a read-only filesystem. The PostgreSQL service is on a private internal network.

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
- Physical sanitization remains disabled (`ASVRF_ALLOW_PHYSICAL_SANITIZATION=false`). The Compose setting is intentionally fixed; do not enable physical operations on a production server without a separately reviewed hardware, authorization, and recovery procedure.
- Terminate TLS at the reverse proxy. Do not expose the database or backend ports directly to the internet.

## Development and validation

Run the backend tests and production frontend build from the repository root:

```powershell
py -m pytest -q
npm --prefix frontend run build
npm --prefix frontend audit
```

For local development, set `DATABASE_URL`, `ASVRF_BOOTSTRAP_ADMIN_USERNAME`, and a bootstrap password of at least 20 characters before starting FastAPI. The Vite development server proxies `/api` to `http://localhost:8000`; set `API_PROXY_TARGET` if the backend is elsewhere.

## API

Business endpoints under `/api/` require a bearer session obtained from `POST /api/auth/login`. The public health endpoints are `GET /health` and `GET /api/health`. API and database ports are intentionally not published by Docker Compose.
