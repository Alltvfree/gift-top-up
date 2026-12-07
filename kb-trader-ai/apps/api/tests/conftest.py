import os
import tempfile

_dir = tempfile.mkdtemp()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_dir}/test.db")
os.environ.setdefault("JWT_SECRET", "test-secret-" + "x" * 40)
os.environ.setdefault("APP_ENV", "development")

import pytest
from fastapi.testclient import TestClient

from app import ratelimit
from app.db import Base, engine
from app.main import app as fastapi_app
import app.models  # noqa: F401


@pytest.fixture(autouse=True)
def _fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    ratelimit.clear_all()
    yield


@pytest.fixture
def client():
    return TestClient(fastapi_app)
