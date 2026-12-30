"""Unit and integration tests for the Twilio WhatsApp integration."""

import base64
import hashlib
import hmac

import pytest

from app.modules import whatsapp_twilio as wa

pytest_plugins = ["test_agents"]


def _sign(url: str, params: dict[str, str], token: str) -> str:
    payload = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    digest = hmac.new(token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode("ascii")


def test_twilio_signature_verification():
    url = "https://demo.ngrok-free.app/webhooks/whatsapp/twilio"
    params = {"From": "whatsapp:+919876543210", "Body": "No water in Nanded", "MessageSid": "SM123"}
    token = "test-twilio-auth-token"
    sig = _sign(url, params, token)
    assert wa.verify_twilio_signature(url, params, sig, token)
    assert not wa.verify_twilio_signature(url, params, "bad-sig", token)
    assert not wa.verify_twilio_signature(url, {**params, "Body": "Tampered"}, sig, token)
    assert not wa.verify_twilio_signature(url, params, sig, "")
    assert not wa.verify_twilio_signature("", params, sig, token)


def test_reconstruct_public_url_respects_proxy_headers():
    url = wa.reconstruct_public_url(
        "http",
        "127.0.0.1:8000",
        "/webhooks/whatsapp/twilio",
        "",
        {
            "X-Forwarded-Proto": "https, http",
            "X-Forwarded-Host": "demo.ngrok-free.app, internal",
            "Host": "127.0.0.1:8000",
        },
    )
    assert url == "https://demo.ngrok-free.app/webhooks/whatsapp/twilio"
    fallback = wa.reconstruct_public_url(
        "http",
        "127.0.0.1:8000",
        "/webhooks/whatsapp/twilio",
        "a=1",
        {"X-Forwarded-Proto": "javascript", "Host": "localhost:8000"},
    )
    assert fallback == "http://localhost:8000/webhooks/whatsapp/twilio?a=1"


def test_media_url_ssrf_and_redirect_guards():
    assert (
        wa.validate_media_url(
            "https://api.twilio.com/2010-04-01/Accounts/AC1/Messages/MM1/Media/ME1",
            require_twilio_host=True,
        ).startswith("https://api.twilio.com/")
    )
    for bad in (
        "http://api.twilio.com/media",
        "https://evil.example.com/media",
        "https://user:pass@api.twilio.com/media",
        "https://127.0.0.1/media",
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.5/secret",
        "https://localhost/internal",
    ):
        with pytest.raises(ValueError):
            wa.validate_media_url(bad, require_twilio_host=True)
    # Redirect target may be a non-Twilio public HTTPS host (auth header is dropped).
    assert wa.validate_media_url(
        "https://mmg.whatsapp.net/file.jpg", require_twilio_host=False
    ).startswith("https://")
    with pytest.raises(ValueError):
        wa.validate_media_url("https://192.168.1.10/x", require_twilio_host=False)


def test_mime_location_and_command_helpers():
    assert wa.normalize_mime("audio/ogg; codecs=opus") == "audio/ogg"
    assert wa.normalize_mime("IMAGE/JPEG; charset=utf-8") == "image/jpeg"
    assert wa.parse_location("19.1383", "77.3210") == (19.1383, 77.321)
    assert wa.parse_location("91", "77") is None
    assert wa.parse_location("nan", "77") is None
    assert wa.extract_tracking_id("status grv-2026-abcdef123456") == "GRV-2026-ABCDEF123456"
    assert wa.extract_tracking_id("No water supply") is None
    assert wa.classify_command("hi", "IDLE") == "help"
    assert wa.classify_command("cancel", "AWAITING_CONFIRM") == "cancel"
    assert wa.classify_command("YES", "AWAITING_CONFIRM") == "confirm"
    assert wa.classify_command("होय", "AWAITING_CONFIRM") == "confirm"
    assert wa.classify_command("yes", "IDLE") == "text"
    assert wa.classify_command("status GRV-2026-AAA111", "IDLE") == "status"
    assert wa.wa_hash("whatsapp:+919876543210") != "whatsapp:+919876543210"
    assert len(wa.wa_hash("whatsapp:+919876543210")) == 12


def test_webhook_rejects_bad_signature_and_enqueues_valid(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.config import settings
    from app.workers import jobs

    app = FastAPI()
    app.include_router(wa.router)
    client = TestClient(app)

    enqueued = []
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    monkeypatch.setattr(settings, "twilio_auth_token", "secret-token")
    monkeypatch.setattr(
        jobs.process_whatsapp_message, "delay", lambda payload: enqueued.append(payload)
    )

    data = {
        "MessageSid": "SM0001",
        "From": "whatsapp:+919876543210",
        "Body": "Irregular water supply in Nanded",
        "Latitude": "19.1383",
        "Longitude": "77.3210",
        "MediaContentType0": "audio/ogg; codecs=opus",
    }
    bad = client.post(
        "/webhooks/whatsapp/twilio",
        data=data,
        headers={"X-Twilio-Signature": "wrong"},
    )
    assert bad.status_code == 403
    assert enqueued == []

    url = "https://demo.ngrok-free.app/webhooks/whatsapp/twilio"
    ok = client.post(
        "/webhooks/whatsapp/twilio",
        data=data,
        headers={
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "demo.ngrok-free.app",
            "X-Twilio-Signature": _sign(url, data, "secret-token"),
        },
    )
    assert ok.status_code == 200
    assert "<Response></Response>" in ok.text
    assert len(enqueued) == 1
    assert enqueued[0]["message_sid"] == "SM0001"
    assert enqueued[0]["latitude"] == 19.1383
    assert enqueued[0]["media_type"] == "audio/ogg"


def test_end_to_end_whatsapp_flow_and_privacy(master, monkeypatch):
    from app.core.config import settings
    from app.core.database import db

    sent_messages = []
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    monkeypatch.setattr(settings, "twilio_account_sid", "AC123")
    monkeypatch.setattr(settings, "twilio_auth_token", "secret-token")
    monkeypatch.setattr(
        wa,
        "send_twilio_whatsapp",
        lambda to, body: sent_messages.append((to, body)),
    )

    wa_id = "whatsapp:+919876543210"
    base_msg = {"wa_id": wa_id, "latitude": None, "longitude": None, "media_url": None}

    # 1. Text complaint -> AWAITING_CONFIRM summary
    wa.handle_inbound_message(
        {
            **base_msg,
            "message_sid": "SM-FLOW-1",
            "text": "Irregular water supply in Nanded for 3 days",
        }
    )
    assert len(sent_messages) == 1
    assert "YES" in sent_messages[-1][1]

    # 2. Duplicate MessageSid is ignored
    wa.handle_inbound_message(
        {
            **base_msg,
            "message_sid": "SM-FLOW-1",
            "text": "Irregular water supply in Nanded for 3 days",
        }
    )
    assert len(sent_messages) == 1

    # 3. Confirm registers grievance in DB
    wa.handle_inbound_message({**base_msg, "message_sid": "SM-FLOW-2", "text": "YES"})
    assert len(sent_messages) == 2
    assert "GRV-" in sent_messages[-1][1]
    tracking = next(
        line.split(": ", 1)[1].strip()
        for line in sent_messages[-1][1].splitlines()
        if line.startswith("Tracking ID:")
    )

    # 4. Status query returns citizen's own case
    wa.handle_inbound_message(
        {**base_msg, "message_sid": "SM-FLOW-3", "text": f"status {tracking}"}
    )
    assert len(sent_messages) == 3
    assert tracking in sent_messages[-1][1]

    # 5. Restricted outbound notification never leaks complaint text or tracking ID
    with db() as s:
        row = s.one("select id,citizen from grievances where tracking_id=:t", t=tracking)
    with db.begin() as s:
        s.run("update grievances set restricted=true where id=:i", i=row["id"])
    wa.send_whatsapp_update(
        {
            "org": settings.org_id,
            "gid": row["id"],
            "payload": {"uid": row["citizen"], "message": "ASSIGNED", "language": "en"},
        }
    )
    assert len(sent_messages) == 4
    assert sent_messages[-1][1] == "CivicAI: You have a private update on your case."
    assert tracking not in sent_messages[-1][1]

