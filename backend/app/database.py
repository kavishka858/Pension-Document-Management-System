from flask import current_app
from gridfs import GridFS
from pymongo import ASCENDING, DESCENDING, MongoClient


def create_indexes(database):
    database.users.create_index([("nic_number", ASCENDING)], unique=True, name="users_nic_unique")
    database.users.create_index([("role", ASCENDING), ("is_active", ASCENDING)], name="users_role_active")
    database.applications.create_index([("applicant_id", ASCENDING)], unique=True, name="applications_applicant_unique")
    database.applications.create_index(
        [("submission_status", ASCENDING), ("updated_at", DESCENDING)],
        name="applications_queue",
    )
    database.audit_logs.create_index([("timestamp", DESCENDING)], name="audit_timestamp")
    database.audit_logs.create_index([("actor_id", ASCENDING), ("timestamp", DESCENDING)], name="audit_actor")
    database.notifications.create_index(
        [("user_id", ASCENDING), ("created_at", DESCENDING)],
        name="notifications_user_created",
    )
    database.notifications.create_index([("user_id", ASCENDING), ("read", ASCENDING)], name="notifications_unread")


def init_database(app):
    client = app.config.get("MONGO_CLIENT")
    if client is None:
        client = MongoClient(
            app.config["MONGO_URI"],
            serverSelectionTimeoutMS=3000,
            connectTimeoutMS=3000,
            appname="SriLankaPDMS",
        )
        try:
            client.admin.command("ping")
        except Exception as exc:
            client.close()
            raise RuntimeError(
                "MongoDB is unavailable. Start MongoDB or set MONGODB_URI before running PDMS."
            ) from exc

    database = client[app.config["MONGO_DB_NAME"]]
    create_indexes(database)
    app.extensions["mongo_client"] = client
    app.extensions["mongo_db"] = database
    app.extensions["gridfs"] = GridFS(database)


def get_db():
    return current_app.extensions["mongo_db"]


def get_gridfs():
    return current_app.extensions["gridfs"]
