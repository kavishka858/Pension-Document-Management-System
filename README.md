# Sri Lanka Pension Document Management System (PDMS)

PDMS is a role-based pension application and document verification platform. Applicants submit service details and supporting documents; verifiers inspect and decide individual documents; supervisors monitor aggregate workflow and verified records; administrators provision accounts and inspect the audit trail.

The application does not calculate pension entitlements, process payments, or connect to live government services.

## Production deployment

This application is a Flask backend that also serves the frontend and therefore needs a Python web host. Netlify is suitable only for static-only deployments.

To deploy on Render:

1. Create a MongoDB database and copy its connection URI.
2. Import `render.yaml` as a Render Blueprint, or create a Python Web Service from this repository.
3. Set `MONGODB_URI` to the MongoDB connection URI.
4. Set `BOOTSTRAP_ADMIN_NIC` and `BOOTSTRAP_ADMIN_PASSWORD` to create the initial administrator.
5. Render can generate `SECRET_KEY` and `JWT_SECRET_KEY`; keep both values private.
6. Deploy using `gunicorn app:app`.
7. Open the Render service URL, not the old Netlify URL.

## Architecture

- **Backend:** Python 3.11+, Flask application factory, API Blueprints, Flask-JWT-Extended, Flask-CORS and PyMongo.
- **Database:** MongoDB collections `users`, `applications`, `audit_logs`, and `notifications`.
- **Files:** MongoDB GridFS (`fs.files` and `fs.chunks`); files are only returned through an authenticated, ownership/role-checked stream endpoint.
- **Frontend:** Responsive HTML/CSS and modular browser JavaScript using Fetch with Bearer access tokens.
- **Audit:** The application exposes audit-log reads only. Use the collection-scoped MongoDB role below to prevent the application identity from updating or deleting audit entries.

## Project layout

```text
.
├── app.py                         # WSGI entry point
├── run.py                         # Local Flask runner
├── backend/
│   ├── requirements.txt
│   ├── schemas/
│   │   └── mongodb.json           # Collection document models
│   ├── scripts/
│   │   ├── create_pdms_role.js    # MongoDB append-only role
│   │   └── migrate_legacy_json.py # Optional, non-destructive import
│   └── app/
│       ├── __init__.py            # create_app() factory and error handling
│       ├── config.py
│       ├── database.py            # Mongo connections and indexes
│       ├── models.py              # Typed models and JSON Schema
│       ├── security.py            # JWT/RBAC/password helpers
│       ├── routes/
│       │   ├── auth.py
│       │   ├── applications.py
│       │   ├── verification.py
│       │   ├── documents.py
│       │   ├── supervisor.py
│       │   └── system_admin.py
│       └── services/
│           ├── audit.py
│           ├── bootstrap.py
│           └── gridfs_service.py
├── frontend/
│   ├── index.html                 # Applicant registration / sign-in
│   ├── portal.html                # Applicant dashboard
│   ├── admin.html                 # Verifier inspection dashboard
│   ├── supervisor.html
│   ├── system-admin.html
│   ├── css/
│   └── js/
├── requirements-dev.txt
└── test_pdms.py
```

## MongoDB collections and indexes

The field-level JSON Schema models are in [`backend/schemas/mongodb.json`](backend/schemas/mongodb.json) and are also represented as Python constants/TypedDicts in [`backend/app/models.py`](backend/app/models.py).

On startup, PDMS creates these indexes:

| Collection | Indexes |
|---|---|
| `users` | Unique `nic_number`; `(role, is_active)` |
| `applications` | Unique `applicant_id`; `(submission_status, updated_at)` |
| `audit_logs` | `timestamp` descending; `(actor_id, timestamp)` |
| `notifications` | `(user_id, created_at)`; `(user_id, read)` |
| GridFS | Standard `fs.files` / `fs.chunks` indexes managed by GridFS |

Documents are limited to PDF, JPEG, or PNG, are checked using detected MIME type and file extension, and have a 5 MiB maximum. Application roles are `applicant`, `verifier`, `supervisor`, and `administrator`.

## API overview

All protected endpoints require `Authorization: Bearer <JWT>`.

| Method | Endpoint | Access |
|---|---|---|
| `POST` | `/api/auth/register` | Public; always creates an applicant |
| `POST` | `/api/auth/login` | Public |
| `GET` | `/api/auth/me` | Any authenticated role |
| `GET`, `PUT` | `/api/applications/me` | Applicant |
| `GET` | `/api/applications/matrix` | Applicant |
| `POST` | `/api/applications/upload-document` | Applicant |
| `POST` | `/api/applications/submit` | Applicant |
| `GET` | `/api/applications/notifications` | Applicant |
| `GET` | `/api/verifier/applications` | Verifier |
| `GET` | `/api/verifier/applications/<application_id>` | Verifier |
| `POST` | `/api/verifier/applications/<application_id>/documents/<file_id>/decision` | Verifier |
| `GET` | `/api/documents/<file_id>/stream` | Applicant owner, verifier, or supervisor for verified applications |
| `GET` | `/api/supervisor/analytics` | Supervisor |
| `GET` | `/api/supervisor/applications` | Supervisor; verified records only |
| `GET`, `POST` | `/api/system/users` | Administrator |
| `PATCH` | `/api/system/users/<user_id>` | Administrator |
| `GET` | `/api/system/audit-logs` | Administrator |

Rejected documents require verifier remarks and return the application to `Resubmission Required`. Re-uploading a returned document preserves its previous decision in document history. Notifications and audit records are written for authentication, uploads, submissions, decisions, streams, account creation and role/activation changes.

## Local setup (Windows PowerShell / Command Prompt)

1. Install Python 3.11+ and MongoDB Community Server. Start the MongoDB service or run `mongod` with a local data directory.
2. From the project root, create and activate a virtual environment (or use the existing `venv`):

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements-dev.txt
   ```

   On Windows, the dependency set installs `python-magic-bin` so file MIME inspection works without a separate libmagic DLL.

3. Create local configuration and replace the example secrets/password:

   ```powershell
   Copy-Item .env.example .env
   ```

   Set `JWT_SECRET_KEY` and `SECRET_KEY` to different, randomly generated values, and change `BOOTSTRAP_ADMIN_PASSWORD`. For example, generate a secret with:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

   The bootstrap administrator is created on first startup only when both `BOOTSTRAP_ADMIN_NIC` and `BOOTSTRAP_ADMIN_PASSWORD` are configured. Its credentials come from `.env`; there is no public/default password in the application.

4. Start PDMS from the **project root**:

   ```powershell
   python run.py
   ```

   Or use the existing environment explicitly:

   ```powershell
   .\venv\Scripts\python.exe run.py
   ```

   Open `http://127.0.0.1:8000`. Configure another port with `PDMS_PORT` if port 8000 is already in use.

5. Register an applicant through the public registration form. Create verifier and supervisor accounts through the system-administrator dashboard. Public registration cannot grant privileged roles.

### Optional: enable append-only audit permissions

For production, create a dedicated MongoDB application role rather than using a database-wide `readWrite` user. In `mongosh`, run:

```javascript
load("backend/scripts/create_pdms_role.js")
```

Then create a MongoDB user with the `pdmsApplication` role and configure `MONGODB_URI` with that account. The role grants `find`/`insert` but not `update`/`remove` on `audit_logs`. Keep database administrator credentials separate from the application account.

## Legacy FastAPI/JSON data

The previous implementation used `vault/db_data.json` and disk-backed files. Those source files are not changed or removed by the Flask migration. After configuring MongoDB, optionally import supported records with:

```powershell
python -m backend.scripts.migrate_legacy_json
```

The importer is idempotent by NIC/application and leaves the source JSON and vault untouched. Legacy administrator accounts are imported disabled; configure a new bootstrap administrator in `.env`. Legacy document types that do not match the new checklist are retained as historical GridFS documents; unsupported or missing files are reported and remain in the original vault. Legacy password hashes are upgraded to Werkzeug scrypt hashes after an account's next successful login.

## Test

The tests use an isolated in-memory MongoDB mock with GridFS integration; they do not need a running MongoDB server:

```powershell
python test_pdms.py
```

Coverage includes applicant-only registration, RBAC, application submission, MIME and size validation, GridFS streaming, mandatory rejection remarks, resubmission, supervisor analytics, account changes, and read-only audit endpoints.

## Production deployment notes

- Use HTTPS behind a production WSGI server (Gunicorn on Linux/container deployments); do not expose Flask's development server.
- Set `PDMS_ENV=production`, strong distinct `JWT_SECRET_KEY`/`SECRET_KEY`, restricted `CORS_ORIGINS`, MongoDB authentication and network controls.
- Configure MongoDB backups, monitoring and retention for GridFS and audit collections. A database administrator can still bypass application-level audit protection; protect database administration credentials and backups operationally.
- Put rate limiting, request logging, TLS termination and security headers at the trusted reverse proxy. Review privacy, retention and Sri Lankan public-sector hosting requirements before production use.
#   P e n s i o n - D o c u m e n t - M a n a g e m e n t - S y s t e m  
 