import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as desklogix  # noqa: E402


class FakeDB:
    """Stands in for MySQL: every fetchall returns `rows`, and every query is recorded."""

    def __init__(self):
        self.rows = []
        self.executed = []
        self.commits = 0
        self.rowcount = 1


class _FakeCursor:
    def __init__(self, db):
        self._db = db
        self.rowcount = db.rowcount

    def execute(self, sql, params=()):
        self._db.executed.append((sql, tuple(params)))

    def fetchall(self):
        return list(self._db.rows)

    def fetchone(self):
        return self._db.rows[0] if self._db.rows else None

    def close(self):
        pass


class _FakeConnection:
    def __init__(self, db):
        self._db = db

    def cursor(self, **kwargs):
        return _FakeCursor(self._db)

    def commit(self):
        self._db.commits += 1

    def close(self):
        pass


@pytest.fixture
def fake_db(monkeypatch):
    db = FakeDB()
    monkeypatch.setattr(desklogix, 'get_db_connection', lambda: _FakeConnection(db))
    return db


@pytest.fixture
def client():
    desklogix.app.config['TESTING'] = True
    return desklogix.app.test_client()


def login_as(client, role, user_id=1):
    with client.session_transaction() as s:
        s['user_id'] = user_id
        s['role'] = role
        s['name'] = role
    return client


@pytest.fixture
def admin_client(client):
    return login_as(client, 'Admin')
