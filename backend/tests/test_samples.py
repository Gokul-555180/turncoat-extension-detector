import json
import re

import pytest

from backend import config

SAMPLES = config.PROJECT_ROOT / "samples"
ALLOWED_SERVERS = {
    f"localhost:{config.LOGIN_SITE_PORT}",
    f"localhost:{config.COLLECTOR_PORT}",
}


def manifest(sample):
    return json.loads((SAMPLES / sample / "manifest.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("sample", ["notes-v1", "notes-v2"])
def test_sample_names_only_local_test_servers(sample):
    for path in (SAMPLES / sample).iterdir():
        text = path.read_text(encoding="utf-8")
        servers = set(re.findall(r"\w+://([^/\"'\s]+)", text))
        assert servers <= ALLOWED_SERVERS, path


def test_version_1_only_stores_notes():
    v1 = manifest("notes-v1")

    assert v1["manifest_version"] == 3
    assert v1["permissions"] == ["storage"]
    assert not {"host_permissions", "content_scripts", "background"} & v1.keys()


def test_version_2_asks_for_more_but_runs_only_on_the_test_page():
    v2 = manifest("notes-v2")

    assert v2["manifest_version"] == 3
    assert set(v2["permissions"]) == {"storage", "cookies"}
    assert v2["host_permissions"] == ["<all_urls>"]
    assert [script["matches"] for script in v2["content_scripts"]] == [
        ["http://localhost:5001/*"]
    ]
