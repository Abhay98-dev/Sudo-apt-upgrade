"""Exercise the HTTP boundary with local synthetic camera files and a fake private bucket."""

import json
from datetime import UTC, datetime, timedelta, timezone
from io import BytesIO
from types import SimpleNamespace

from PIL import Image
from test_cases import act, base, route, send
from test_person_c import _jpeg_bytes, _textured_image

from app.core.database import db, settings
from app.modules import media
from app.seed import demo_id

UPLOAD = "/api/v1/uploads/"
PENDING = "/api/v1/evidence-reviews"
HOT = "/api/v1/analytics/hotspots"


def upload(c, content):
    aid = c.post(UPLOAD + "sign", json={"mime": "image/jpeg", "size": len(content)}).json()["id"]
    r = c.put(UPLOAD + aid, content=content, headers={"Content-Type": "application/octet-stream"})
    assert r.is_success, r.text
    return aid


def test_photo_review_flow(portal, monkeypatch):
    def bucket(method, path, **kw):
        if "content" in kw:
            with Image.open(BytesIO(kw["content"])) as img:
                assert not img.getexif()
        return SimpleNamespace(json=lambda: {"signedURL": "/fake"})

    monkeypatch.setattr(media, "storage", bucket)
    yesterday = datetime.now(timezone(timedelta(hours=5, minutes=30))) - timedelta(days=1)
    old = _jpeg_bytes(
        _textured_image(1), exif_time=yesterday.strftime("%Y:%m:%d %H:%M:%S"), gps=(18.52, 73.85)
    )
    before = upload(portal(), old)
    g = send(portal(), attachment_ids=[before]).json()
    path = base + "/" + g["id"]
    assigned = act(portal("reviewer"), g, "assign", route=route).json()
    active = act(portal("ROADS"), assigned, "start").json()

    def resolve(aid):
        return act(portal("ROADS"), active, "resolve", note="Surface repaired", evidence=aid)

    bad = upload(portal("ROADS"), old)
    assert resolve(bad).json()["status"] == "IN_PROGRESS"
    assert resolve(bad).status_code == 409
    assert resolve(None).status_code == 409
    assert portal().get(PENDING).status_code == 403
    citizen = portal().get(path).json()
    assert "evidence_checks" not in citizen and bad not in str(citizen)
    assert portal().get(UPLOAD + bad).status_code == 404
    assert portal("WATER").get(path).status_code == 404
    assert portal("reviewer").get(PENDING).json()[0]["id"] == g["id"]
    review = portal("reviewer").get(path).json()["evidence_checks"][0]
    assert review["before_id"] == before and review["attachment"] == bad
    assert any("identical" in item for item in review["report"]["suspicious"])
    assert "sha256" not in str(review) and "exif_lat" not in str(review)
    url = path + "/evidence/"
    body = {"approve": False, "reason": "Please retake the picture", "version": active["version"]}
    for role in ("citizen", "admin", "ROADS"):
        assert portal(role).post(url + bad, json=body).status_code == 403
    assert portal("reviewer").post(url + bad, json=dict(body, version=0)).status_code == 409
    assert portal("reviewer").post(url + bad, json=body).is_success
    assert resolve(None).status_code == 422
    assert resolve(bad).status_code == 422
    now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    good = upload(
        portal("ROADS"),
        _jpeg_bytes(
            _textured_image(9), exif_time=now.strftime("%Y:%m:%d %H:%M:%S"), gps=(18.52, 73.85)
        ),
    )
    assert resolve(good).json()["status"] == "IN_PROGRESS"
    current = portal("reviewer").get(path).json()["evidence_checks"][0]
    assert not current["report"]["suspicious"] and not current["report"]["uncertain"]
    assert not current["report"]["ai_confirms_repair"]
    approved = dict(body, approve=True, reason="Site independently checked")
    assert portal("reviewer").post(url + good, json=approved).is_success
    assert portal("reviewer").post(url + good, json=approved).status_code == 409
    assert not portal("reviewer").get(PENDING).json()
    assert resolve(bad).status_code == 409
    assert resolve(good).json()["status"] == "RESOLVED"
    seen = portal().get(path).json()
    assert good in str(seen) and bad not in str(seen)
    assert "exif" not in str(seen) and "evidence_checks" not in seen
    assert act(portal(), seen, "close").is_success
    with db() as s:
        assert s.one("select count(*) n from evidence_checks")["n"] == 2
        assert s.one("select count(*) n from audit_logs where event='evidence.approved'")["n"] == 1
    # A repair photo from before photo checks has no check row. The citizen keeps seeing it.
    assert portal().get(UPLOAD + bad).status_code == 404
    with db.begin() as s:
        s.run("delete from evidence_checks where attachment=:a", a=good)
    seen = portal().get(path).json()
    assert good in str(seen) and bad not in str(seen)
    assert portal().get(UPLOAD + good).is_success


def seed_hotspot_examples():
    now = datetime.now(UTC)
    with db.begin() as s:
        o = settings.org_id
        incident = s.one(
            """insert into incidents(org,category,point) values(:o,'ROADS',
            ST_SetSRID(ST_MakePoint(73.85673,18.52648),4326)) returning id""",
            o=o,
        )["id"]
        for i, (days, done, owner) in enumerate(
            [
                (180, 170, "ROADS"),
                (179, 170, "ROADS"),
                (40, None, "ROADS"),
                (12, None, "WATER"),
                (21, None, "ROADS"),
                (32, None, "ROADS"),
            ]
        ):
            gid = s.one(
                """insert into grievances(org,citizen,tracking_id,category,status,processing_status,
                original_text,created,resolved,restricted,identity_hidden,incident,officer,intake)
                values(:o,:u,:t,'ROADS',:status,'SUCCEEDED','synthetic report',:created,:resolved,
                :private,:hidden,:incident,:officer,cast(:intake as jsonb)) returning id""",
                o=o,
                u=demo_id("citizen"),
                t=f"GRV-SAMPLE-{i}",
                status="CLOSED" if done else "ASSIGNED",
                created=now - timedelta(days=days),
                resolved=now - timedelta(days=done) if done else None,
                private=i == 4,
                hidden=i == 5,
                incident=incident if i < 2 else None,
                officer=demo_id(owner),
                intake=json.dumps({"taluka": "Nanded"}),
            )["id"]
            s.run(
                """insert into grievance_locations(org,gid,point)
                values(:o,:g,ST_SetSRID(ST_MakePoint(73.85673,18.52648),4326))""",
                o=o,
                g=gid,
            )


def test_hotspot_review_visibility_and_timing(portal):
    seed_hotspot_examples()
    assert portal().get(HOT).status_code == 403
    data = portal("ROADS").get(HOT).json()
    assert len(data["duplicate_groups"]) == 1
    group = data["recurring_hotspots"][0]
    assert group["distinct_incidents"] == 2 and group["total_reports"] == 3
    assert "18.52648" not in str(data)
    assert group["cited_cases"][0]["reports"][0]["taluka"] == "Nanded"
    assert all(f"GRV-SAMPLE-{i}" not in str(data) for i in (3, 4, 5))
    assert portal("WATER").get(HOT).json()["recurring_hotspots"] == []
    assert "GRV-SAMPLE-3" in str(portal("admin").get(HOT).json())
    key = group["inspection_proposal"]["id"]
    url = f"{HOT}/{key}/review"
    vote = {"decision": "recommended", "reason": "Inspect the underlying asset"}
    assert portal("admin").post(url, json=vote).status_code == 403
    assert portal("WATER").post(url, json=vote).status_code == 409
    assert portal("ROADS").post(url, json=vote).is_success
    assert portal("ROADS").post(url, json=vote).status_code == 409
    assert (
        portal("ROADS").get(HOT).json()["recurring_hotspots"][0]["inspection_proposal"]["status"]
        == "recommended"
    )
    with db.begin() as s:
        assert s.one("select count(*) n from inspection_reviews")["n"] == 1
        s.run("update grievances set resolved=now()-interval '41 days' where status='CLOSED'")
    assert not portal("ROADS").get(HOT).json()["recurring_hotspots"]
    with db.begin() as s:
        s.run("update grievances set resolved=null where status='CLOSED'")
    assert not portal("ROADS").get(HOT).json()["recurring_hotspots"]
