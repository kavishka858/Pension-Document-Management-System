import io
from bson import ObjectId
from flask import Blueprint, abort, g, send_file
from gridfs.errors import NoFile
from werkzeug.utils import secure_filename

from backend.app.database import get_db, get_gridfs
from backend.app.security import role_required
from backend.app.services.audit import write_audit

documents_bp = Blueprint("documents", __name__, url_prefix="/api/documents")


@documents_bp.get("/<file_id>/stream")
@role_required("applicant", "verifier", "supervisor")
def stream_document(file_id):
    if not ObjectId.is_valid(file_id):
        abort(404, description="Document not found.")
    application = get_db().applications.find_one(
        {"$or": [{"uploaded_documents.doc_id": file_id}, {"legacy_documents.doc_id": file_id}]}
    )
    if not application:
        abort(404, description="Document not found.")
    document = next(
        item
        for item in application.get("uploaded_documents", []) + application.get("legacy_documents", [])
        if item["doc_id"] == file_id
    )
    role = g.current_role
    if role == "applicant" and application["applicant_id"] != str(g.current_user["_id"]):
        abort(403, description="You are not allowed to view this document.")
    if role == "supervisor" and application["submission_status"] != "Verified":
        abort(403, description="Supervisors may inspect verified applications only.")

    try:
        stored_file = get_gridfs().get(ObjectId(file_id))
        content = stored_file.read()
    except NoFile:
        abort(404, description="Stored document is unavailable.")

    response = send_file(
        io.BytesIO(content),
        mimetype=document["content_type"],
        as_attachment=False,
        download_name=secure_filename(document["file_name"]),
        max_age=0,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'self'"
    write_audit(g.current_user, "document_streamed", str(application["_id"]), f"Inline preview: {document['type']}")
    return response
