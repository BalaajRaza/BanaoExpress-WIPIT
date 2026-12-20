"""The public contact form."""
import httpx
import pytest

from app.api import contact
from app.core import mailer, turnstile

GOOD = {"name": "Ada Lovelace", "email": "ada@example.com", "company": "Analytical", "message": "We'd like a demo for our team."}


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setenv("WIPIT_TEST_EMAIL", "1")
    monkeypatch.setenv("RESEND_API_KEY", "re_test_not_real")
    monkeypatch.setattr(mailer, "outbox", sent)
    monkeypatch.setattr(contact, "_recent", {})
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    return sent


def test_sends_to_the_contact_address_with_reply_to_the_visitor(client, outbox):
    res = client.post("/api/v1/contact", json=GOOD)
    assert res.status_code == 202, res.text
    msg = outbox[-1]
    assert msg["to"] == "contact@wipit.dev" and msg["reply_to"] == "ada@example.com"
    assert "We'd like a demo" in msg["text"] and "Analytical" in msg["text"]


def test_needs_no_sign_in_even_with_security_on(client, outbox, monkeypatch):
    monkeypatch.setenv("WIPIT_TEST_SECURITY", "1")
    assert client.post("/api/v1/contact", json=GOOD).status_code == 202


def test_field_errors_are_named(client, outbox):
    res = client.post("/api/v1/contact", json={**GOOD, "email": "not-an-email", "message": "hi there!!"})
    assert res.status_code == 422
    assert set(res.json()["detail"]["fields"]) == {"email"}
    assert outbox == []


def test_a_name_cannot_inject_email_headers(client, outbox):
    client.post("/api/v1/contact", json={**GOOD, "name": "Eve\r\nBcc: victim@example.com"})
    assert "\n" not in outbox[-1]["subject"] and "\r" not in outbox[-1]["subject"]


def test_turnstile_is_required_when_configured(client, outbox, monkeypatch):
    monkeypatch.setenv("WIPIT_TEST_TURNSTILE", "1")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "1x0000000000000000000000000000000AA")
    assert client.post("/api/v1/contact", json=GOOD).status_code == 400
    monkeypatch.setattr(turnstile.httpx, "post", lambda *a, **k: httpx.Response(200, json={"success": True},
                                                                                request=httpx.Request("POST", "x")))
    assert client.post("/api/v1/contact", json={**GOOD, "turnstile_token": "ok"}).status_code == 202


def test_floods_are_slowed_down(client, outbox):
    codes = [client.post("/api/v1/contact", json=GOOD).status_code for _ in range(contact.LIMIT + 1)]
    assert codes[:contact.LIMIT] == [202] * contact.LIMIT and codes[-1] == 429


def test_without_email_set_up_it_says_where_to_write_instead(client, monkeypatch):
    monkeypatch.setattr(contact, "_recent", {})
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    res = client.post("/api/v1/contact", json=GOOD)
    assert res.status_code == 503 and "contact@wipit.dev" in res.json()["detail"]
