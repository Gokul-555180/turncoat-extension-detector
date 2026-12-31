"""Guards the values that the documentation also states."""

from backend import config


def test_ports():
    assert (
        config.BACKEND_PORT,
        config.LOGIN_SITE_PORT,
        config.COLLECTOR_PORT,
        config.PROXY_PORT,
        config.FRONTEND_PORT,
        config.WEBSOCKET_SINK_PORT,
    ) == (5000, 5001, 5002, 8080, 5173, 5003)


def test_browser_runs_wait_30_seconds():
    assert config.SANDBOX_WAIT_SECONDS == 30
    assert config.SANDBOX_TIMEOUT_SECONDS > 2 * config.SANDBOX_WAIT_SECONDS


def test_score_values():
    assert config.POINTS_SENSITIVE_PERMISSION == 15
    assert config.POINTS_ALL_WEBSITES == 15
    assert config.POINTS_NEW_SERVER == 20
    assert config.POINTS_DECOY_SENT == 50
    assert (config.MEDIUM_FROM, config.HIGH_FROM) == (30, 60)


def test_upload_limits():
    assert config.MAX_UPLOAD_BYTES == 20 * 1024 * 1024
    assert config.MAX_UNPACKED_BYTES == 50 * 1024 * 1024
    assert config.MAX_FILE_COUNT == 2000


def test_waiting_uploads_are_kept_for_one_hour():
    assert config.MAX_WAITING_SECONDS == 60 * 60
