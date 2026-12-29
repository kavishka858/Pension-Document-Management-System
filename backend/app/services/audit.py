from datetime import datetime, timezone

from backend.app.database import get_db


def write_audit(actor, action, target_id, remarks=""):
    actor_id = str(actor["_id"]) if actor else None
    role = actor.get("role", "anonymous") if actor else "anonymous"
    get_db().audit_logs.insert_one(
        {
            "actor_id": actor_id,
            "role": role,
            "action": action,
            "target_id": str(target_id),
            "remarks": str(remarks)[:2000],
            "timestamp": datetime.now(timezone.utc),
        }
    )


def notify_user(user_id, application_id, message):
    get_db().notifications.insert_one(
        {
            "user_id": str(user_id),
            "application_id": str(application_id),
            "message": message,
            "created_at": datetime.now(timezone.utc),
            "read": False,
        }
    )
