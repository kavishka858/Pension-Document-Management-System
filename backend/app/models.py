from typing import Any, NotRequired, TypedDict


class UserDocument(TypedDict):
    nic_number: str
    full_name: str
    password_hash: str
    role: str
    department: str
    is_active: bool
    created_at: Any
    service_id: NotRequired[str]
    retirement_date: NotRequired[str]


class UploadedDocument(TypedDict):
    doc_id: str
    file_name: str
    content_type: str
    size: int
    sha256: str
    verification_status: str
    comments: str
    uploaded_at: Any
    decided_by: NotRequired[str | None]
    decided_at: NotRequired[Any]
    history: NotRequired[list[dict[str, Any]]]


class ApplicationDocument(TypedDict):
    applicant_id: str
    service_id: str
    department: str
    retirement_date: str
    submission_status: str
    uploaded_documents: list[UploadedDocument]
    legacy_documents: NotRequired[list[UploadedDocument]]
    created_at: Any
    updated_at: Any


class AuditLogDocument(TypedDict):
    actor_id: str | None
    role: str
    action: str
    target_id: str
    remarks: str
    timestamp: Any


class NotificationDocument(TypedDict):
    user_id: str
    application_id: str
    message: str
    created_at: Any
    read: bool


MONGO_JSON_SCHEMAS = {
    "users": {
        "bsonType": "object",
        "required": ["nic_number", "full_name", "password_hash", "role", "is_active", "created_at"],
        "properties": {
            "nic_number": {"bsonType": "string"},
            "full_name": {"bsonType": "string"},
            "password_hash": {"bsonType": "string"},
            "role": {"enum": ["applicant", "verifier", "supervisor", "administrator"]},
            "department": {"bsonType": "string"},
            "service_id": {"bsonType": "string"},
            "retirement_date": {"bsonType": "string"},
            "is_active": {"bsonType": "bool"},
            "created_at": {"bsonType": "date"},
        },
    },
    "applications": {
        "bsonType": "object",
        "required": [
            "applicant_id",
            "service_id",
            "department",
            "retirement_date",
            "submission_status",
            "uploaded_documents",
            "created_at",
            "updated_at",
        ],
        "properties": {
            "applicant_id": {"bsonType": "string"},
            "service_id": {"bsonType": "string"},
            "department": {"bsonType": "string"},
            "retirement_date": {"bsonType": "string"},
            "submission_status": {
                "enum": ["Draft", "Submitted", "Under Review", "Resubmission Required", "Verified"]
            },
            "created_at": {"bsonType": "date"},
            "updated_at": {"bsonType": "date"},
            "uploaded_documents": {
                "bsonType": "array",
                "items": {
                    "bsonType": "object",
                    "required": ["doc_id", "type", "file_name", "content_type", "size", "sha256", "verification_status"],
                    "properties": {
                        "doc_id": {"bsonType": "string"},
                        "type": {"enum": ["NIC", "Birth_Certificate", "Service_Record", "Appointment_Letter"]},
                        "file_name": {"bsonType": "string"},
                        "content_type": {"enum": ["application/pdf", "image/jpeg", "image/png"]},
                        "size": {"bsonType": "int", "minimum": 1, "maximum": 5242880},
                        "sha256": {"bsonType": "string"},
                        "verification_status": {"enum": ["Pending", "Approved", "Rejected"]},
                        "comments": {"bsonType": "string"},
                    },
                },
            },
            "legacy_documents": {"bsonType": "array"},
        },
    },
    "audit_logs": {
        "bsonType": "object",
        "required": ["actor_id", "role", "action", "target_id", "remarks", "timestamp"],
        "properties": {
            "actor_id": {"bsonType": ["string", "null"]},
            "role": {"bsonType": "string"},
            "action": {"bsonType": "string"},
            "target_id": {"bsonType": "string"},
            "remarks": {"bsonType": "string"},
            "timestamp": {"bsonType": "date"},
        },
    },
    "notifications": {
        "bsonType": "object",
        "required": ["user_id", "application_id", "message", "created_at", "read"],
        "properties": {
            "user_id": {"bsonType": "string"},
            "application_id": {"bsonType": "string"},
            "message": {"bsonType": "string"},
            "created_at": {"bsonType": "date"},
            "read": {"bsonType": "bool"},
        },
    },
}
