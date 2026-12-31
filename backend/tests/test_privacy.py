from uuid import uuid4

import pytest
from test_agents import confirm, draft, master  # noqa: F401
from test_cases import send
from test_whatsapp_twilio import WA, chat, say, session, sql  # noqa: F401

from app.core.database import db, settings
from app.modules import privacy
from app.seed import demo_id

P = "/api/v1/privacy"
R = P + "/requests"
Q = "/api/v1/admin/privacy/requests"
PREFS = "/api/v1/preferences"
SIGN = "/api/v1/uploads/sign"


def ledger(uid):
    with db.begin() as s:
        found = s.rows(
            """select purpose,granted,language,source,reference from consent_events
            where org=:o and uid=:u order by id""",
            o=settings.org_id,
            u=uid,
        )
        return [tuple(r.values()) for r in found]


def fetch(query, **params):
    with db.begin() as s:
        row = s.one(query, o=settings.org_id, **params)
        return dict(row) if row else None


def test_overview_and_email_consent(portal):
    c, me = portal(), demo_id("citizen")
    seen = c.get(P).json()
    assert seen["officer"]["name"] == settings.grievance_officer_name
    assert seen["email"] == {"granted": False, "available": False, "changed": None}
    assert seen["history"] == [] and seen["requests"] == []
    assert seen["held"] == {"grievances": 0, "drafts": 0, "attachments": 0, "notifications": 0}

    # Saying "no" before ever saying "yes" is not a decision worth a row.
    assert c.post(PREFS + "?email=false").status_code == 200
    assert ledger(me) == []
    # The same answer twice is one decision.
    assert c.post(PREFS + "?email=true&language=mr").status_code == 200
    assert c.post(PREFS + "?email=true&language=mr").status_code == 200
    assert ledger(me) == [("email_updates", True, "mr", "web", None)]
    assert c.post(PREFS + "?email=false").status_code == 200
    assert ledger(me)[1:] == [("email_updates", False, "en", "web", None)]
    assert c.post(PREFS + "?email=true&language=xx").status_code == 422

    seen = c.get(P).json()
    assert [h["granted"] for h in seen["history"]] == [False, True]
    assert seen["email"]["granted"] is False and seen["email"]["changed"]
    # Another person sees none of it.
    other = portal("other").get(P).json()
    assert other["history"] == [] and other["email"]["changed"] is None


def test_export_is_own_data_only(portal):
    c = portal()
    made = send(c)
    assert made.status_code == 201
    out = c.get(P + "/export").json()
    assert out["account"]["id"] == str(demo_id("citizen")) and out["account"]["role"] == "citizen"
    assert [g["id"] for g in out["grievances"]] == [made.json()["id"]]
    g = out["grievances"][0]
    assert g["original_text"] == "Large pothole in the street"
    assert g["latitude"] == pytest.approx(18.52) and g["longitude"] == pytest.approx(73.85)
    assert out["status_history"] and {h["gid"] for h in out["status_history"]} == {g["id"]}
    assert c.get(P).json()["held"]["grievances"] == 1

    other = portal("other").get(P + "/export").json()
    assert other["account"]["id"] == str(demo_id("other"))
    for part in ("grievances", "status_history", "feedback", "drafts", "attachments", "consent"):
        assert other[part] == []
    assert "pothole" not in str(other)


def test_requests_and_decisions(portal):
    c = portal()
    assert c.post(R, json={"kind": "correction"}).status_code == 422
    assert c.post(R, json={"kind": "correction", "note": "abc"}).status_code == 422
    assert c.post(R, json={"kind": "sell"}).status_code == 422
    assert c.post(R, json={"kind": "erasure", "note": "x" * 501}).status_code == 422
    first = c.post(R, json={"kind": "erasure"})
    assert first.status_code == 201 and first.json()["status"] == "OPEN"
    assert c.post(R, json={"kind": "erasure"}).status_code == 409
    fix = c.post(R, json={"kind": "correction", "note": "My ward number is wrong"})
    assert fix.status_code == 201
    erase_id, fix_id = first.json()["id"], fix.json()["id"]

    # A citizen cannot see the queue or decide; staff cannot file a request as a citizen.
    assert c.get(Q).status_code == 403
    assert c.post(f"{Q}/{erase_id}", json={"decision": "done", "reply": "ok!"}).status_code == 403
    assert portal("other").get(P).json()["requests"] == []
    a = portal("admin")
    assert a.post(R, json={"kind": "erasure"}).status_code == 403

    waiting = a.get(Q).json()
    assert {w["id"] for w in waiting} == {erase_id, fix_id}
    assert all("email" not in w for w in waiting)
    assert a.get(Q + "?status=ANY").status_code == 422
    assert a.post(f"{Q}/{uuid4()}", json={"decision": "done", "reply": "ok!"}).status_code == 404
    assert a.post(f"{Q}/{erase_id}", json={"decision": "done", "reply": "x"}).status_code == 422
    assert a.post(f"{Q}/{erase_id}", json={"decision": "later", "reply": "ok!"}).status_code == 422

    done = a.post(f"{Q}/{erase_id}", json={"decision": "done", "reply": "Removed as asked"})
    assert done.status_code == 200
    assert done.json() == {
        "status": "DONE",
        "removed": {"drafts": 0, "transcripts": 0, "email": False},
    }
    assert a.post(f"{Q}/{erase_id}", json={"decision": "done", "reply": "again"}).status_code == 409
    no = a.post(f"{Q}/{fix_id}", json={"decision": "refused", "reply": "Ward is correct"})
    assert no.json() == {"status": "REFUSED", "removed": {}}
    assert a.get(Q).json() == []
    assert [w["id"] for w in a.get(Q + "?status=DONE").json()] == [erase_id]
    assert [w["id"] for w in a.get(Q + "?status=REFUSED").json()] == [fix_id]

    c = portal()
    mine = {r["id"]: r for r in c.get(P).json()["requests"]}
    assert mine[erase_id]["status"] == "DONE" and mine[erase_id]["reply"] == "Removed as asked"
    assert mine[fix_id]["status"] == "REFUSED" and mine[fix_id]["resolved"]
    assert len(c.get(P + "/export").json()["requests"]) == 2
    # A decided request no longer blocks a new one.
    assert c.post(R, json={"kind": "erasure"}).status_code == 201
    logged = fetch(
        """select count(*) filter (where event='privacy.request') asked,
        count(*) filter (where event='privacy.decision') decided from audit_logs where org=:o"""
    )
    assert logged == {"asked": 3, "decided": 2}


def test_daily_request_limit(portal):
    c = portal()
    with db.begin() as s:
        for _ in range(5):
            s.run(
                "insert into privacy_requests(org,uid,kind,status) values(:o,:u,'erasure','DONE')",
                o=settings.org_id,
                u=demo_id("citizen"),
            )
    assert c.post(R, json={"kind": "erasure"}).status_code == 429
    # The limit is per person.
    assert portal("other").post(R, json={"kind": "erasure"}).status_code == 201


def test_erasure_removes_open_work_and_keeps_the_record(master):  # noqa: F811
    c, me = master(), demo_id("citizen")
    filed = confirm(c, draft(c))
    assert filed.status_code == 201, filed.text
    left = draft(c, text="Street light near the temple is broken")
    assert c.post(PREFS + "?email=true").status_code == 200
    with db.begin() as s:
        s.run(
            """insert into attachments(org,id,owner_id,mime,size,consent,transcript)
            values(:o,:i,:u,'audio/ogg',10,true,'spoken words')""",
            o=settings.org_id,
            i=uuid4(),
            u=me,
        )
    before = c.get(P).json()["held"]
    assert before["grievances"] == 1 and before["drafts"] == 1 and before["attachments"] == 1
    assert "temple" in str(c.get(P + "/export").json()["drafts"])

    asked = c.post(R, json={"kind": "erasure", "note": "Please remove my unfinished report"})
    done = master("admin").post(
        f"{Q}/{asked.json()['id']}", json={"decision": "done", "reply": "Removed as asked"}
    )
    assert done.json()["removed"] == {"drafts": 1, "transcripts": 1, "email": True}

    row = fetch(
        "select owner_id,body,analysis,embedding,gid from drafts where org=:o and id=:i",
        i=left["id"],
    )
    assert row == {
        "owner_id": None,
        "body": {"text": "[deleted on request]"},
        "analysis": {},
        "embedding": None,
        "gid": None,
    }
    assert fetch("select transcript from attachments where org=:o and owner_id=:u", u=me) == {
        "transcript": None
    }
    assert fetch("select email_opt_in from users where id=:u or :o is null", u=me) == {
        "email_opt_in": False
    }
    assert ledger(me)[-1] == ("email_updates", False, "en", "web", None)

    # A browser that still holds the removed draft is refused cleanly, whatever version it sends.
    c = master()
    for version in (left["version"], left["version"] + 1):
        held = dict(left, version=version)
        assert confirm(c, held).status_code == 404
        again = c.post(
            "/api/v1/drafts",
            json={
                "report": {"text": "Street light near the temple is broken"},
                "category": "C004",
                "taluka": "Nanded",
                "draft_id": left["id"],
                "version": version,
            },
        )
        assert again.status_code == 409
    # The registered grievance is an official record and stays.
    after = c.get(P).json()["held"]
    assert after["grievances"] == 1 and after["drafts"] == 0
    out = c.get(P + "/export").json()
    assert len(out["grievances"]) == 1 and out["drafts"] == []
    assert "temple" not in str(out) and "spoken words" not in str(out)
    audit = fetch("select details from audit_logs where org=:o and event='privacy.decision'")
    assert audit["details"]["drafts"] == 1 and audit["details"]["decision"] == "done"


def test_erasure_leaves_other_people_alone(master):  # noqa: F811
    theirs = draft(master("other"), text="Garbage is not collected in our lane")
    c = master()
    asked = c.post(R, json={"kind": "erasure"})
    done = master("admin").post(
        f"{Q}/{asked.json()['id']}", json={"decision": "done", "reply": "Nothing to remove"}
    )
    assert done.json()["removed"] == {"drafts": 0, "transcripts": 0, "email": False}
    assert confirm(master("other"), theirs).status_code == 201


def test_upload_and_assistant_consent_are_recorded(master):  # noqa: F811
    c, me = master(), demo_id("citizen")
    voice = {"mime": "audio/ogg", "size": 12, "consent": True, "language": "hi"}
    aid = c.post(SIGN, json=voice).json()["id"]
    assert [(p, g, lang, src, str(ref)) for p, g, lang, src, ref in ledger(me)] == [
        ("voice_transcription", True, "hi", "web", aid)
    ]
    # A photo, or a voice note sent without agreeing, is not a consent.
    assert c.post(SIGN, json={"mime": "image/png", "size": 12, "consent": True}).status_code == 200
    assert c.post(SIGN, json={"mime": "audio/ogg", "size": 12}).status_code == 200
    assert c.post(SIGN, json=dict(voice, language="xx")).status_code == 422
    assert len(ledger(me)) == 1

    assert draft(c)["id"]
    assert len(ledger(me)) == 1
    helped = c.post(
        "/api/v1/drafts",
        json={
            "report": {"text": "Please help with my issue", "language_hint": "mr"},
            "allow_ai": True,
        },
    )
    assert helped.status_code == 200, helped.text
    last = ledger(me)[-1]
    assert last[:4] == ("ai_processing", True, "mr", "web") and str(last[4]) == helped.json()["id"]
    assert len(ledger(me)) == 2

    # Turning the assistant off for the same draft is a new decision.
    d = helped.json()
    off = c.post(
        "/api/v1/drafts",
        json={
            "report": {"text": "Please help with my issue"},
            "draft_id": d["id"],
            "version": d["version"],
        },
    )
    assert off.status_code == 200, off.text
    assert ledger(me)[-1][:2] == ("ai_processing", False) and len(ledger(me)) == 3
    assert {h["purpose"] for h in c.get(P).json()["history"]} == {
        "voice_transcription",
        "ai_processing",
    }


def test_ledger_fault_does_not_stop_the_work(master, monkeypatch):  # noqa: F811
    def broken(*a, **kw):
        raise RuntimeError("ledger down")

    monkeypatch.setattr(privacy, "record", broken)
    c = master()
    made = c.post(SIGN, json={"mime": "audio/ogg", "size": 12, "consent": True})
    assert made.status_code == 200
    assert fetch("select consent from attachments where org=:o and id=:i", i=made.json()["id"])
    assert ledger(demo_id("citizen")) == []


def test_whatsapp_consent(chat):  # noqa: F811
    _, sent, _ = chat
    say(sent, "hi")
    uid = session()["uid"]
    # Writing in is not a recorded consent; only an explicit choice is.
    assert ledger(uid) == []
    say(sent, "stop")
    say(sent, "stop")
    assert [r[:2] + r[3:4] for r in ledger(uid)] == [("whatsapp_updates", False, "whatsapp")]
    say(sent, "start")
    assert [r[:2] for r in ledger(uid)] == [
        ("whatsapp_updates", False),
        ("whatsapp_updates", True),
    ]

    sql("update whatsapp_sessions set voice_consent_at=now() where org=:o and wa_id=:w", w=WA)
    say(sent, "delete my data")
    assert session() is None
    assert [r[:2] for r in ledger(uid)][2:] == [
        ("whatsapp_updates", False),
        ("voice_transcription", False),
    ]


def test_erasure_clears_photo_details_of_unused_uploads(master):  # noqa: F811
    c, me = master(), demo_id("citizen")
    place = '{"lat": 19.15, "lon": 77.31}'
    with db.begin() as s:
        s.run(
            """insert into attachments(org,id,owner_id,mime,size,consent,photo)
            values(:o,:i,:u,'image/jpeg',10,true,cast(:p as jsonb))""",
            o=settings.org_id,
            i=uuid4(),
            u=me,
            p=place,
        )
    held = c.get(P + "/export").json()["attachments"]
    assert [a["photo"] for a in held] == [{"lat": 19.15, "lon": 77.31}]
    asked = c.post(R, json={"kind": "erasure", "note": "Please remove my unused photo"}).json()
    url = f"{Q}/{asked['id']}"
    assert master("admin").post(url, json={"decision": "done", "reply": "Removed"}).is_success
    assert fetch("select photo from attachments where org=:o and owner_id=:u", u=me) == {
        "photo": None
    }
