from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app import db, mail
from scripts import notify_launch

ROOT = "/api/family"
AUTH = {"email": "Parent@example.org", "password": "original password"}
SIGNUP = {**AUTH, "plan": {"name": "Семья"}}


@pytest.fixture
def inbox(client, monkeypatch):
    messages = []
    monkeypatch.setenv("MAIL_MODE", "mailpit")
    monkeypatch.setattr(mail, "send_code", lambda *args: messages.append(args))
    return messages


def ask(client, purpose="verify", email=AUTH["email"]):
    return client.post(ROOT + "/email-code", json={"email": email, "purpose": purpose})


def owner(client):
    return client.get(ROOT + "/session").json()["owner"]


def test_confirmation_registration_and_reset(client, inbox):
    assert client.post(ROOT + "/register", json=SIGNUP).status_code == 422
    assert not owner(client)
    assert ask(client).json() == {"ok": True}
    assert ask(client).status_code == 202 and len(inbox) == 1
    address, purpose, code = inbox[0]
    assert address == "parent@example.org" and purpose == "verify" and len(code) == 8
    assert client.post(ROOT + "/register", json={**SIGNUP, "code": code}).status_code == 201
    uid = owner(client)
    assert uid
    second = TestClient(client.app)
    assert second.post(ROOT + "/login", json=AUTH).json()["owner"] == uid
    assert ask(client, "reset", "absent@example.org").json() == {"ok": True}
    assert len(inbox) == 1
    assert ask(client, "reset").json() == {"ok": True}
    assert inbox[-1][1] == "reset"
    change = {**AUTH, "password": "a different password", "code": inbox[-1][2]}
    assert second.post(ROOT + "/reset-password", json=change).is_success
    assert second.post(ROOT + "/reset-password", json=change).status_code == 422
    assert not owner(client) and not owner(second)
    assert client.post(ROOT + "/login", json=AUTH).status_code == 401
    change.pop("code")
    assert client.post(ROOT + "/login", json=change).json()["plan"] == SIGNUP["plan"]
    assert owner(client) == uid


def test_failures_expiry_resend_and_purpose(client, inbox, monkeypatch):
    ask(client)
    code = inbox[0][2]
    assert client.post(ROOT + "/reset-password", json={**AUTH, "code": code}).status_code == 422
    other = {**SIGNUP, "email": "different@example.org", "code": code}
    assert client.post(ROOT + "/register", json=other).status_code == 422
    bad = f"{(int(code)+1) % 10**8:08d}"
    for attempt in [bad] * 5 + [code]:
        assert client.post(ROOT + "/register", json={**SIGNUP, "code": attempt}).status_code == 422
    with db.conn() as c:
        entry = c.execute("SELECT * FROM family_email_codes").fetchone()
        assert entry["attempts_left"] == 0 and entry["verifier"] != code.encode()
        c.execute("UPDATE family_email_codes SET sent_at=now()-interval '61 seconds'")
    ask(client)
    assert len(inbox) == 2
    signup = {**SIGNUP, "code": inbox[-1][2]}
    monkeypatch.setenv("MAIL_MODE", "unisender")
    assert client.post(ROOT + "/register", json=signup).status_code == 422
    monkeypatch.setenv("MAIL_MODE", "mailpit")
    with db.conn() as c:
        c.execute("UPDATE family_email_codes SET expires_at=now()-interval '1 second'")
    assert client.post(ROOT + "/register", json=signup).status_code == 422
    assert not owner(client)


def test_existing_account_needs_confirmation_once_per_mode(client, monkeypatch):
    assert ask(client).status_code == 503
    uid = client.post(ROOT + "/register", json=SIGNUP).json()["owner"]
    codes = []
    monkeypatch.setattr(mail, "send_code", lambda *args: codes.append(args[-1]))
    for mode in ("mailpit", "unisender"):
        monkeypatch.setenv("MAIL_MODE", mode)
        assert not owner(client)
        challenge = client.post(ROOT + "/login", json=AUTH)
        assert challenge.status_code == 202 and challenge.json() == {"verification_required": True}
        assert not owner(client)
        ask(client)
        assert client.post(ROOT + "/login", json={**AUTH, "code": codes[-1]}).json()["owner"] == uid
        assert client.post(ROOT + "/login", json=AUTH).json()["plan"] == SIGNUP["plan"]
    monkeypatch.setenv("MAIL_MODE", "mailpit")
    ask(client, "reset")
    assert len(codes) == 2


def test_unisender_tls_and_sender(monkeypatch):
    monkeypatch.setenv("MAIL_MODE", "unisender")
    monkeypatch.setenv("SMTP_HOST", "wrong.example.org")
    with pytest.raises(ValueError):
        mail.validate()
    monkeypatch.setenv("SMTP_HOST", "smtp.go1.unisender.ru")
    monkeypatch.setenv("MAIL_FROM", "robot@example.org")
    monkeypatch.setenv("SMTP_USER", "user")
    monkeypatch.setenv("SMTP_PASSWORD", "test-key")
    server = MagicMock()
    monkeypatch.setattr(mail.smtplib, "SMTP", server)
    mail.send_code("family@example.org", "reset", "00000012")
    server.assert_called_once_with("smtp.go1.unisender.ru", 587, timeout=12)
    session = server.return_value.__enter__.return_value
    assert [call[0] for call in session.method_calls] == ["starttls", "login", "send_message"]
    assert session.starttls.call_args.kwargs["context"].check_hostname
    session.login.assert_called_once_with("user", "test-key")
    msg = session.send_message.call_args.args[0]
    assert msg["To"] == "family@example.org"
    assert "00000012" in msg.get_body(("plain",)).get_content()
    assert "00000012" in msg.get_body(("html",)).get_content()
    assert "test-key" not in msg.as_string()


def test_launch_explicit_consent_and_deduplication(client, monkeypatch, inbox):
    with db.conn() as c:
        c.execute("""INSERT INTO waitlist(email,created_at,consent_at)
                     VALUES ('skip@example.org',1,NULL), ('yes@example.org',1,2)""")
    monkeypatch.setenv("LAUNCH_URL", "http://example.org")
    with pytest.raises(ValueError):
        notify_launch.notify(5)
    monkeypatch.setenv("LAUNCH_URL", "https://example.org")
    mailer = MagicMock()
    monkeypatch.setattr(mail, "send_launch", mailer)
    assert notify_launch.counts("mailpit")["pending"] == 1
    assert not mailer.called
    assert notify_launch.notify(5) and notify_launch.notify(5)
    mailer.assert_called_once_with("yes@example.org", "https://example.org")
    assert notify_launch.counts("mailpit") == {"pending": 0, "accepted": 1, "uncertain": 0}
    assert notify_launch.counts("unisender")["pending"] == 1
    client.post("/api/waitlist", json={"email": "pending@example.org", "consent": True}).raise_for_status()
    mailer.side_effect = TimeoutError()
    assert not notify_launch.notify(5)
    assert notify_launch.notify(5)
    assert mailer.call_count == 2 and notify_launch.counts("mailpit")["uncertain"] == 1
