import os

from backend.app import create_app

if __name__ == "__main__":
    app = create_app()
    host = os.getenv("PDMS_HOST", "127.0.0.1")
    port = int(os.getenv("PDMS_PORT", "8000"))
    print(f"PDMS is available at http://{host}:{port}")
    print("Use a production WSGI server such as Gunicorn for deployment.")
    app.run(host=host, port=port, debug=False)
