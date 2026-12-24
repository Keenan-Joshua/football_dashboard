"""Shared pytest fixtures for the fbd test suite."""

import pytest

from fbd import store


@pytest.fixture
def db(tmp_path):
    """A temp SQLite DB path with the schema initialized."""
    path = tmp_path / "test.db"
    store.init_db(path)
    yield str(path)
