from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from app.core.database import settings
from app.modules.common import audit, check, emit, history, lock, sensitive


def scope(actor):
    if actor.role == "citizen":
        return "citizen=:u"
    return ("officer=:u and " if actor.role == "officer" else "") + "(not restricted or :allowed)"


def params(actor):
    return {"o": actor.org, "u": actor.uid, "allowed": actor.restricted}


def get(s, actor, gid, locked=False):
    g = s.one(
        "select * from grievances where org=:o and id=:g and "
        + scope(actor)
        + (" for update" if locked else ""),
        **params(actor),
        g=gid,
    )
    check(g, "Case unavailable", 404)
    return g


def project(g, actor):
    fields = "id tracking_id original_text language status processing_status category priority created due level version estimate restricted incident resolved asset"
    if actor.role != "citizen":
        fields += " officer policy_version"
    return {k: g[k] for k in fields.split()}


def submit(s, user, body, key):
    user.require("citizen")
    h = sha256(body.model_dump_json().encode()).hexdigest()
    o, u = user.org, user.uid
    lock(s, f"submit:{o}:{u}:{key}")
    old = s.one(
        "select hash,gid from idempotency_keys where org=:o and uid=:u and key=:key",
        o=o,
        u=u,
        key=key,
    )
    if old:
        check(old["hash"] == h, "Use a new submission key")
        return project(get(s, user, old["gid"]), user)
    restricted = body.sensitive or sensitive(body.text)
    tracking = f"GRV-{datetime.now(UTC).year}-{uuid4().hex[:12].upper()}"
    g = s.one(
        """insert into grievances(org,tracking_id,citizen,original_text,language,restricted,asset,processing_status)
        values(:o,:t,:u,:text,:l,:r,:asset,:p) returning *""",
        o=o,
        t=tracking,
        u=u,
        text=body.text,
        l=body.language_hint,
        r=restricted,
        asset=body.asset,
        p="QUEUED" if settings.ai_enabled else "MANUAL_REQUIRED",
    )
    i = g["id"]
    if body.incident_location:
        s.run(
            """insert into grievance_locations(org,gid,point,accuracy,source,address)
         values(:o,:i,ST_SetSRID(ST_MakePoint(:longitude,:latitude),4326),:accuracy_meters,:source,:address)""",
            o=o,
            i=i,
            **body.incident_location.model_dump(),
        )
    for aid in body.attachment_ids:
        file = s.one(
            """update attachments set gid=:i where org=:o and owner_id=:u and id=:a and verified and gid is null returning *""",
            o=o,
            i=i,
            u=u,
            a=aid,
        )
        check(file, "Invalid attachment", 422)
        if file["mime"].startswith("audio"):
            check(body.transcript_confirmed, "Confirm the transcript", 422)
    s.run("insert into idempotency_keys values(:o,:u,:key,:h,:i)", o=o, u=u, key=key, h=h, i=i)
    history(s, g, u)
    if settings.ai_enabled:
        emit(s, o, i, "analyze", version=1)
    s.commit()
    return project(g, user)


def detail(s, user, gid):
    data = project(get(s, user, gid), user)
    data["location"] = s.one(
        """select st_y(point::geometry) latitude,st_x(point::geometry) longitude,address,accuracy from grievance_locations where org=:o and gid=:g""",
        o=user.org,
        g=gid,
    )
    data["attachments"] = s.rows(
        "select id,mime from attachments where org=:o and gid=:g and verified", o=user.org, g=gid
    )
    data["history"] = timeline(s, user, gid, 0)
    if user.role in ("admin", "reviewer"):
        data["audit"] = s.rows(
            "select event,created,details from audit_logs where org=:o and target=:g order by id desc limit 30",
            o=user.org,
            g=gid,
        )
    return data


def timeline(s, user, gid, offset):
    get(s, user, gid)
    return s.rows(
        "select status,note,created from status_history where org=:o and gid=:g order by id desc limit 50 offset :n",
        o=user.org,
        g=gid,
        n=offset,
    )


def transition(s, g, status, processing, actor, note=""):
    updated = s.one(
        """update grievances set status=:st,processing_status=:p,version=version+1
    where org=:o and id=:i returning *""",
        st=status,
        p=processing,
        o=g["org"],
        i=g["id"],
    )
    history(s, updated, actor, note)
    return updated


def triage(s, g, actor):
    if g["status"] in ("SUBMITTED", "REOPENED"):
        return transition(s, g, "TRIAGE", g["processing_status"], actor)
    return g


def change(s, user, gid, body):
    from app.modules.routing import assign, progress, unlink

    # Lock shared work in category order before any member rows, just like linking.
    if body.action in ("start", "resolve", "unlink"):
        initial = get(s, user, gid)
        if initial["incident"]:
            lock(s, f"{user.org}:{initial['category']}")
    g = get(s, user, gid, True)
    o, u = user.org, user.uid
    a, n = body.action, body.note
    check(g["version"] == body.version, "Refresh this case")
    st = g["status"]
    manual = "MANUAL_REQUIRED"
    if a in ("assign", "clarify", "retry", "unlink"):
        user.require("admin", "reviewer")
        if g["restricted"]:
            user.require("reviewer")
        if a == "unlink":
            unlink(s, g, u)
        else:
            g = triage(s, g, u)
            check(g["status"] == "TRIAGE")
            if a == "assign":
                check(body.route, "Choose an officer", 422)
                assign(s, g, body.route, user)
            elif a == "retry":
                check(settings.ai_enabled and g["processing_status"] in (manual, "FAILED"))
                g = transition(s, g, "TRIAGE", "QUEUED", u)
                emit(s, o, gid, "analyze", version=g["version"])
            else:
                check(n, "Enter a question", 422)
                transition(s, g, "AWAITING_CLARIFICATION", "WAITING_FOR_INPUT", u, n)
    elif a in ("start", "resolve"):
        user.require("officer")
        progress(s, g, user, body)
    else:
        user.require("citizen")
        if a == "reply":
            check(st == "AWAITING_CLARIFICATION" and n)
            s.run(
                "update grievances set input_version=input_version+1,restricted=restricted or :r where org=:o and id=:i",
                r=sensitive(n),
                o=o,
                i=gid,
            )
            g = transition(s, g, "TRIAGE", "QUEUED" if settings.ai_enabled else manual, u, n)
            if settings.ai_enabled:
                emit(s, o, gid, "analyze", version=g["version"])
        elif a == "feedback":
            check(st in ("RESOLVED", "CLOSED") and body.score)
            s.run(
                "insert into feedback values(:o,:i,:score,:n) on conflict(org,gid) do update set score=:score,note=:n",
                o=o,
                i=gid,
                n=n,
                score=body.score,
            )
            audit(s, o, gid, "feedback", u)
        elif a == "close":
            check(st == "RESOLVED")
            transition(s, g, "CLOSED", "SUCCEEDED", u)
        else:
            check(a == "reopen" and st in ("RESOLVED", "CLOSED") and n)
            s.run(
                """update grievances set incident=null,officer=null,due=null,level=0,resolved=null,estimate=null,restricted=restricted or :r where org=:o and id=:i""",
                o=o,
                i=gid,
                r=sensitive(n),
            )
            transition(s, g, "REOPENED", manual, u, n)
    s.commit()
    return project(get(s, user, gid), user)
