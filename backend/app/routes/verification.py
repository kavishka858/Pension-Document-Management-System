from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request

from backend.app.database import get_db
from backend.app.routes.common import get_application_or_404, serialize_application
from backend.app.security import role_required
from backend.app.services.audit import notify_user, write_audit

verification_bp = Blueprint("verification", __name__, url_prefix="/api/verifier")


@verification_bp.get("/applications")
@role_required("verifier")
def list_queue():
    applications = get_db().applications.find(
        {"submission_status": {"$in": ["Submitted", "Under Review"]}}
    ).sort([("priority_index", -1), ("updated_at", 1)])
    return jsonify([serialize_application(application) for application in applications])


@verification_bp.get("/applications/<app_id>")
@role_required("verifier")
def get_application(app_id):
    return jsonify(serialize_application(get_application_or_404(app_id)))


@verification_bp.post("/applications/<app_id>/documents/<doc_id>/decision")
@role_required("verifier")
def decide_document(app_id, doc_id):
    application = get_application_or_404(app_id)
    if application["submission_status"] not in {"Submitted", "Under Review"}:
        return jsonify(detail="This application is not currently open for verification."), 409

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(detail="A JSON object is required."), 400
    decision = str(data.get("decision", "")).strip().lower()
    remarks = str(data.get("remarks", "")).strip()
    if decision not in {"approved", "rejected"}:
        return jsonify(detail="Decision must be 'approved' or 'rejected'."), 400
    if decision == "rejected" and not remarks:
        return jsonify(detail="Rejection remarks are required."), 400
    if len(remarks) > 2000:
        return jsonify(detail="Remarks must be no more than 2,000 characters."), 400

    target_document = next(
        (document for document in application.get("uploaded_documents", []) if document.get("doc_id") == doc_id),
        None,
    )
    if target_document is None:
        return jsonify(detail="Document not found in this application."), 404

    now = datetime.now(timezone.utc)
    history = list(target_document.get("history", []))
    if target_document.get("verification_status") in {"Approved", "Rejected"}:
        history.append(
            {
                "status": target_document["verification_status"],
                "comments": target_document.get("comments", ""),
                "decided_by": target_document.get("decided_by"),
                "decided_at": target_document.get("decided_at"),
            }
        )
    target_document.update(
        verification_status="Approved" if decision == "approved" else "Rejected",
        comments=remarks,
        history=history,
        decided_by=str(g.current_user["_id"]),
        decided_at=now,
    )

    documents = application.get("uploaded_documents", [])
    if decision == "rejected":
        new_status = "Resubmission Required"
        message = f"Your {target_document['type']} document needs correction: {remarks}"
    elif all(document.get("verification_status") == "Approved" for document in documents):
        new_status = "Verified"
        message = "All submitted documents have been verified."
    else:
        new_status = "Under Review"
        message = f"Your {target_document['type']} document has been approved."

    get_db().applications.update_one(
        {"_id": application["_id"]},
        {"$set": {"uploaded_documents": documents, "submission_status": new_status, "updated_at": now}},
    )
    action = "document_approved" if decision == "approved" else "document_rejected"
    write_audit(g.current_user, action, str(application["_id"]), f"{target_document['type']}: {remarks}")
    notify_user(application["applicant_id"], str(application["_id"]), message)
    application.update(uploaded_documents=documents, submission_status=new_status, updated_at=now)
    return jsonify(serialize_application(application))
