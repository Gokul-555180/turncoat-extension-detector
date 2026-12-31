"""Every port, limit and scoring value, kept in one place."""

from pathlib import Path

APP_NAME = "turncoat"
APP_VERSION = "0.1.0"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Holds the database and uploads. Ignored by git.
INSTANCE_DIR = PROJECT_ROOT / "instance"

# Turncoat is a local tool, so it never listens on other network interfaces.
HOST = "127.0.0.1"
BACKEND_PORT = 5000
LOGIN_SITE_PORT = 5001
COLLECTOR_PORT = 5002
PROXY_PORT = 8080
FRONTEND_PORT = 5173

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # for each ZIP
MAX_UNPACKED_BYTES = 50 * 1024 * 1024
MAX_FILE_COUNT = 2000
MAX_MANIFEST_BYTES = 1024 * 1024

# An accepted upload that no check has started on is deleted after this long.
MAX_WAITING_SECONDS = 60 * 60
CLEANUP_INTERVAL_SECONDS = 60

SENSITIVE_PERMISSIONS = frozenset(
    {"cookies", "webRequest", "scripting", "tabs", "history", "clipboardRead"}
)

# Update-check score only. First-install checks have no score.
POINTS_SENSITIVE_PERMISSION = 15
POINTS_ALL_WEBSITES = 15
POINTS_NEW_SERVER = 20
POINTS_DECOY_SENT = 50

# Lowest score that belongs to each level.
MEDIUM_FROM = 30
HIGH_FROM = 60
