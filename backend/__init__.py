"""Turncoat backend."""

from pathlib import Path

from flask import Flask

from backend import config
from backend.api import api
from backend.api.errors import register_error_handlers
from backend.api.guard import register_guard
from backend.db import init_db


def create_app(
    instance_dir: Path = config.INSTANCE_DIR, port: int = config.BACKEND_PORT
) -> Flask:
    """Build the Flask app. Tests pass their own folder."""
    app = Flask(__name__, static_folder=None)
    app.config["DATABASE"] = instance_dir / "turncoat.db"
    app.config["UPLOAD_DIR"] = instance_dir / "uploads"
    # Called after each accepted upload. __main__ sets it to wake the worker.
    app.config["ON_RUN_QUEUED"] = lambda: None

    init_db(app.config["DATABASE"])
    register_guard(app, port)
    register_error_handlers(app)
    app.register_blueprint(api, url_prefix="/api")
    return app
