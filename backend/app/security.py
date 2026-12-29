import hashlib
import hmac
from functools import wraps

from bson import ObjectId
from flask import current_app, g, jsonify
from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request
from werkzeug.security import check_password_hash, generate_password_hash

ROLE_ALIASES = {"officer": "applicant", "admin": "administrator", "system_admin": "administrator"}
VALID_ROLES = {"applicant", "verifier", "supervisor", "administrator"}


def normalize_role(role):
    normalized = str(role or "").strip().lower()
    normalized = ROLE_ALIASES.get(normalized, normalized)
    if normalized not in VALID_ROLES:
        raise ValueError(f"Unsupported role: {role}")
    return normalized


def hash_password(password):
    return generate_password_hash(password, method="scrypt")


def verify_password(password, password_hash):
    if not isinstance(password_hash, str):
        return False
    if not password_hash.startswith("scrypt:"):
        legacy_hash = hashlib.sha256(("pdms_salt_2026_" + password).encode("utf-8")).hexdigest()
        return hmac.compare_digest(legacy_hash, password_hash)
    return check_password_hash(password_hash, password)


def to_mongo_id(value):
    if isinstance(value, ObjectId):
        return value
    if ObjectId.is_valid(str(value)):
        return ObjectId(str(value))
    return str(value)


def role_required(*allowed_roles):
    roles = {normalize_role(role) for role in allowed_roles}

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            verify_jwt_in_request()
            user_id = str(get_jwt_identity())
            user = current_app.extensions["mongo_db"].users.find_one({"_id": to_mongo_id(user_id)})
            if not user or not user.get("is_active", False):
                return jsonify(detail="Account is unavailable. Please contact the system administrator."), 401

            try:
                current_role = normalize_role(user.get("role"))
            except ValueError:
                return jsonify(detail="Account role is not configured."), 403
            if current_role not in roles:
                return jsonify(detail="You do not have permission to access this resource."), 403

            g.current_user = user
            g.current_role = current_role
            return view(*args, **kwargs)

        return wrapped

    return decorator
