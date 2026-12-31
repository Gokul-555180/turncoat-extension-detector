"""Turncoat backend."""

from pathlib import Path

from flask import Flask

from backend import config
from backend.api import api
from backend.db import init_db


def create_app(database: Path | None = None) -> Flask:
    """Build the Flask app. Tests pass their own database path."""
    app = Flask(__name__, static_folder=None)
    app.config["DATABASE"] = database or config.INSTANCE_DIR / "turncoat.db"
    # Rejects requests for any other host name, so a website that points its
    # own domain at 127.0.0.1 cannot read this API.
    app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]

    init_db(app.config["DATABASE"])
    app.register_blueprint(api, url_prefix="/api")
    return app
