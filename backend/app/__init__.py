"""
Automated Pension Document Management System (PDMS)
Backend Application Package
"""
__version__ = "2.0.0"
import os
from pathlib import Path

from flask import Flask, jsonify, send_from_directory
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from werkzeug.exceptions import HTTPException

from backend.app.config import FRONTEND_DIR, Config, TestingConfig
from backend.app.database import init_database
from backend.app.services.bootstrap import create_bootstrap_administrator


def create_app(config_overrides=None):
    app = Flask(__name__, static_folder=None)
    app.config.from_object(TestingConfig if os.getenv("PDMS_ENV") == "test" else Config)
    if config_overrides:
        app.config.update(config_overrides)

    if os.getenv("PDMS_ENV") == "production":
        jwt_secret = app.config.get("JWT_SECRET_KEY", "")
        app_secret = app.config.get("SECRET_KEY", "")
        if (
            not os.getenv("JWT_SECRET_KEY")
            or not os.getenv("SECRET_KEY")
            or not jwt_secret
            or len(jwt_secret) < 32
            or not app_secret
            or len(app_secret) < 32
            or jwt_secret == app_secret
        ):
            raise RuntimeError("Set distinct, unique SECRET_KEY and JWT_SECRET_KEY values of at least 32 characters.")

    JWTManager(app)
    origins = app.config.get("CORS_ORIGINS") or (["*"] if app.config.get("TESTING") else [])
    if origins:
        CORS(app, resources={r"/api/*": {"origins": origins}})

    init_database(app)
    create_bootstrap_administrator(app)

    from backend.app.routes import register_blueprints

    register_blueprints(app)

    @app.get("/api/health")
    def health():
        return jsonify(status="healthy", service="Sri Lanka PDMS")

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        return jsonify(detail=error.description), error.code

    @app.errorhandler(413)
    def handle_too_large(_error):
        return jsonify(detail="The request exceeds the maximum permitted upload size."), 413

    @app.errorhandler(Exception)
    def handle_unexpected_error(error):
        app.logger.exception("Unhandled PDMS request error", exc_info=error)
        return jsonify(detail="An unexpected server error occurred."), 500

    @app.get("/")
    def frontend_home():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.get("/<path:asset_path>")
    def frontend_assets(asset_path):
        root = Path(FRONTEND_DIR).resolve()
        candidate = (root / asset_path).resolve()
        if root not in candidate.parents or not candidate.is_file():
            return jsonify(detail="Not found."), 404
        return send_from_directory(FRONTEND_DIR, asset_path)

    return app
