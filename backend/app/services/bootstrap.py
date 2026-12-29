from datetime import datetime, timezone

from backend.app.security import hash_password


def create_bootstrap_administrator(app):
    nic = str(app.config.get("BOOTSTRAP_ADMIN_NIC", "")).strip().upper()
    password = str(app.config.get("BOOTSTRAP_ADMIN_PASSWORD", ""))
    if not nic and not password:
        return
    if not nic or len(password) < 12:
        raise RuntimeError("Configure both BOOTSTRAP_ADMIN_NIC and a 12-character BOOTSTRAP_ADMIN_PASSWORD.")

    users = app.extensions["mongo_db"].users
    if users.find_one({"nic_number": nic}):
        return
    result = users.insert_one(
        {
            "nic_number": nic,
            "full_name": app.config["BOOTSTRAP_ADMIN_NAME"],
            "password_hash": hash_password(password),
            "role": "administrator",
            "department": app.config["BOOTSTRAP_ADMIN_DEPARTMENT"],
            "is_active": True,
            "created_at": datetime.now(timezone.utc),
        }
    )
    app.extensions["mongo_db"].audit_logs.insert_one(
        {
            "actor_id": None,
            "role": "system",
            "action": "administrator_bootstrapped",
            "target_id": str(result.inserted_id),
            "remarks": "Initial system administrator account provisioned from server configuration.",
            "timestamp": datetime.now(timezone.utc),
        }
    )
