"""Only this computer's own pages may talk to the backend."""

import pytest

from backend import create_app
from backend.tests.zips import sample_zip


@pytest.mark.parametrize("host", ["127.0.0.1:5000", "localhost:5000", "LOCALHOST:5000"])
def test_own_addresses_are_allowed(client, host):
    assert client.get("/api/health", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize(
    "host",
    [
        "attacker.example",
        "attacker.example:5000",
        "localhost.attacker.example:5000",
        "127.0.0.1",
        "localhost:5001",
        "127.0.0.1:5173",
        "0.0.0.0:5000",
        "[::1]:5000",
        "",
    ],
)
def test_other_hosts_are_rejected(client, host):
    response = client.get("/api/health", headers={"Host": host})

    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "forbidden_host"


def test_host_must_use_the_chosen_port(tmp_path):
    client = create_app(tmp_path, port=5050).test_client()

    def status(host):
        return client.get("/api/health", headers={"Host": host}).status_code

    assert status("127.0.0.1:5050") == 200
    assert status("127.0.0.1:5000") == 403


@pytest.mark.parametrize(
    "origin",
    [
        "https://attacker.example",
        "null",
        "http://localhost:5001",
        "https://127.0.0.1:5000",
        "chrome-extension://abcdefghijklmnop",
        "",
    ],
)
def test_other_websites_cannot_upload(upload, upload_dir, origin):
    response = upload(single=sample_zip("notes-v1"), headers={"Origin": origin})

    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "forbidden_origin"
    assert not upload_dir.exists()


@pytest.mark.parametrize("origin", ["http://127.0.0.1:5000", "http://localhost:5173"])
def test_own_pages_can_upload(upload, origin):
    response = upload(single=sample_zip("notes-v1"), headers={"Origin": origin})

    assert response.status_code == 202


def test_errors_are_json(client):
    response = client.get("/api/nothing-here")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"
