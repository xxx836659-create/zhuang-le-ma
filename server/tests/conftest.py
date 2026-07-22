from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from server.app.db import db
from server.app.main import app
from server.app.settings import settings


@pytest.fixture()
def client(tmp_path):
    original_path = db.path
    db.path = tmp_path / "test.db"
    db.initialize()
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        db.path = original_path


@pytest.fixture()
def admin_headers():
    return {"X-Admin-Key": settings.admin_api_key}
