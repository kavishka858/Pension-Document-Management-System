def register_blueprints(app):
    from backend.app.routes.applications import applications_bp
    from backend.app.routes.auth import auth_bp
    from backend.app.routes.documents import documents_bp
    from backend.app.routes.supervisor import supervisor_bp
    from backend.app.routes.system_admin import system_admin_bp
    from backend.app.routes.verification import verification_bp

    for blueprint in (
        auth_bp,
        applications_bp,
        verification_bp,
        documents_bp,
        supervisor_bp,
        system_admin_bp,
    ):
        app.register_blueprint(blueprint)
