import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from bson import ObjectId
from gridfs import GridFS
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from backend.app.config import Config, PROJECT_ROOT
from backend.app.services.gridfs_service import UploadValidationError, validate_upload

LEGACY_DB_FILE = PROJECT_ROOT / "vault" / "db_data.json"
LEGACY_VAULT_ROOT = (PROJECT_ROOT / "vault" / "store").resolve()
DOCUMENT_TYPE_MAP = {
    "NIC_Copy": "NIC",
    "Birth_Certificate": "Birth_Certificate",
}


def parse_datetime(value):
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            return datetime.now(timezone.utc)
    return datetime.now(timezone.utc)


def legacy_file_path(storage_key):
    normalized = str(storage_key or "").replace("\\", "/")
    parts = PurePosixPath(normalized).parts
    try:
        vault_index = parts.index("vault")
        relative = Path(*parts[vault_index + 1 :])
    except (ValueError, TypeError):
        relative = Path(PurePosixPath(normalized).name)
    candidate = (LEGACY_VAULT_ROOT / relative).resolve()
    if LEGACY_VAULT_ROOT not in candidate.parents or not candidate.is_file():
        return None
    return candidate


def to_object_id(value):
    return ObjectId(str(value)) if ObjectId.is_valid(str(value)) else ObjectId()


def import_legacy_data():
    if not LEGACY_DB_FILE.is_file():
        raise FileNotFoundError(f"Legacy database file not found: {LEGACY_DB_FILE}")
    with LEGACY_DB_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    client = MongoClient(Config.MONGO_URI, serverSelectionTimeoutMS=3000)
    try:
        client.admin.command("ping")
        database = client[Config.MONGO_DB_NAME]
        gridfs = GridFS(database)
        user_ids = {}
        imported_users = 0
        imported_applications = 0
        skipped_documents = 0

        for legacy_user in data.get("users", []):
            nic = str(legacy_user.get("nic_number", "")).strip().upper()
            if not nic or database.users.find_one({"nic_number": nic}):
                existing = database.users.find_one({"nic_number": nic}) if nic else None
                if existing:
                    user_ids[str(legacy_user.get("_id", ""))] = existing["_id"]
                continue
            old_id = str(legacy_user.get("_id", ""))
            user_id = to_object_id(old_id)
            role = {"officer": "applicant", "admin": "administrator"}.get(
                str(legacy_user.get("role", "applicant")).lower(),
                str(legacy_user.get("role", "applicant")).lower(),
            )
            if role not in {"applicant", "verifier", "supervisor", "administrator"}:
                role = "applicant"
            user = {
                "_id": user_id,
                "nic_number": nic,
                "full_name": str(legacy_user.get("full_name", "Legacy applicant"))[:150],
                "password_hash": str(legacy_user.get("password_hash", "")),
                "role": role,
                "department": str(legacy_user.get("department", ""))[:120],
                "service_id": str(legacy_user.get("service_id", ""))[:80],
                "retirement_date": str(legacy_user.get("retirement_date", "")),
                "is_active": bool(legacy_user.get("is_active", True)) and role != "administrator",
                "created_at": parse_datetime(legacy_user.get("created_at")),
            }
            database.users.insert_one(user)
            user_ids[old_id] = user_id
            database.audit_logs.insert_one(
                {
                    "actor_id": None,
                    "role": "system",
                    "action": "legacy_account_imported",
                    "target_id": str(user_id),
                    "remarks": (
                        f"Imported legacy account with role {role}; "
                        f"active={user['is_active']}; original JSON file was not modified."
                    ),
                    "timestamp": datetime.now(timezone.utc),
                }
            )
            imported_users += 1

        for legacy_application in data.get("applications", []):
            old_applicant_id = str(legacy_application.get("applicant_id", ""))
            user_id = user_ids.get(old_applicant_id)
            if user_id is None:
                existing_user = database.users.find_one({"_id": to_object_id(old_applicant_id)})
                if existing_user:
                    user_id = existing_user["_id"]
                else:
                    print(f"Skipped application without a migrated owner: {legacy_application.get('_id', 'unknown')}")
                    continue
            applicant_id = str(user_id)
            if database.applications.find_one({"applicant_id": applicant_id}):
                continue

            active_documents = []
            legacy_documents = []
            for old_document in legacy_application.get("uploaded_documents", []):
                source_path = legacy_file_path(old_document.get("storage_key"))
                if source_path is None:
                    skipped_documents += 1
                    print(f"Missing legacy file; retained in source vault: {old_document.get('file_name', 'unknown')}")
                    continue
                try:
                    content = source_path.read_bytes()
                    filename, content_type = validate_upload(
                        content,
                        str(old_document.get("file_name", source_path.name)),
                        Config.MAX_FILE_SIZE,
                        Config.ALLOWED_MIME_TYPES,
                    )
                except (OSError, UploadValidationError) as exc:
                    skipped_documents += 1
                    print(f"Could not import legacy file {source_path.name}: {exc}")
                    continue

                old_doc_type = str(old_document.get("type", "Legacy_Document"))
                new_doc_type = DOCUMENT_TYPE_MAP.get(old_doc_type)
                old_doc_id = str(old_document.get("doc_id", ""))
                prior_file = database.fs.files.find_one({"metadata.source_doc_id": old_doc_id}) if old_doc_id else None
                file_id = prior_file["_id"] if prior_file else gridfs.put(
                    content,
                    filename=filename,
                    contentType=content_type,
                    metadata={
                        "owner_id": applicant_id,
                        "application_id": str(legacy_application.get("_id", "")),
                        "document_type": new_doc_type or old_doc_type,
                        "source_doc_id": old_doc_id,
                        "sha256": hashlib.sha256(content).hexdigest(),
                    },
                )
                document = {
                    "doc_id": str(file_id),
                    "type": new_doc_type or old_doc_type,
                    "file_name": filename[:255],
                    "content_type": content_type,
                    "size": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "verification_status": old_document.get("verification_status", "Pending"),
                    "comments": str(old_document.get("comments", ""))[:2000],
                    "history": [],
                    "uploaded_at": parse_datetime(legacy_application.get("updated_at")),
                }
                (active_documents if new_doc_type else legacy_documents).append(document)

            old_status = legacy_application.get("submission_status", "Draft")
            status = {
                "Pending": "Submitted",
                "Approved": "Verified",
                "Rejected": "Resubmission Required",
            }.get(old_status, old_status)
            if status not in {"Draft", "Submitted", "Under Review", "Resubmission Required", "Verified"}:
                status = "Draft"
            application_id = to_object_id(legacy_application.get("_id", ""))
            application = {
                "_id": application_id,
                "applicant_id": applicant_id,
                "service_id": str(legacy_application.get("service_id", ""))[:80],
                "department": "",
                "retirement_date": "",
                "submission_status": status,
                "priority_index": float(legacy_application.get("priority_index", 1.0)),
                "uploaded_documents": active_documents,
                "legacy_documents": legacy_documents,
                "evaluated_by": legacy_application.get("evaluated_by"),
                "created_at": parse_datetime(legacy_application.get("created_at")),
                "updated_at": parse_datetime(legacy_application.get("updated_at")),
            }
            user = database.users.find_one({"_id": user_id}) or {}
            application["department"] = user.get("department", "")
            application["retirement_date"] = user.get("retirement_date", "")
            database.applications.insert_one(application)
            database.audit_logs.insert_one(
                {
                    "actor_id": None,
                    "role": "system",
                    "action": "legacy_data_imported",
                    "target_id": str(application_id),
                    "remarks": "Imported from the legacy JSON database; source data was not modified.",
                    "timestamp": datetime.now(timezone.utc),
                }
            )
            imported_applications += 1

        print(
            f"Migration complete: {imported_users} users, {imported_applications} applications; "
            f"{skipped_documents} files were left untouched in the legacy vault."
        )
    finally:
        client.close()


if __name__ == "__main__":
    try:
        import_legacy_data()
    except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError, PyMongoError) as error:
        print(f"Migration failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
