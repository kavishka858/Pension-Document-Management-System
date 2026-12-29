import re
from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request
from flask_jwt_extended import create_access_token
from pymongo.errors import DuplicateKeyError

from backend.app.database import get_db
from backend.app.routes.common import to_public_user
from backend.app.security import hash_password, normalize_role, role_required, verify_password
from backend.app.services.audit import write_audit

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")
NIC_PATTERN = re.compile(r"^(?:\d{12}|\d{9}[vVxX])$")


def _validate_profile(data):
    nic = str(data.get("nic_number", "")).strip().upper()
    full_name = str(data.get("full_name", "")).strip()
    password = str(data.get("password", ""))
    service_id = str(data.get("service_id", "")).strip()
    department = str(data.get("department", "")).strip()
    retirement_date = str(data.get("retirement_date", "")).strip()

    if not NIC_PATTERN.fullmatch(nic):
        return None, "Enter a valid Sri Lankan NIC (12 digits or 9 digits followed by V/X)."
    if not 2 <= len(full_name) <= 150:
        return None, "Full name must be between 2 and 150 characters."
    if not 12 <= len(password) <= 256:
        return None, "Password must contain between 12 and 256 characters."
    if not 1 <= len(service_id) <= 80:
        return None, "A valid government Service ID is required."
    if not 2 <= len(department) <= 120:
        return None, "A valid department is required."
    try:
        datetime.strptime(retirement_date, "%Y-%m-%d")
    except ValueError:
        return None, "Retirement date must use YYYY-MM-DD format."

    return {
        "nic_number": nic,
        "full_name": full_name,
        "password": password,
        "service_id": service_id,
        "department": department,
        "retirement_date": retirement_date,
    }, None


@auth_bp.post("/register")
def register_applicant():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(detail="A JSON object is required."), 400
    profile, error = _validate_profile(data)
    if error:
        return jsonify(detail=error), 400

    database = get_db()
    now = datetime.now(timezone.utc)
    user = {
        "nic_number": profile["nic_number"],
        "full_name": profile["full_name"],
        "password_hash": hash_password(profile["password"]),
        "role": "applicant",
        "department": profile["department"],
        "service_id": profile["service_id"],
        "retirement_date": profile["retirement_date"],
        "is_active": True,
        "created_at": now,
    }
    try:
        result = database.users.insert_one(user)
    except DuplicateKeyError:
        return jsonify(detail="An account with this NIC is already registered."), 409

    user["_id"] = result.inserted_id
    application = {
        "applicant_id": str(result.inserted_id),
        "service_id": profile["service_id"],
        "department": profile["department"],
        "retirement_date": profile["retirement_date"],
        "submission_status": "Draft",
        "priority_index": 1.0,
        "uploaded_documents": [],
        "created_at": now,
        "updated_at": now,
    }
    app_result = database.applications.insert_one(application)
    write_audit(user, "account_registered", str(result.inserted_id), "Applicant self-registration")

    access_token = create_access_token(
        identity=str(result.inserted_id),
        additional_claims={"role": "applicant"},
    )
    return jsonify(
        access_token=access_token,
        token_type="Bearer",
        user=to_public_user(user),
        application_id=str(app_result.inserted_id),
    ), 201


@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(detail="A JSON object is required."), 400
    nic = str(data.get("nic_number", "")).strip().upper()
    password = str(data.get("password", ""))
    if len(password) > 256:
        write_audit(None, "login_failed", "authentication", "Credential length exceeded the allowed limit")
        return jsonify(detail="Invalid NIC number or password."), 401
    user = get_db().users.find_one({"nic_number": nic})
    if not user or not user.get("is_active", False) or not verify_password(password, user.get("password_hash", "")):
        write_audit(None, "login_failed", "authentication", "Invalid credentials or inactive account")
        return jsonify(detail="Invalid NIC number or password."), 401

    try:
        role = normalize_role(user.get("role"))
    except ValueError:
        write_audit(None, "login_failed", "authentication", "Account has an unsupported role")
        return jsonify(detail="This account is not configured for portal access."), 403
    if role != user.get("role"):
        get_db().users.update_one({"_id": user["_id"]}, {"$set": {"role": role}})
        user["role"] = role
    access_token = create_access_token(
        identity=str(user["_id"]),
        additional_claims={"role": role},
    )
    if not user.get("password_hash", "").startswith("scrypt:"):
        get_db().users.update_one(
            {"_id": user["_id"]},
            {"$set": {"password_hash": hash_password(password)}},
        )
    write_audit(user, "login", str(user["_id"]), "Successful sign-in")
    return jsonify(access_token=access_token, token_type="Bearer", user=to_public_user(user))


@auth_bp.get("/me")
@role_required("applicant", "verifier", "supervisor", "administrator")
def get_current_user():
    return jsonify(to_public_user(g.current_user))
