"""HTTP API. The full contract is in docs/API.md."""

from flask import Blueprint

api = Blueprint("api", __name__)

from backend.api import health, runs  # noqa: E402,F401  (registers the routes)
