"""
Face Attendance System - Flask Backend
Run: python app.py
"""

from flask import Flask
from flask_cors import CORS
from config import Config
from database import init_db
from routes.mahasiswa import mahasiswa_bp
from routes.absensi import absensi_bp
from routes.face import face_bp

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    # CORS - allow Next.js dev server
    CORS(app, resources={r"/api/*": {"origins": ["http://localhost:3000", "http://127.0.0.1:3000"]}})

    # Init DB connection pool
    init_db(app)

    # Register blueprints
    app.register_blueprint(mahasiswa_bp, url_prefix="/api/mahasiswa")
    app.register_blueprint(absensi_bp,   url_prefix="/api/absensi")
    app.register_blueprint(face_bp,      url_prefix="/api/face")

    @app.route("/api/health")
    def health():
        return {"status": "ok", "message": "Face Attendance API is running"}

    return app

if __name__ == "__main__":
    app = create_app()
    app.run(host="0.0.0.0", port=5000, debug=True)