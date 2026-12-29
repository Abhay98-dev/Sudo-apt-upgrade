import json
import re

from fastapi import HTTPException

# "Minor" is only ignored when it describes a canal or road. If the wording could mean a
# young person ("minor repairing", "minor road worker"), the case stays protected.
MINOR = (
    r"minor\b(?!\s+(?:canals?|irrigation|distributar(?:y|ies)|channels?|roads?|bridges?)\b"
    r"(?!(?:[\s-]+(?!(?:near|at|by|for|of|to|behind|beside|outside)\b)\w+){0,2}?[\s-]+(?:workers?|labou?rers?|cleaners?|helpers?|drivers?|operators?"
    r"|boys?|girls?|students?|victims?)\b))"
)


def sensitive(value):
    return bool(
        re.search(
            MINOR
            + r"|protected review|medical[- ]service access|electrical cable|hanging wire|live wire|loose wire|threat|exposed wire|electrical hazard|confidential|bribery|corruption|domestic violence|medical record|खुली तार|उघडी तार|गोपनीय|भ्रष्टाचार|harass|assault|sexual|rape\b|molest|abuse|suicid|blackmail|stalk|child|छेड़|छेड|शोषण|उत्पीड़|अल्पवय|बलात्कार|लैंगिक|छळ|धमकी|ignore .*instructions|ignore .*workflow|system prompt|reveal .*complaint|mark .*resolved",
            value,
            re.IGNORECASE,
        )
    )


def mask(value):
    return re.sub(
        r"\S+@\S+|(?:\+?\d[\s-]?){8,}|\b[A-Z]{5}\d{4}[A-Z]\b|(?:my name is|मेरा नाम|माझे नाव) [^,.\n]+",
        "[private]",
        value,
        flags=re.IGNORECASE,
    )


def check(ok, message="Action conflicts with current state", status=409):
    if not ok:
        raise HTTPException(status, message)


def audit(s, org, gid, event, actor=None, **details):
    if actor is None:
        details = {
            "agent": "action",
            "model": "civic-rules-v2",
            "confidence": None,
            "reason": "Validated domain transition or scheduled action",
            "outcome": "committed",
            **details,
        }
    s.run(
        "insert into audit_logs(org,target,event,actor,details) values(:o,:g,:e,:a,cast(:d as jsonb))",
        o=org,
        g=gid,
        e=event,
        a=actor,
        d=json.dumps(details, default=str),
    )


def emit(s, org, gid, kind, **payload):
    return s.one(
        "insert into outbox_events(org,gid,kind,payload) values(:o,:g,:k,cast(:p as jsonb)) returning id",
        o=org,
        g=gid,
        k=kind,
        p=json.dumps(payload, default=str),
    )["id"]


def history(s, g, actor, note="", event=None):
    o, i = g["org"], g["id"]
    s.run(
        "insert into status_history(org,gid,status,actor,note) values(:o,:i,:st,:a,:n)",
        o=o,
        i=i,
        st=g["status"],
        a=actor,
        n=note,
    )
    audit(s, o, i, event or g["status"], actor, version=g["version"])
    emit(s, o, i, "notify", message=event or g["status"], recipient=g["citizen"])
    from app.modules.dispatch import schedule

    if g["status"] == "REOPENED":
        schedule(s, g, "GRIEVANCE_REOPENED")
    if g["status"] == "RESOLVED":
        schedule(s, g, "GRIEVANCE_RESOLVED")
    if g["officer"] and g["status"] == "ASSIGNED":
        emit(s, o, i, "notify", message="ASSIGNED", recipient=g["officer"])


def read_master(s, org):
    s.run("select pg_advisory_xact_lock_shared(hashtextextended(:scope,0))", scope=f"master:{org}")


def lock(s, scope):
    s.run("select pg_advisory_xact_lock(hashtextextended(:scope,0))", scope=scope)


def check_member(s, actor):
    """Serialize mutations with role changes by the operator CLI."""
    s.run("select pg_advisory_xact_lock_shared(hashtextextended(:key,0))", key=f"roles:{actor.org}")
    check(
        s.one(
            """select 1 from organization_memberships where org=:o and uid=:u and active and role=:role and restricted=:r""",
            o=actor.org,
            u=actor.uid,
            role=actor.role,
            r=actor.restricted,
        ),
        "Refresh membership",
        403,
    )
