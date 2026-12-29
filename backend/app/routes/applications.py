import hashlib
from datetime import datetime, timezone

from flask import Blueprint, current_app, g, jsonify, request
from pymongo.errors import PyMongoError

from backend.app.database import get_db
from backend.app.routes.common import get_or_create_application, serialize_application
from backend.app.security import role_required
from backend.app.services.audit import notify_user, write_audit
from backend.app.services.gridfs_service import (
    UploadValidationError,
    delete_document,
    store_document,
    validate_upload,
)

applications_bp = Blueprint("applications", __name__, url_prefix="/api/applications")


@applications_bp.get("/me")
@role_required("applicant")
def get_my_application():
    return jsonify(serialize_application(get_or_create_application(g.current_user)))


@applications_bp.put("/me")
@role_required("applicant")
def update_my_application():
    application = get_or_create_application(g.current_user)
    if application["submission_status"] not in {"Draft", "Resubmission Required"}:
        return jsonify(detail="Application details cannot be edited while an application is under review or verified."), 409

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(detail="A JSON object is required."), 400
    service_id = str(data.get("service_id", "")).strip()
    department = str(data.get("department", "")).strip()
    retirement_date = str(data.get("retirement_date", "")).strip()
    try:
        datetime.strptime(retirement_date, "%Y-%m-%d")
    except ValueError:
        return jsonify(detail="Retirement date must use YYYY-MM-DD format."), 400
    if not service_id or len(service_id) > 80 or not 2 <= len(department) <= 120:
        return jsonify(detail="Service ID and a valid department are required."), 400

    now = datetime.now(timezone.utc)
    get_db().applications.update_one(
        {"_id": application["_id"]},
        {"$set": {"service_id": service_id, "department": department, "retirement_date": retirement_date, "updated_at": now}},
    )
    get_db().users.update_one(
        {"_id": g.current_user["_id"]},
        {"$set": {"service_id": service_id, "department": department, "retirement_date": retirement_date}},
    )
    application.update(service_id=service_id, department=department, retirement_date=retirement_date, updated_at=now)
    return jsonify(serialize_application(application))


@applications_bp.get("/matrix")
@role_required("applicant")
def get_document_matrix():
    application = get_or_create_application(g.current_user)
    uploaded_types = [document["type"] for document in application.get("uploaded_documents", [])]
    required_types = list(current_app.config["REQUIRED_DOCUMENT_TYPES"])
    missing_types = [document_type for document_type in required_types if document_type not in uploaded_types]
    return jsonify(
        required_types=required_types,
        uploaded_types=uploaded_types,
        missing_types=missing_types,
        is_complete=not missing_types,
    )


@applications_bp.post("/upload-document")
@role_required("applicant")
def upload_document():
    application = get_or_create_application(g.current_user)
    if application["submission_status"] not in {"Draft", "Resubmission Required"}:
        return jsonify(detail="Documents can only be uploaded to a draft or returned application."), 409

    document_type = str(request.form.get("doc_type", "")).strip()
    if document_type not in current_app.config["REQUIRED_DOCUMENT_TYPES"]:
        return jsonify(detail="Choose a document type from the required checklist."), 400
    uploaded = request.files.get("file")
    if uploaded is None:
        return jsonify(detail="Choose a document to upload."), 400

    data = uploaded.stream.read(current_app.config["MAX_FILE_SIZE"] + 1)
    try:
        filename, content_type = validate_upload(
            data,
            uploaded.filename,
            current_app.config["MAX_FILE_SIZE"],
            current_app.config["ALLOWED_MIME_TYPES"],
        )
    except UploadValidationError as exc:
        return jsonify(detail=str(exc)), 400

    now = datetime.now(timezone.utc)
    new_file_id = store_document(
        data,
        filename,
        content_type,
        g.current_user["_id"],
        application["_id"],
        document_type,
    )
    existing_documents = application.get("uploaded_documents", [])
    replaced_document = next((doc for doc in existing_documents if doc.get("type") == document_type), None)
    document_history = list(replaced_document.get("history", [])) if replaced_document else []
    if replaced_document and replaced_document.get("verification_status") == "Rejected":
        document_history.append(
            {
                "status": "Rejected",
                "comments": replaced_document.get("comments", ""),
                "decided_by": replaced_document.get("decided_by"),
                "decided_at": replaced_document.get("decided_at"),
            }
        )

    new_document = {
        "doc_id": str(new_file_id),
        "type": document_type,
        "file_name": filename,
        "content_type": content_type,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "verification_status": "Pending",
        "comments": "",
        "history": document_history,
        "uploaded_at": now,
    }
    updated_documents = [
        new_document if document.get("type") == document_type else document
        for document in existing_documents
    ]
    if replaced_document is None:
        updated_documents.append(new_document)

    try:
        result = get_db().applications.update_one(
            {"_id": application["_id"]},
            {
                "$set": {
                    "uploaded_documents": updated_documents,
                    "submission_status": "Draft",
                    "updated_at": now,
                }
            },
        )
    except PyMongoError:
        delete_document(new_file_id)
        raise
    if result.matched_count != 1:
        delete_document(new_file_id)
        return jsonify(detail="Application no longer exists."), 404
    if replaced_document:
        delete_document(replaced_document.get("doc_id"))

    write_audit(
        g.current_user,
        "document_uploaded",
        str(application["_id"]),
        f"Uploaded {document_type} ({len(data)} bytes; SHA-256 {new_document['sha256']})",
    )
    refreshed = get_db().applications.find_one({"_id": application["_id"]})
    return jsonify(serialize_application(refreshed))


@applications_bp.post("/submit")
@role_required("applicant")
def submit_application():
    application = get_or_create_application(g.current_user)
    if application["submission_status"] not in {"Draft", "Resubmission Required"}:
        return jsonify(detail="Only draft or returned applications can be submitted."), 409
    uploaded_types = {document["type"] for document in application.get("uploaded_documents", [])}
    missing = [item for item in current_app.config["REQUIRED_DOCUMENT_TYPES"] if item not in uploaded_types]
    if missing:
        return jsonify(detail=f"Upload all required documents before submitting. Missing: {', '.join(missing)}"), 400

    now = datetime.now(timezone.utc)
    get_db().applications.update_one(
        {"_id": application["_id"]},
        {"$set": {"submission_status": "Submitted", "updated_at": now}},
    )
    write_audit(g.current_user, "application_submitted", str(application["_id"]), "Application submitted for verification")
    notify_user(str(g.current_user["_id"]), str(application["_id"]), "Your application has been submitted for verification.")
    application.update(submission_status="Submitted", updated_at=now)
    return jsonify(serialize_application(application))


@applications_bp.get("/notifications")
@role_required("applicant")
def get_notifications():
    user_id = str(g.current_user["_id"])
    notifications = list(get_db().notifications.find({"user_id": user_id}).sort("created_at", -1).limit(50))
    get_db().notifications.update_many({"user_id": user_id, "read": False}, {"$set": {"read": True}})
    return jsonify([{"id": str(item["_id"]), **{key: value for key, value in item.items() if key != "_id" and key != "user_id"}} for item in notifications])
