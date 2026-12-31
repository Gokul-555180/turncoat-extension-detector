"""Every port, limit and scoring value, kept in one place."""

from pathlib import Path

APP_NAME = "turncoat"
APP_VERSION = "0.1.0"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Holds the database and uploads. Ignored by git.
INSTANCE_DIR = PROJECT_ROOT / "instance"

# Turncoat is a local tool, so it never listens on other network interfaces.
HOST = "127.0.0.1"
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
BACKEND_PORT = 5000
LOGIN_SITE_PORT = 5001
COLLECTOR_PORT = 5002
PROXY_PORT = 8080
FRONTEND_PORT = 5173
# Answers WebSockets that an extension opens. Only exists inside the sandbox.
WEBSOCKET_SINK_PORT = 5003

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # for each ZIP
MAX_UNPACKED_BYTES = 50 * 1024 * 1024
MAX_FILE_COUNT = 2000
MAX_MANIFEST_BYTES = 1024 * 1024

# An accepted upload that no check has started on is deleted after this long.
MAX_WAITING_SECONDS = 60 * 60
CLEANUP_INTERVAL_SECONDS = 60

# How long the worker waits after an unexpected error before it tries again.
WORKER_RETRY_SECONDS = 5

# File analysis. The limits stop a hostile extension from flooding the report
# or the memory. Each applies to one type of finding, so that a flood of one
# type can never hide another.
MAX_FINDINGS_PER_TYPE = 100
MAX_MATCHES_PER_TYPE = 10_000
MIN_OBFUSCATED_NAMES = 20  # names such as _0x3fa2c1 in one file
MIN_ESCAPED_LETTERS = 50  # ordinary letters written as \x61 in one file
LONG_DELAY_MS = 60 * 60 * 1000

SENSITIVE_PERMISSIONS = frozenset(
    {"cookies", "webRequest", "scripting", "tabs", "history", "clipboardRead"}
)

# Browser runs. An update check has two, so it takes a little over a minute.
SANDBOX_WAIT_SECONDS = 30
SANDBOX_TIMEOUT_SECONDS = 120  # for one run, start to finish
SANDBOX_CHECK_TIMEOUT_SECONDS = 20
PAGE_TIMEOUT_SECONDS = 15
# A run that records more than this fails. Dropping the rest silently would
# let an extension hide a request behind a flood.
MAX_RECORDED_REQUESTS = 5000
MAX_RECORDED_BYTES = 50 * 1024 * 1024

# Update-check score only. First-install checks have no score.
POINTS_SENSITIVE_PERMISSION = 15
POINTS_ALL_WEBSITES = 15
POINTS_NEW_SERVER = 20
POINTS_DECOY_SENT = 50

# Lowest score that belongs to each level.
MEDIUM_FROM = 30
HIGH_FROM = 60
