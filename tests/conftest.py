import importlib
import os
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo


@pytest.fixture()
def test_database(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.fail("Для API-тестов задайте TEST_DATABASE_URL отдельной базы PostgreSQL")
    schema = "test_" + uuid.uuid4().hex
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            monkeypatch.setenv("DATABASE_URL", make_conninfo(url, options=f"-c search_path={schema}"))
            monkeypatch.setenv("RANKER", "formula")
            monkeypatch.setenv("ROUTING_PROVIDER", "estimate")
            monkeypatch.setenv("DADATA_TOKEN", "")
            monkeypatch.setenv("MAIL_MODE", "off")
            yield
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@pytest.fixture()
def client(tmp_path, monkeypatch, test_database):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ADMIN_TOKEN", "secret")
    monkeypatch.setenv("VENUE_CATALOG", "demo")
    import app.db
    import app.main

    importlib.reload(app.db)
    importlib.reload(app.main)
    with TestClient(app.main.app) as c:
        yield c
