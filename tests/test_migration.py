import sqlite3

import pytest

from app import accounts, db
from scripts.migrate_sqlite import migrate


def test_migration_and_sequences(client, tmp_path):
    source = tmp_path / "pilot.sqlite"
    salt = bytes(range(16))
    password = "long password"
    with sqlite3.connect(source) as old:
        old.executescript("""
            CREATE TABLE users(id,profile,created_at,last_seen);
            INSERT INTO users VALUES ('old','{}',1,2);
            CREATE TABLE waitlist(id,email,created_at);
            INSERT INTO waitlist VALUES (12,'before@example.org',123);
            CREATE TABLE events(id,user_id,type,payload,created_at);
            INSERT INTO events VALUES (42,'old','hello','{}',123);
            CREATE TABLE family_accounts(id,email,salt,verifier,guide_uid,plan,revision);
        """)
        old.execute(
            "INSERT INTO family_accounts VALUES (?,?,?,?,?,?,?)",
            (
                "family",
                "old@example.org",
                salt,
                accounts.derive(password, salt),
                "old",
                '{"name":"Семья"}',
                2,
            ),
        )
    snapshot = source.read_bytes()
    assert migrate(source)["waitlist"] == 1 and snapshot == source.read_bytes()
    with pytest.raises(ValueError, match="пустой"):
        migrate(source)
    login = client.post("/api/family/login", json={"email": "old@example.org", "password": password})
    assert login.json()["revision"] == 2 and login.json()["beta_uid"] == "old"
    client.post("/api/waitlist", json={"email": "after@example.org", "consent": True}).raise_for_status()
    db.log("old", "again")
    with db.conn() as c:
        assert c.execute("SELECT max(id) FROM waitlist").fetchone()["max"] == 13
        assert c.execute("SELECT max(id) FROM events").fetchone()["max"] == 43
        assert c.execute("SELECT plan FROM users").fetchone()["plan"] is None
