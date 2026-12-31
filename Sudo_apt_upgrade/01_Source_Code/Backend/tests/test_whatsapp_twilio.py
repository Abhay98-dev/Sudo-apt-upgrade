import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime
from io import BytesIO
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from test_agents import master, run  # noqa: F401
from test_cases import act
from test_person_c import _jpeg_bytes, _textured_image

from app import main
from app.core.database import db, settings
from app.modules import media
from app.modules import whatsapp_flow as flow
from app.modules import whatsapp_twilio as wa
from app.modules import whatsapp_ui as ui
from app.modules.common import emit
from app.modules.whatsapp_text import LANGS, status_label, t

WA = "whatsapp:+919999000001"
PATH = "/webhooks/whatsapp/twilio"
LOCAL = "http://testserver" + PATH
SID, TOKEN = "AC" + "0" * 32, "test-token"
MEDIA = "https://api.twilio.com/2010-04-01/Accounts/AC1/Messages/MM1/Media/ME1"
COMPLAINT = "Irregular water supply in Nanded for 3 days"


def _sign(url, params, token=TOKEN):
    payload = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    digest = hmac.new(token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode("ascii")


# --- transport helpers -------------------------------------------------------------------


def test_signature():
    params = {"From": WA, "Body": "hello", "MessageSid": "SM1"}
    good = _sign(LOCAL, params)
    assert wa.verify_twilio_signature(LOCAL, params, good, TOKEN)
    assert wa.verify_twilio_signature(LOCAL, params, f" {good} ", TOKEN)
    assert not wa.verify_twilio_signature(LOCAL, params | {"Body": "tampered"}, good, TOKEN)
    assert not wa.verify_twilio_signature(LOCAL + "/", params, good, TOKEN)
    assert not wa.verify_twilio_signature(LOCAL, params, good, "other-token")
    assert not wa.verify_twilio_signature(LOCAL, params, good, "")
    assert not wa.verify_twilio_signature("", params, good, TOKEN)
    assert not wa.verify_twilio_signature(LOCAL, params, "", TOKEN)


def test_public_url():
    forwarded = {"X-Forwarded-Proto": "https, http", "X-Forwarded-Host": "civic.example"}
    assert (
        wa.reconstruct_public_url("http", "internal:8000", PATH, "", forwarded)
        == "https://civic.example" + PATH
    )
    assert (
        wa.reconstruct_public_url("http", "internal:8000", PATH, "a=1", {})
        == "http://internal:8000" + PATH + "?a=1"
    )
    odd = wa.reconstruct_public_url("http", "internal:8000", PATH, "", {"X-Forwarded-Proto": "x"})
    assert odd.startswith("http://")


def test_location_and_split():
    assert wa.parse_location("19.1383", "77.3210") == pytest.approx((19.1383, 77.321))
    assert wa.parse_location("91", "77") is None
    assert wa.parse_location("19", "181") is None
    assert wa.parse_location("nan", "77") is None
    assert wa.parse_location("", "") is None
    assert wa.split_message("  hello  ") == ["hello"]
    parts = wa.split_message("word " * 2000)
    assert 1 < len(parts) <= 4
    assert all(0 < len(part) <= 1500 for part in parts)
    assert len(wa.wa_hash(WA)) == 12
    assert "9999" not in wa.wa_hash(WA)


@pytest.mark.parametrize(
    "url",
    [
        "http://api.twilio.com/media",
        "https://user:secret@api.twilio.com/media",
        "https://api.twilio.com:8443/media",
        "https://localhost/media",
        "https://127.0.0.1/media",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/media",
        "https://storage.internal/media",
    ],
)
def test_media_url_refused(url):
    with pytest.raises(ValueError):
        wa.validate_media_url(url, require_twilio_host=False)


def test_media_url_hosts(monkeypatch):
    assert wa.validate_media_url(MEDIA, require_twilio_host=True) == MEDIA
    other = "https://media.example.com/file"
    assert wa.validate_media_url(other, require_twilio_host=False) == other
    with pytest.raises(ValueError, match="Twilio"):
        wa.validate_media_url(other, require_twilio_host=True)

    def resolves(address):
        return lambda *a, **k: [(2, 1, 6, "", (address, 443))]

    monkeypatch.setattr(wa.socket, "getaddrinfo", resolves("93.184.216.34"))
    assert wa.validate_media_url(other, require_twilio_host=False, resolve=True) == other
    monkeypatch.setattr(wa.socket, "getaddrinfo", resolves("10.0.0.5"))
    with pytest.raises(ValueError, match="not allowed"):
        wa.validate_media_url(other, require_twilio_host=False, resolve=True)

    def fails(*a, **k):
        raise OSError("no such host")

    monkeypatch.setattr(wa.socket, "getaddrinfo", fails)
    with pytest.raises(ValueError, match="does not resolve"):
        wa.validate_media_url(other, require_twilio_host=False, resolve=True)


# --- webhook -----------------------------------------------------------------------------


@pytest.fixture
def hook(monkeypatch):
    queued = []
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    monkeypatch.setattr(settings, "twilio_auth_token", TOKEN)
    monkeypatch.setattr(settings, "twilio_account_sid", SID)
    monkeypatch.setattr(settings, "whatsapp_webhook_url", "")
    monkeypatch.setattr(main, "limit", lambda key, maximum: None)
    monkeypatch.setattr(wa, "_enqueue", queued.append)
    api = FastAPI()
    api.include_router(wa.router)
    return TestClient(api), queued


def message(**extra):
    base = {"AccountSid": SID, "MessageSid": "SM" + uuid4().hex, "From": WA, "Body": "Pothole"}
    return base | extra


def post(client, params, url=LOCAL, signature=None):
    signed = _sign(url, params) if signature is None else signature
    return client.post(PATH, data=params, headers={"X-Twilio-Signature": signed})


def test_webhook_accepts_signed_message(hook):
    client, queued = hook
    params = message(
        Body=" Pothole near the school ",
        NumMedia="1",
        MediaUrl0=MEDIA,
        MediaContentType0="image/jpeg; charset=binary",
        Latitude="19.1383",
        Longitude="77.3210",
    )
    r = post(client, params)
    assert r.status_code == 200, r.text
    assert r.text == wa.EMPTY_TWIML
    assert len(queued) == 1
    job = queued[0]
    assert job["message_sid"] == params["MessageSid"]
    assert job["wa_id"] == WA
    assert job["text"] == "Pothole near the school"
    assert job["media"] == [{"url": MEDIA, "type": "image/jpeg"}]
    assert float(job["latitude"]) == pytest.approx(19.1383)
    assert float(job["longitude"]) == pytest.approx(77.321)


def test_webhook_refusals(hook, monkeypatch):
    client, queued = hook
    assert post(client, message(), signature="bad").status_code == 403
    assert post(client, message(), signature=_sign(LOCAL + "x", message())).status_code == 403
    assert post(client, message(AccountSid="AC" + "9" * 32)).status_code == 403
    assert post(client, message(Body="x" * 70_000)).status_code == 413
    body = message()
    wrong_type = client.post(PATH, json=body, headers={"X-Twilio-Signature": _sign(LOCAL, body)})
    assert wrong_type.status_code == 415
    no_sid = message()
    del no_sid["MessageSid"]
    assert post(client, no_sid).status_code == 422
    assert post(client, message(From="+919999000001")).status_code == 422
    assert queued == []
    monkeypatch.setattr(settings, "whatsapp_enabled", False)
    assert post(client, message()).status_code == 503
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    monkeypatch.setattr(settings, "twilio_account_sid", "")
    assert post(client, message()).status_code == 503
    assert queued == []


def test_webhook_status_callback_and_limits(hook, monkeypatch):
    client, queued = hook
    callback = post(client, message(MessageStatus="delivered"))
    assert callback.status_code == 200
    assert queued == []

    def limited(key, maximum):
        if key.startswith("wa:"):
            raise HTTPException(429, "Too many requests")

    monkeypatch.setattr(main, "limit", limited)
    quiet = post(client, message())
    assert quiet.status_code == 200
    assert quiet.text == wa.EMPTY_TWIML
    assert queued == []

    def broken(payload):
        raise OSError("broker down")

    monkeypatch.setattr(main, "limit", lambda key, maximum: None)
    monkeypatch.setattr(wa, "_enqueue", broken)
    assert post(client, message()).status_code == 503


def test_webhook_fixed_url(hook, monkeypatch):
    client, queued = hook
    public = "https://civic.example" + PATH
    monkeypatch.setattr(settings, "whatsapp_webhook_url", public + "#rc=3&rp=5xx")
    assert post(client, message(), url=public + "#rc=3&rp=5xx").status_code == 200
    assert post(client, message(), url=public).status_code == 200
    assert post(client, message(), url=LOCAL).status_code == 403
    assert len(queued) == 2


# --- conversation ------------------------------------------------------------------------


@pytest.fixture
def chat(master, monkeypatch):  # noqa: F811
    sent, pushed = [], []
    monkeypatch.setattr(wa, "safe_reply", lambda to, body: sent.append(body) or True)
    monkeypatch.setattr(
        wa,
        "send_twilio_whatsapp",
        lambda to, body="", **kw: pushed.append((to, body, kw)) or True,
    )
    return master, sent, pushed


def inbound(text="", **extra):
    base = {
        "message_sid": "SM" + uuid4().hex,
        "wa_id": WA,
        "text": text,
        "latitude": None,
        "longitude": None,
        "address": "",
        "media": [],
    }
    return base | extra


def say(sent, text="", **extra):
    sent.clear()
    assert flow.handle_inbound_message(inbound(text, **extra)) == "done"
    return sent[-1] if sent else ""


def one(query, **params):
    with db.begin() as s:
        row = s.one(query, o=settings.org_id, **params)
        return dict(row) if row else None


def sql(query, **params):
    with db.begin() as s:
        s.run(query, o=settings.org_id, **params)


def session():
    return one("select * from whatsapp_sessions where org=:o and wa_id=:w", w=WA)


def case(uid):
    return one("select * from grievances where org=:o and citizen=:u", u=uid)


def settle(sent, reply):
    """Answer the intake questions until the summary is shown."""
    for _ in range(4):
        ses = session()
        if ses["state"] == "AWAITING_CONFIRM":
            return reply
        if (ses["pending_action"] or {}).get("kind") == "policy":
            raise AssertionError(reply)
        reply = say(sent, "C004" if t("en", "ask_category") in reply else "Nanded")
    raise AssertionError(reply)


def file_case(sent):
    say(sent, "english")
    summary = settle(sent, say(sent, COMPLAINT))
    reply = say(sent, "YES")
    track = flow.TRACK.search(reply)
    assert track, reply
    return summary, reply, track.group(0).upper()


def push(code, g):
    payload = {"uid": str(g["citizen"]), "message": code, "language": "en"}
    flow.send_whatsapp_update({"org": g["org"], "gid": g["id"], "payload": payload})


def test_conversation_basics(chat):
    _, sent, _ = chat
    assert flow.handle_inbound_message({"message_sid": "", "wa_id": WA, "text": "hi"}) == "done"
    assert flow.handle_inbound_message(inbound("hi", wa_id="+919999000001")) == "done"
    assert sent == []

    assert say(sent, "hi")
    assert session()["state"] == "IDLE"
    assert t("en", "too_short") in say(sent, "abc")
    assert t("en", "nothing_to_confirm") in say(sent, "yes")
    assert t("en", "unknown_case", id="GRV-NOPE-1") in say(sent, "status GRV-NOPE-1")
    assert t("en", "no_cases") in say(sent, "my reports")
    assert t("en", "privacy") in say(sent, "privacy")
    assert t("en", "media_unsupported") in say(sent, media=[{"url": MEDIA, "type": "video/mp4"}])

    assert t("en", "location_saved") in say(sent, latitude=19.1383, longitude=77.321)
    spot = session()["pending_location"]
    assert spot["latitude"] == pytest.approx(19.1383)
    assert spot["confirmed_by_user"] is True

    again = inbound("hi")
    assert flow.handle_inbound_message(again) == "done"
    sent.clear()
    assert flow.handle_inbound_message(again) == "duplicate"
    assert sent == []
    held = inbound("hi")
    sql("insert into whatsapp_processed_messages(message_sid) values(:m)", m=held["message_sid"])
    assert flow.handle_inbound_message(held) == "busy"
    assert sent == []

    say(sent, "english")
    summary = settle(sent, say(sent, COMPLAINT))
    assert t("en", "confirm_prompt") in summary
    assert session()["active_draft_id"]
    assert t("en", "edit_hint") in say(sent, "no")
    settle(sent, say(sent, "The tank near the bus stand is also empty"))
    ses = session()
    draft = one("select body from drafts where org=:o and id=:i", i=ses["active_draft_id"])
    assert "bus stand" in draft["body"]["text"]
    assert COMPLAINT in draft["body"]["text"]

    assert t("en", "cancelled") in say(sent, "cancel")
    ses = session()
    assert ses["state"] == "IDLE"
    assert ses["active_draft_id"] is None
    assert case(ses["uid"]) is None


def test_report_status_and_clarification(chat, monkeypatch):
    portal, sent, pushed = chat
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    summary, reply, track = file_case(sent)
    assert t("en", "confirm_prompt") in summary
    assert t("en", "registered") in reply
    assert t("en", "track_id", id=track) in reply
    ses = session()
    assert ses["state"] == "IDLE"
    assert ses["active_draft_id"] is None
    g = case(ses["uid"])
    assert g["tracking_id"] == track
    assert COMPLAINT in g["original_text"]
    assert ses["focus_gid"] == g["id"]

    head = t("en", "status_head", id=track, status=status_label("en", g["status"]))
    assert head in say(sent, f"status {track}")
    assert head in say(sent, track.lower())
    assert track in say(sent, "my reports")
    assert t("en", "nothing_to_confirm") in say(sent, "yes")

    asked = act(
        portal("reviewer"),
        {"id": str(g["id"]), "version": g["version"]},
        "clarify",
        note="Which area exactly?",
    )
    assert asked.status_code == 200, asked.text
    status = say(sent, f"status {track}")
    assert t("en", "status_question", question="Which area exactly?") in status
    assert t("en", "push_reply_here") in status
    assert session()["pending_action"] == {"kind": "reply", "gid": str(g["id"])}
    assert t("en", "reply_sent", id=track) in say(sent, "Near the old bus stand in ward 4")
    assert session()["pending_action"] is None
    assert case(ses["uid"])["status"] != "AWAITING_CLARIFICATION"

    run("notify")
    queued = one("select count(*) n from outbox_events where org=:o and kind='whatsapp'")
    assert queued["n"] >= 1
    run("whatsapp")
    assert pushed
    assert {to for to, _, _ in pushed} == {WA}
    left = one("select count(*) n from outbox_events where org=:o and kind='whatsapp' and not done")
    assert left["n"] == 0


def test_status_pushes(chat, monkeypatch):
    _, sent, pushed = chat
    _, _, track = file_case(sent)
    g = case(session()["uid"])

    push("ASSIGNED", g)
    assert len(pushed) == 1
    to, body, extra = pushed[-1]
    assert to == WA
    assert track in body
    assert extra == {}
    push("SUBMITTED", g)
    assert len(pushed) == 1

    sql("update grievances set restricted=true where org=:o and id=:g", g=g["id"])
    push("ASSIGNED", g)
    assert len(pushed) == 2
    assert track not in pushed[-1][1]
    assert t("en", "private_update") in pushed[-1][1]
    sql("update grievances set restricted=false where org=:o and id=:g", g=g["id"])

    old = "update whatsapp_sessions set last_inbound_at=now()-interval '2 days' where org=:o"
    sql(old)
    push("ASSIGNED", g)
    assert len(pushed) == 2
    monkeypatch.setattr(settings, "twilio_update_content_sid", "HX123")
    push("ASSIGNED", g)
    assert len(pushed) == 3
    assert pushed[-1][1] == ""
    assert pushed[-1][2]["content_sid"] == "HX123"
    assert pushed[-1][2]["variables"]["1"] == track

    assert t("en", "stopped") in say(sent, "stop")
    assert session()["opted_out"] is True
    push("ASSIGNED", g)
    assert len(pushed) == 3
    say(sent, "start")
    assert session()["opted_out"] is False
    push("ASSIGNED", g)
    assert len(pushed) == 4
    assert track in pushed[-1][1]

    say(sent, "marathi")
    ses = session()
    assert (ses["language"], ses["language_fixed"]) == ("mr", True)
    assert t("mr", "too_short") in say(sent, "abc")
    push("ASSIGNED", g)
    assert t("mr", "track_id", id=track) in pushed[-1][1]


def test_feedback_close_reopen_and_forget(chat):
    _, sent, pushed = chat
    _, _, track = file_case(sent)
    ses = session()
    g = case(ses["uid"])
    assert say(sent, "close") == t("en", "none_eligible")
    assert case(ses["uid"])["status"] == g["status"]

    sql("update grievances set status='RESOLVED' where org=:o and id=:g", g=g["id"])
    assert t("en", "status_resolved") in say(sent, f"status {track}")
    assert t("en", "ask_rate") in say(sent, "rate")
    assert t("en", "rate_thanks", id=track) in say(sent, "rate 5 quick fix")
    assert t("en", "closed", id=track) in say(sent, "close")
    assert case(ses["uid"])["status"] == "CLOSED"
    assert t("en", "reopened", id=track) in say(sent, f"reopen {track} still broken there")
    assert case(ses["uid"])["status"] not in ("RESOLVED", "CLOSED")

    assert t("en", "deleted") in say(sent, "delete my data")
    assert session() is None
    gone = one(
        "select wa_id, opted_out from whatsapp_sessions where org=:o and uid=:u", u=ses["uid"]
    )
    assert gone["wa_id"].startswith("deleted:")
    assert gone["opted_out"] is True
    before = len(pushed)
    push("ASSIGNED", g)
    assert len(pushed) == before


@pytest.fixture
def spoken(chat, monkeypatch):
    """Voice notes switched on. The returned dict holds what the speech service will hear."""
    said = {"text": ""}
    monkeypatch.setattr(settings, "speech_api_key", "test-speech")
    monkeypatch.setattr(settings, "whatsapp_allow_ai", True)
    monkeypatch.setattr(settings, "storage_service_credential", "test-storage")
    monkeypatch.setattr(settings, "supabase_url", "https://storage.example")
    monkeypatch.setattr(wa, "download_twilio_media", lambda url: (b"sound", "audio/ogg"))
    monkeypatch.setattr(flow, "sanitize", lambda data, mime: data)
    monkeypatch.setattr(flow, "storage", lambda *a, **k: None)
    monkeypatch.setattr(flow.providers, "transcribe", lambda *a: said["text"])
    return said


def voice(sent):
    return say(sent, media=[{"url": MEDIA, "type": "audio/ogg"}])


def asked(sent, portal, track):
    """The officer asks a question and the citizen opens it in the chat."""
    g = case(session()["uid"])
    act(
        portal("reviewer"),
        {"id": str(g["id"]), "version": g["version"]},
        "clarify",
        note="Which area exactly?",
    )
    say(sent, f"status {track}")
    want = {"kind": "reply", "gid": str(g["id"])}
    assert session()["pending_action"] == want
    return want


def test_first_voice_note_can_answer_an_officer(chat, spoken):
    portal, sent, _ = chat
    _, _, track = file_case(sent)
    asked(sent, portal, track)
    earlier = str(uuid4())
    sql(
        "update whatsapp_sessions set pending_attachments=cast(:a as jsonb) where org=:o and wa_id=:w",
        a=json.dumps([earlier]),
        w=WA,
    )
    spoken["text"] = "It is the lane behind the bus stand"
    assert t("en", "voice_ask") in voice(sent)
    assert t("en", "voice_ask") in voice(sent)  # a second one must not bury the question either
    reply = say(sent, "yes")
    assert t("en", "voice_heard", text=spoken["text"]) in reply
    assert t("en", "reply_sent", id=track) in reply
    ses = session()
    assert ses["pending_action"] is None and ses["voice_consent_at"]
    # The answer went to the case. Only the photo sent before it waits for the next report.
    assert ses["pending_attachments"] == [earlier] and ses["pending_transcript"] is False


def test_question_survives_a_refused_voice_note(chat, spoken):
    portal, sent, _ = chat
    _, _, track = file_case(sent)
    want = asked(sent, portal, track)
    assert t("en", "voice_ask") in voice(sent)
    assert t("en", "voice_discarded") in say(sent, "no")
    assert session()["pending_action"] == want
    assert t("en", "voice_ask") in voice(sent)
    assert t("en", "reply_sent", id=track) in say(sent, "The lane behind the bus stand")
    ses = session()
    assert ses["pending_action"] is None and ses["voice_consent_at"] is None


def test_forget_clears_unused_voice_transcripts(chat, spoken):
    _, sent, _ = chat
    say(sent, "english")
    uid = session()["uid"]
    spoken["text"] = COMPLAINT
    voice(sent)
    say(sent, "yes")
    kept = "select transcript from attachments where org=:o and owner_id=:u"
    assert one(kept, u=uid)["transcript"] == COMPLAINT
    ses = session()
    assert len(ses["pending_attachments"]) == 1 and ses["pending_transcript"] is True
    assert t("en", "deleted") in say(sent, "delete my data")
    assert one(kept, u=uid)["transcript"] is None


# --- buttons and lists -------------------------------------------------------------------

HOOK = "https://civic.example" + PATH
BURST = "The water pipe near our lane has burst"


@pytest.fixture
def taps(chat, monkeypatch):
    """Interactive messages switched on, with Twilio and Redis replaced by local stand-ins."""
    _, sent, pushed = chat
    store, cards = {}, []
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    monkeypatch.setattr(settings, "whatsapp_interactive", True)
    monkeypatch.setattr(settings, "whatsapp_webhook_url", "")
    monkeypatch.setattr(ui, "_get", store.get)
    monkeypatch.setattr(ui, "_set", lambda k, v, ttl, nx=False: store.update({k: v}) or True)
    monkeypatch.setattr(ui, "_pop", lambda k: store.pop(k, None))
    monkeypatch.setattr(ui, "sid_for", lambda key, force=False: "HX" + key)

    def content(to, sid, variables, callback=""):
        cards.append((sid, variables, callback))
        return "MM" + uuid4().hex

    monkeypatch.setattr(wa, "send_content", content)
    monkeypatch.setattr(flow, "GAP", 0)
    return sent, cards, store, pushed


LATIN = "Aamchya ithe panyachi pipe futliye"


def analysis():
    draft = session()["active_draft_id"]
    return one("select analysis from drafts where org=:o and id=:i", i=draft)["analysis"]


def test_marathi_and_hindi_in_latin_letters(chat):
    _, sent, _ = chat
    reply = say(sent, LATIN)
    ses = session()
    assert (ses["language"], ses["language_fixed"]) == ("mr", False)
    assert t("mr", "ask_taluka").split("{")[0] in reply
    assert (analysis()["category"], analysis()["method"]) == ("C003", "local")
    summary = say(sent, "Nanded")
    assert session()["state"] == "AWAITING_CONFIRM"
    assert t("mr", "confirm_prompt") in summary
    assert LATIN in summary
    assert t("mr", "cancelled") in say(sent, "cancel")

    reply = say(sent, "pani ki pipe toot gayi hai")
    assert session()["language"] == "hi"
    assert t("hi", "ask_taluka").split("{")[0] in reply
    assert analysis()["category"] == "C003"
    say(sent, "cancel")

    # Words both languages share, and plain English, leave the language as it is.
    say(sent, "light band, rasta kharab")
    assert session()["language"] == "hi"
    say(sent, "cancel")
    say(sent, "The streetlight outside the school is not working")
    assert session()["language"] == "en"
    say(sent, "cancel")

    # A language the citizen chose is never changed by what they type.
    say(sent, "english")
    reply = say(sent, LATIN)
    ses = session()
    assert (ses["language"], ses["language_fixed"]) == ("en", True)
    assert t("en", "ask_taluka").split("{")[0] in reply
    assert analysis()["category"] == "C003"


def rows(values, step):
    """(id, title) of every row in the variables of a sent list."""
    return [(values[str(n)], values[str(n + 1)]) for n in range(3, len(values) + 1, step)]


def clean(values):
    return all(v and "\n" not in v and len(v) <= 900 for v in values.values())


def test_templates_fit_whatsapp_limits():
    made = ui.specs()
    assert len(made) == 31
    assert len({x["friendly_name"] for x in made.values()}) == 31
    for key, spec in made.items():
        (kind, content), sample = next(iter(spec["types"].items())), spec["variables"]
        used = {n for n in map(str, range(1, 40)) if "{{" + n + "}}" in json.dumps(content)}
        assert used == set(sample) and all(sample.values()), key
        assert len(content["body"]) <= 1024 and spec["language"] in LANGS
        if kind == "twilio/quick-reply":
            assert 2 <= len(content["actions"]) <= 3, key
            assert all(0 < len(a["title"]) <= 20 and a["id"] for a in content["actions"]), key
            assert not any("{{" in a["title"] + a["id"] for a in content["actions"]), key
        else:
            assert kind == "twilio/list-picker" and 2 <= len(content["items"]) <= 10, key
    for lang in LANGS:
        body = made[f"card_{lang}"]["types"]["twilio/quick-reply"]["body"]
        assert all("{{" + str(n) + "}}" in body for n in range(1, 7))
        assert flow.TAPS.get(flow._key(t(lang, "btn_confirm"))) == "yes"
        assert flow.TAPS.get(flow._key(t(lang, "btn_fixed"))) == "close"


def test_render_guards():
    assert ui._line("  a\n b  ", 10) == "a b"
    assert ui._line("", 10) == "—"
    assert ui._line(None, 10) == "—"
    assert ui._line("x" * 30, 10) == "x" * 9 + "…"
    lst = {"kind": "list", "body": "b", "button": "c"}
    assert ui._render("en", {"kind": "card", "vars": ["a"]}) is None
    assert ui._render("en", {"kind": "yesno", "body": " "}) is None
    assert ui._render("en", {"kind": "nonsense", "body": "b"}) is None
    assert ui._render("en", lst | {"items": [("a", "A")]}) is None
    assert ui._render("en", lst | {"items": [("a", "A"), ("a", "B")]}) is None
    assert ui._render("en", lst | {"items": [("a", "A"), ("", "B")]}) is None
    assert ui._render("en", lst | {"items": [(str(n), "T") for n in range(11)]}) is None
    assert ui._render("en", lst | {"body": "", "items": [("a", "A"), ("b", "B")]}) is None
    key, values, tapped = ui._render("mr", lst | {"items": [("a", "A" * 40, "n"), ("b", "B")]})
    assert key == "listd_2" and values["4"] == "A" * 23 + "…" and values["8"] == "—"
    assert tapped == [("A" * 23 + "…", "a"), ("B", "b")]
    key, values, _ = ui._render("hi", {"kind": "fixed", "body": "line one\nline two"})
    assert key == "fixed_hi" and values == {"1": "line one line two"}
    assert ui._render("en", {"kind": "lang"}) == ("lang", {}, [(b, a) for a, b in ui.LANG_BUTTONS])


def test_refused_account_stops_template_calls(monkeypatch):
    store, calls, account = {}, [], ["trial"]
    monkeypatch.setattr(settings, "twilio_account_sid", SID)
    monkeypatch.setattr(settings, "twilio_auth_token", TOKEN)
    monkeypatch.setattr(ui, "_get", store.get)
    monkeypatch.setattr(ui, "_set", lambda k, v, ttl, nx=False: store.update({k: v}) or True)
    monkeypatch.setattr(ui, "_pop", lambda k: store.pop(k, None))
    monkeypatch.setattr(ui, "_MEM", {})
    monkeypatch.setattr(ui, "_OFF", {})

    def api(method, url, **kw):
        calls.append(method)
        request = httpx.Request(method, url)
        if account[0] == "trial":
            body = {"code": 20003, "message": "This feature is not available on a Trial account."}
            return httpx.Response(401, json=body, request=request)
        if method == "GET":
            return httpx.Response(200, json={"contents": [], "meta": {}}, request=request)
        return httpx.Response(201, json={"sid": "HX" + uuid4().hex}, request=request)

    monkeypatch.setattr(ui, "_api", api)
    assert ui.sid_for("lang") == "" and calls == ["GET"]
    # The refusal covers the account, so no other template is asked for, in any worker.
    assert ui.sid_for("card_en") == "" and calls == ["GET"]
    assert "Trial account" in ui.refused()
    monkeypatch.setattr(ui, "_OFF", {})
    assert ui.sid_for("list_3") == "" and calls == ["GET"]
    # sync asks again, and stops at the first refusal.
    assert not any(ui.sync().values()) and calls == ["GET", "GET"]
    account[0] = "upgraded"
    made = ui.sync()
    assert len(made) == 31 and all(v.startswith("HX") for v in made.values())
    assert ui.refused() == "" and ui.sid_for("lang") == made["lang"]


def test_taps_file_a_report(taps):
    sent, cards, store, _ = taps
    say(sent, "english")
    say(sent, BURST, hook=HOOK)
    sid, values, callback = cards[-1]
    assert (sid, callback) == ("HXlistd_10", HOOK)
    assert values["1"] == t("en", "list_service") and len(values) == 32 and clean(values)
    assert rows(values, 3)[-1] == ("more:9", t("en", "list_more"))
    assert values["32"] == "10–18 / 30"
    assert not any(t("en", "ask_category") in x for x in sent)
    assert store["wa:ui:hook"] == HOOK

    say(sent, "", tap="more:9")
    codes = [code for code, _ in rows(cards[-1][1], 3)]
    assert "C004" in codes and codes[-1] == "more:18" and sent == []
    assert session()["state"] == "COLLECTING"

    say(sent, "", tap="C004")
    sid, values, _ = cards[-1]
    assert sid == "HXlist_10" and values["1"] == t("en", "list_area") and clean(values)
    assert rows(values, 2)[-1][0] == "more:9"

    say(sent, "", tap="Ardhapur")
    sid, values, _ = cards[-1]
    assert sid == "HXcard_en" and session()["state"] == "AWAITING_CONFIRM"
    assert len(values) == 6 and clean(values)
    assert [values[n] for n in "1235"] == [
        "Irregular water supply",
        "Water Supply Department",
        "Ardhapur",
        BURST,
    ]

    track = flow.TRACK.search(say(sent, "", tap="yes"))
    g = case(session()["uid"])
    assert track and g["tracking_id"] == track.group(0).upper()
    assert session()["state"] == "IDLE"


def test_typed_titles_act_like_taps(taps):
    sent, cards, store, _ = taps
    say(sent, "english")
    say(sent, BURST, hook=HOOK)
    # A list row's title coming back as plain text is matched to the row that was shown.
    say(sent, f"  {t('en', 'list_more').upper()} ")
    assert "C004" in [code for code, _ in rows(cards[-1][1], 3)]
    say(sent, "", tap="C004")
    say(sent, "", tap="Ardhapur")
    assert cards[-1][0] == "HXcard_en"
    # A button's own label always works, even when nothing is remembered about the last send.
    for key in [k for k in store if k.startswith("wa:ui:last:")]:
        del store[key]
    assert flow.TRACK.search(say(sent, t("en", "btn_confirm")))
    assert case(session()["uid"])


def test_refused_interactive_falls_back_to_text(taps, monkeypatch):
    sent, _, store, _ = taps
    say(sent, "english")
    forgot = []

    def refuse(to, sid, variables, callback=""):
        request = httpx.Request("POST", "https://api.twilio.com")
        raise httpx.HTTPStatusError(
            "bad", request=request, response=httpx.Response(400, request=request)
        )

    monkeypatch.setattr(wa, "send_content", refuse)
    monkeypatch.setattr(ui, "forget", forgot.append)
    assert t("en", "ask_category") in say(sent, BURST, hook=HOOK)
    assert forgot == ["listd_10"]

    monkeypatch.setattr(wa, "send_content", lambda *a, **k: "")
    assert say(sent, "", tap="more:9", hook=HOOK)
    assert forgot == ["listd_10"]
    assert not any(k.startswith("wa:ui:MM") for k in store)

    # Without a public HTTPS address for delivery reports, only plain text is sent.
    store.clear()
    monkeypatch.setattr(wa, "send_content", lambda *a, **k: pytest.fail("no card expected"))
    assert say(sent, "", tap="more:9", hook="http://localhost:8000" + PATH)
    assert store == {}


def test_undelivered_interactive_is_resent_as_text(taps, monkeypatch):
    sent, cards, store, _ = taps
    kept = {}
    monkeypatch.setattr(
        ui,
        "_set",
        lambda k, v, ttl, nx=False: kept.update({k: ttl}) or store.update({k: v}) or True,
    )
    say(sent, "english")
    say(sent, BURST, hook=HOOK)
    sid = [k for k in store if k.startswith("wa:ui:MM")][-1].removeprefix("wa:ui:")
    to, body = ui.failed(sid)
    assert to == WA and t("en", "ask_category") in body
    assert ui.failed(sid) is None and ui.failed("") is None
    assert store[f"wa:ui:off:{wa.wa_hash(WA)}"] == "1"
    # One phone goes without buttons for a day; a refused account is asked again in an hour.
    assert kept[f"wa:ui:off:{wa.wa_hash(WA)}"] == 86400 and ui.OFF_TTL == 3600
    count = len(cards)
    assert say(sent, "", tap="more:9", hook=HOOK)
    assert len(cards) == count


def test_webhook_taps_and_delivery_failures(hook, monkeypatch):
    client, queued = hook
    assert post(client, message(Body="Confirm", ButtonPayload=" yes ")).status_code == 200
    assert post(client, message(Body="Ardhapur", ListId="Ardhapur")).status_code == 200
    assert post(client, message(Body="typed")).status_code == 200
    assert [q["tap"] for q in queued] == ["yes", "Ardhapur", ""]
    assert queued[0]["hook"] == LOCAL
    queued.clear()

    store, resent = {"wa:ui:MM1": json.dumps({"to": WA, "body": "plain"})}, []
    monkeypatch.setattr(ui, "_pop", lambda k: store.pop(k, None))
    monkeypatch.setattr(ui, "_set", lambda k, v, ttl, nx=False: store.update({k: v}) or True)
    monkeypatch.setattr(wa, "safe_reply", lambda to, body: resent.append((to, body)) or True)
    failed = {"AccountSid": SID, "MessageSid": "MM1", "To": WA, "MessageStatus": "undelivered"}
    assert post(client, failed | {"MessageSid": "MM2"}).status_code == 200
    assert resent == []
    assert post(client, failed | {"MessageStatus": "delivered"}).status_code == 200
    assert resent == []
    assert post(client, failed).status_code == 200
    assert post(client, failed | {"MessageStatus": "failed"}).status_code == 200
    assert resent == [(WA, "plain")] and queued == []
    assert store == {f"wa:ui:off:{wa.wa_hash(WA)}": "1"}


def test_language_picker_and_fixed_buttons(taps):
    sent, cards, _, pushed = taps
    say(sent, "english")
    say(sent, "language", hook=HOOK)
    assert cards[-1] == ("HXlang", {}, HOOK)
    say(sent, "", tap="marathi")
    assert session()["language"] == "mr"
    say(sent, "", tap="english")
    assert session()["language"] == "en"

    say(sent, BURST, hook=HOOK)
    say(sent, "", tap="C004")
    say(sent, "", tap="Ardhapur")
    track = flow.TRACK.search(say(sent, "", tap="yes")).group(0).upper()
    g = case(session()["uid"])
    sql("update grievances set status='RESOLVED' where org=:o and id=:g", g=g["id"])
    count = len(cards)
    push("RESOLVED", g)
    # The push has no webhook request of its own: the remembered address takes the reports.
    assert pushed and len(cards) == count + 1
    assert cards[-1] == ("HXfixed_en", {"1": t("en", "fixed_ask", id=track)}, HOOK)

    assert t("en", "ask_reopen", id=track) in say(sent, "", tap="reopen")
    assert t("en", "reopened", id=track) in say(sent, "Water is still leaking at the gate")
    assert case(session()["uid"])["status"] not in ("RESOLVED", "CLOSED")
    sql("update grievances set status='RESOLVED' where org=:o and id=:g", g=g["id"])
    assert t("en", "closed", id=track) in say(sent, "", tap="close")
    assert case(session()["uid"])["status"] == "CLOSED"


def test_protected_report_stays_out_of_templates(taps):
    sent, cards, store, _ = taps
    say(sent, "english")
    words = "A live wire is hanging over the lane beside the primary school"
    texts = list(sent)
    say(sent, words, hook=HOOK)
    for _ in range(5):
        texts += sent
        if session()["state"] == "AWAITING_CONFIRM":
            break
        asked = cards[-1][1].get("1")
        say(sent, "", tap="C004" if asked == t("en", "list_service") else "Ardhapur", hook=HOOK)
    sid, values, _ = cards[-1]
    assert sid == "HXconfirm_en" and values == {"1": t("en", "card_ask")}
    assert any(t("en", "sum_protected") in x for x in texts)
    leaked = [v for _, shown, _ in cards for v in shown.values() if "live wire" in v.casefold()]
    assert leaked == []
    assert all("live wire" not in v for v in store.values())


def test_private_case_updates_only_leave_by_whatsapp(chat, monkeypatch):
    _, sent, _ = chat
    file_case(sent)
    g = case(session()["uid"])
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    monkeypatch.setattr(settings, "simulation_gateway", True)
    monkeypatch.setattr(settings, "smtp_host", "smtp.example")

    def events():
        with db.begin() as s:
            rows = s.rows("select id,kind from outbox_events where org=:o", o=settings.org_id)
        return {r["id"]: r["kind"] for r in rows}

    def leaves():
        """Every channel that one new update about this case is queued for."""
        run("notify")
        before = events()
        with db.begin() as s:
            emit(s, g["org"], g["id"], "notify", message="ASSIGNED", recipient=str(g["citizen"]))
        run("notify")
        return sorted(k for i, k in events().items() if i not in before and k != "notify")

    assert leaves() == ["email", "simulated_delivery", "simulated_delivery", "whatsapp"]
    for flag in ("restricted", "identity_hidden"):
        sql(f"update grievances set {flag}=true where org=:o and id=:g", g=g["id"])
        assert leaves() == ["whatsapp"], flag
        sql(f"update grievances set {flag}=false where org=:o and id=:g", g=g["id"])


def test_photo_keeps_its_details_for_repair_checks(chat, spoken, monkeypatch):
    _, sent, _ = chat
    stored = []
    taken = datetime.now(UTC).strftime("%Y:%m:%d %H:%M:%S")
    camera = _jpeg_bytes(_textured_image(1), exif_time=taken, gps=(19.15, 77.31))
    monkeypatch.setattr(flow, "sanitize", media.sanitize)
    monkeypatch.setattr(flow, "storage", lambda *a, **k: stored.append(k["content"]))
    monkeypatch.setattr(wa, "download_twilio_media", lambda url: (camera, "image/jpeg"))
    picture = [{"url": MEDIA, "type": "image/jpeg"}]
    say(sent, "english")
    say(sent, media=picture)
    held = "select photo from attachments where org=:o and owner_id=:u"
    uid = session()["uid"]
    photo = one(held, u=uid)["photo"]
    assert photo == json.loads(media.describe(camera, "image/jpeg"))
    with Image.open(BytesIO(stored[0])) as img:
        assert not img.getexif()

    # A broken picture is refused and nothing is kept.
    monkeypatch.setattr(wa, "download_twilio_media", lambda url: (b"not a photo", "image/jpeg"))
    say(sent, media=picture)
    assert t("en", "photo_bad") in "\n".join(sent)
    assert len(stored) == 1
    assert one("select count(*) n from attachments where org=:o and owner_id=:u", u=uid)["n"] == 1
