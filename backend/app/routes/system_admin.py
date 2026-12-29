import re
from datetime import datetime, timezone

from bson import ObjectId
from flask import Blueprint, g, jsonify, request
from pymongo.errors import DuplicateKeyError

from backend.app.database import get_db
from backend.app.routes.common import json_safe, to_public_user
from backend.app.security import VALID_ROLES, hash_password, role_required
from backend.app.services.audit import write_audit

system_admin_bp = Blueprint("system_admin", __name__, url_prefix="/api/system")
NIC_PATTERN = re.compile(r"^(?:\d{12}|\d{9}[vVxX]|[A-Z0-9-]{5,24})$")


@system_admin_bp.get("/users")
@role_required("administrator")
def list_users():
    users = get_db().users.find({}, {"password_hash": 0}).sort("created_at", -1).limit(500)
    return jsonify([to_public_user(user) for user in users])


@system_admin_bp.post("/users")
@role_required("administrator")
def create_officer_account():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(detail="A JSON object is required."), 400
    nic = str(data.get("nic_number", "")).strip().upper()
    name = str(data.get("full_name", "")).strip()
    password = str(data.get("password", ""))
    department = str(data.get("department", "")).strip()
    role = str(data.get("role", "")).strip().lower()
    if not NIC_PATTERN.fullmatch(nic) or not 2 <= len(name) <= 150:
        return jsonify(detail="Enter a valid NIC and full name."), 400
    if role not in VALID_ROLES or role == "administrator":
        return jsonify(detail="Administrator accounts cannot be provisioned through this endpoint."), 400
    if not 12 <= len(password) <= 256 or not department:
        return jsonify(detail="Use a 12-to-256-character password and provide a department."), 400

    user = {
        "nic_number": nic,
        "full_name": name,
        "password_hash": hash_password(password),
        "role": role,
        "department": department,
        "is_active": True,
        "created_at": datetime.now(timezone.utc),
    }
    try:
        result = get_db().users.insert_one(user)
    except DuplicateKeyError:
        return jsonify(detail="An account with this NIC already exists."), 409
    user["_id"] = result.inserted_id
    write_audit(g.current_user, "user_created", str(result.inserted_id), f"Created {role} account")
    return jsonify(to_public_user(user)), 201


@system_admin_bp.patch("/users/<user_id>")
@role_required("administrator")
def change_user(user_id):
    if not ObjectId.is_valid(user_id):
        return jsonify(detail="User not found."), 404
    target = get_db().users.find_one({"_id": ObjectId(user_id)})
    if not target:
        return jsonify(detail="User not found."), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(detail="A JSON object is required."), 400
    updates = {}
    if "role" in data:
        role = str(data["role"]).strip().lower()
        if role not in VALID_ROLES:
            return jsonify(detail="Unsupported account role."), 400
        updates["role"] = role
    if "is_active" in data:
        if not isinstance(data["is_active"], bool):
            return jsonify(detail="is_active must be a boolean."), 400
        updates["is_active"] = data["is_active"]
    if not updates:
        return jsonify(detail="Provide a role or is_active change."), 400
    if target["_id"] == g.current_user["_id"] and (
        updates.get("role", target.get("role")) != "administrator"
        or updates.get("is_active", target.get("is_active", True)) is False
    ):
        return jsonify(detail="You cannot remove your own administrator access."), 409

    if target.get("role") == "administrator" and (
        updates.get("role") not in (None, "administrator") or updates.get("is_active") is False
    ):
        active_admins = get_db().users.count_documents({"role": "administrator", "is_active": True})
        if active_admins <= 1:
            return jsonify(detail="The last active administrator cannot be demoted or disabled."), 409

    get_db().users.update_one({"_id": target["_id"]}, {"$set": updates})
    action = "user_role_changed" if "role" in updates else "user_activation_changed"
    write_audit(g.current_user, action, user_id, f"Changed account fields: {', '.join(sorted(updates))}")
    target.update(updates)
    return jsonify(to_public_user(target))


@system_admin_bp.get("/audit-logs")
@role_required("administrator")
def list_audit_logs():
    try:
        limit = min(max(int(request.args.get("limit", 100)), 1), 500)
    except ValueError:
        return jsonify(detail="limit must be an integer from 1 to 500."), 400
    logs = get_db().audit_logs.find().sort("timestamp", -1).limit(limit)
    return jsonify([json_safe(log) | {"id": str(log["_id"])} for log in logs])
