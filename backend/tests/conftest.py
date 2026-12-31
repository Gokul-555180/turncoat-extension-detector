import hashlib
import io

import pytest
from flask.testing import FlaskClient

from backend import create_app


class LocalClient(FlaskClient):
    """Opens the app at its real address, port included."""

    def open(self, *args, **kwargs):
        kwargs.setdefault("base_url", "http://127.0.0.1:5000")
        return super().open(*args, **kwargs)

@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path)


@pytest.fixture
def database(tmp_path):
    return tmp_path / "turncoat.db"


@pytest.fixture
def upload_dir(tmp_path):
    return tmp_path / "uploads"


@pytest.fixture
def client(app):
    app.test_client_class = LocalClient
    return app.test_client()


@pytest.fixture
def upload(client):
    """Upload ZIPs the way the browser does, with optional changes."""

    def send(mode="first_install", headers=None, fields=None, **files):
        data = {"mode": mode}
        for role, content in files.items():
            data[f"{role}_sha256"] = hashlib.sha256(content).hexdigest()
            data[role] = (io.BytesIO(content), f"{role}.zip")
        data.update(fields or {})
        return client.post("/api/runs", data=data, headers=headers)

    return send
