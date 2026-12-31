import pytest

from backend import create_app


@pytest.fixture
def database(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def client(database):
    return create_app(database).test_client()
