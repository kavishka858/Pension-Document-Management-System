from datetime import datetime, timezone

from bson import ObjectId
from flask import abort

from backend.app.database import get_db


def json_safe(value):
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items() if key != "_id"}
    return value


def to_public_user(user):
    return {
        "id": str(user["_id"]),
        "nic_number": user["nic_number"],
        "full_name": user["full_name"],
        "role": user["role"],
        "department": user.get("department", ""),
        "is_active": user.get("is_active", True),
        "created_at": json_safe(user.get("created_at")),
    }


def get_application_or_404(app_id):
    if not ObjectId.is_valid(app_id):
        abort(404, description="Application not found.")
    application = get_db().applications.find_one({"_id": ObjectId(app_id)})
    if not application:
        abort(404, description="Application not found.")
    return application


def serialize_application(application):
    user_id = application.get("applicant_id", "")
    applicant = get_db().users.find_one({"_id": ObjectId(user_id)}) if ObjectId.is_valid(user_id) else None
    result = json_safe(application)
    result["id"] = str(application["_id"])
    result["applicant_id"] = user_id
    result["applicant_name"] = applicant.get("full_name", "Unknown Applicant") if applicant else "Unknown Applicant"
    result["applicant_nic"] = applicant.get("nic_number", "") if applicant else ""
    result["uploaded_documents"] = [
        {
            "doc_id": document["doc_id"],
            "type": document["type"],
            "file_name": document["file_name"],
            "content_type": document["content_type"],
            "size": document["size"],
            "sha256": document["sha256"],
            "verification_status": document.get("verification_status", "Pending"),
            "comments": document.get("comments", ""),
            "uploaded_at": json_safe(document.get("uploaded_at")),
            "history": json_safe(document.get("history", [])),
        }
        for document in application.get("uploaded_documents", [])
    ]
    result["legacy_documents"] = [
        {
            "doc_id": document["doc_id"],
            "type": document["type"],
            "file_name": document["file_name"],
            "content_type": document["content_type"],
            "size": document["size"],
            "verification_status": document.get("verification_status", "Pending"),
            "comments": document.get("comments", ""),
        }
        for document in application.get("legacy_documents", [])
    ]
    return result


def get_or_create_application(user):
    database = get_db()
    user_id = str(user["_id"])
    application = database.applications.find_one({"applicant_id": user_id})
    if application:
        return application

    now = datetime.now(timezone.utc)
    application = {
        "applicant_id": user_id,
        "service_id": user.get("service_id", ""),
        "department": user.get("department", ""),
        "retirement_date": user.get("retirement_date", ""),
        "submission_status": "Draft",
        "priority_index": 1.0,
        "uploaded_documents": [],
        "created_at": now,
        "updated_at": now,
    }
    inserted = database.applications.insert_one(application)
    application["_id"] = inserted.inserted_id
    return application
