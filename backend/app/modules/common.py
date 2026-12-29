import json
import re

from fastapi import HTTPException

# Any use of "minor" protects the case, unless it is followed by a canal, road or bridge and
# then by known defect wording: "minor canal near Loha needs inspection", "minor road damage".
# Everything else stays protected, so unfamiliar wording about a young person is never missed.
WORKS = (
    r"(?:(?:irrigation|distribution)\s+)?(?:canals?|distributar(?:y|ies)|roads?|bridge|channel"
    r"|(?:bridges|channels)(?=\s+(?:are|were|have|need)\b))"
)
PLACE = r"(?:\s+(?:near|at|in|on|along|behind|beside|outside)(?:\s+[^\s.,;:!?]+){1,4}?)?"
DEFECT = (
    r"(?:block(?:ed|age)|leak(?:s|ing|age)?|damaged?|crack(?:s|ed)?|dry|broken|chok(?:ed|ing)"
    r"|clogged|silted|overflow(?:s|ing)?|collapsed?|eroded|erosion|breach(?:ed)?|flooded"
    r"|waterlogged|potholes?)"
)
STATE = (
    r"(?:is|are|was|were|has|have|needs?)\s+"
    r"(?:(?:been|being|a|an|many|not|badly|completely|partly|fully|urgent)\s+){0,2}"
    rf"(?:{DEFECT}|inspection|repairs?|cleaning|desilting|maintenance)\b"
)
# Without a verb, the defect must end the phrase: "minor road damage inspector" is a person.
NOTED = rf"{DEFECT}(?=\s*(?:[.,;:!?।]|$)|\s+(?:near|at|in|on|along|behind|beside|outside|since)\b)"
PAIR = rf"{WORKS}(?:\s+and\s+(?:minor\s+)?{WORKS})?"
MINOR = rf"minor\b(?!\s+{PAIR}{PLACE}\s+(?:{STATE}|{NOTED}))"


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
