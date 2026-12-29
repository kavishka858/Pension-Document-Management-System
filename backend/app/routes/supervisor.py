from flask import Blueprint, jsonify, request

from backend.app.database import get_db
from backend.app.routes.common import serialize_application
from backend.app.security import role_required

supervisor_bp = Blueprint("supervisor", __name__, url_prefix="/api/supervisor")


@supervisor_bp.get("/analytics")
@role_required("supervisor")
def analytics():
    grouped = {
        item["_id"]: item["count"]
        for item in get_db().applications.aggregate(
            [{"$group": {"_id": "$submission_status", "count": {"$sum": 1}}}]
        )
    }
    return jsonify(
        total=sum(grouped.values()),
        pending=grouped.get("Submitted", 0) + grouped.get("Under Review", 0),
        verified=grouped.get("Verified", 0),
        rejected=grouped.get("Resubmission Required", 0),
        draft=grouped.get("Draft", 0),
    )


@supervisor_bp.get("/applications")
@role_required("supervisor")
def verified_applications():
    status_filter = request.args.get("status", "Verified")
    if status_filter != "Verified":
        return jsonify(detail="Supervisors may inspect verified applications only."), 403
    applications = get_db().applications.find({"submission_status": "Verified"}).sort("updated_at", -1).limit(500)
    return jsonify([serialize_application(application) for application in applications])
