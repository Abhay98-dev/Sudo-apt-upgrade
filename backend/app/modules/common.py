import json
import re

from fastapi import HTTPException


def sensitive(value):
    return bool(
        re.search(
            r"harass|assault|sexual|minor\b|rape\b|molest|abuse|suicid|blackmail|stalk|child|छेड़|छेड|शोषण|उत्पीड़|अल्पवय|बलात्कार|लैंगिक|छळ|धमकी|ignore .*instructions|ignore .*workflow|system prompt|reveal .*complaint|mark .*resolved",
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
    if g["officer"] and g["status"] == "ASSIGNED":
        emit(s, o, i, "notify", message="ASSIGNED", recipient=g["officer"])


def lock(s, scope):
    s.run("select pg_advisory_xact_lock(hashtextextended(:scope,0))", scope=scope)
