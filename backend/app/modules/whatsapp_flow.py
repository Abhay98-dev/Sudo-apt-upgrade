"""WhatsApp conversation: report, track and act on grievances from one chat.

Transport (signature checks, sending, media download) lives in whatsapp_twilio. Every reply
is plain text in the citizen's language; nothing here trusts message content.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import httpx
import structlog
from celery.exceptions import SoftTimeLimitExceeded
from fastapi import HTTPException
from pydantic import ValidationError

from app.ai import guard, providers
from app.ai.intake import Turn, intake, language
from app.ai.telemetry import span
from app.catalog import rules
from app.core.auth import Actor
from app.core.config import settings
from app.core.database import db
from app.modules import cases, live_policy, policy, privacy, whatsapp_ui
from app.modules import whatsapp_twilio as wa
from app.modules.common import read_master, sensitive
from app.modules.media import describe, sanitize, storage
from app.modules.schemas import Action, Submit
from app.modules.templates import TEXT as TEMPLATES
from app.modules.templates import simulate
from app.modules.whatsapp_text import LANGS, TAPS, status_label, t

log = structlog.get_logger()

IST = timezone(timedelta(hours=5, minutes=30))
TRACK = re.compile(r"\bGRV-[A-Z0-9-]{3,24}\b", re.IGNORECASE)
JOIN = re.compile(r"join [a-z0-9-]{3,40}")
YES = {"yes", "y", "confirm", "ok", "okay", "haan", "ha", "ho", "हां", "हाँ", "हा", "होय", "हो"}
NO = {"no", "n", "nahi", "nahin", "नहीं", "नही", "नाही", "नको"}
EDIT = {"edit", "change", "बदलें", "बदला"}
MENU = {
    "help",
    "menu",
    "hi",
    "hello",
    "hey",
    "namaste",
    "thanks",
    "thank you",
    "नमस्ते",
    "नमस्कार",
    "मदद",
    "मदत",
    "धन्यवाद",
}
GREETING = {"नमस्ते": "hi", "मदद": "hi", "नमस्कार": "mr", "मदत": "mr"}
CANCEL = {"cancel", "reset", "रद्द", "रद्द करें", "रद्द करा"}
STOP = {"stop", "unsubscribe", "stop all"}
LIST = {
    "status",
    "my reports",
    "my cases",
    "list",
    "reports",
    "मेरी शिकायतें",
    "माझ्या तक्रारी",
    "स्थिति",
    "स्थिती",
}
LANG = {
    "english": "en",
    "hindi": "hi",
    "marathi": "mr",
    "हिंदी": "hi",
    "हिन्दी": "hi",
    "मराठी": "mr",
    "अंग्रेजी": "en",
    "इंग्रजी": "en",
}
PRIVACY = {"privacy", "गोपनीयता"}
CATS = {"categories", "category", "श्रेणी", "श्रेणियां", "प्रकार"}
FORGET = {"delete my data", "forget me"}
TRACK_WORDS = {"", "status", "track", "स्थिति", "स्थिती"}
ACTIONS = ("reply", "reopen", "close", "rate")
# A tap on "More…" in a long list asks for the rows from this offset on.
MORE = re.compile(r"more:(\d{1,3})")
PAGE = 9  # rows shown before "More…"; WhatsApp allows ten rows in one list
GAP = 0.6  # seconds between a text and the buttons that must appear below it
ELIGIBLE = {
    "reply": ("AWAITING_CLARIFICATION",),
    "close": ("RESOLVED",),
    "feedback": ("RESOLVED", "CLOSED"),
    "reopen": ("RESOLVED", "CLOSED"),
}
DONE = {"reply": "reply_sent", "feedback": "rate_thanks", "close": "closed", "reopen": "reopened"}
JSONB = {"pending_location", "pending_attachments", "pending_action"}
COLUMNS = {
    "state",
    "language",
    "language_fixed",
    "active_draft_id",
    "active_draft_version",
    "picked_category",
    "picked_taluka",
    "pending_location",
    "pending_attachments",
    "pending_transcript",
    "pending_action",
    "focus_gid",
    "voice_consent_at",
    "opted_out",
}
CASE = "id,tracking_id,version,status"

CLAIM = """insert into whatsapp_processed_messages(message_sid) values(:sid)
on conflict(message_sid) do update set claimed=now(), attempts=whatsapp_processed_messages.attempts+1
where not whatsapp_processed_messages.done
  and whatsapp_processed_messages.claimed < now() - interval '150 seconds'
returning attempts"""
LOAD = """select w.*, d.body draft_body, d.analysis draft_analysis from whatsapp_sessions w
left join drafts d on d.org=w.org and d.id=w.active_draft_id and d.version=w.active_draft_version
  and d.owner_id=w.uid and d.gid is null
where w.org=:o and w.wa_id=:w"""
DRAFT_UPDATE = """update drafts set embedding=cast(:vec as vector),embedding_model=:model,
body=cast(:b as jsonb),analysis=cast(:d as jsonb),version=version+1
where org=:o and id=:i and owner_id=:u and version=:v and gid is null returning version"""
DRAFT_INSERT = """insert into drafts(org,id,owner_id,embedding,embedding_model,body,analysis)
values(:o,:i,:u,cast(:vec as vector),:model,cast(:b as jsonb),cast(:d as jsonb)) returning version"""
DRAFT_ANSWER = """update drafts set body=jsonb_set(body,'{policy_answers}',cast(:a as jsonb)),
version=version+1
where org=:o and id=:i and owner_id=:u and version=:v and gid is null returning version"""
MOVE = """update whatsapp_sessions set state=:st, active_draft_id=:i, active_draft_version=:nv,
pending_action=cast(:pa as jsonb), updated=now()
where org=:o and wa_id=:w and active_draft_id is not distinct from cast(:pi as uuid)
  and active_draft_version=:pv returning 1 ok"""
FORGET_SESSION = """update whatsapp_sessions set wa_id=:n, opted_out=true, state='IDLE',
active_draft_id=null, active_draft_version=0, picked_category=null, picked_taluka=null,
pending_location=null, pending_attachments='[]', pending_transcript=false, pending_action=null,
focus_gid=null, voice_consent_at=null, updated=now()
where org=:o and wa_id=:w"""


def _blank() -> dict:
    """A fresh copy each time, so one chat can never share a list with another."""
    return {
        "state": "IDLE",
        "active_draft_id": None,
        "active_draft_version": 0,
        "picked_category": None,
        "picked_taluka": None,
        "pending_location": None,
        "pending_attachments": [],
        "pending_transcript": False,
        "pending_action": None,
    }


def _key(text: str) -> str:
    return " ".join(text.casefold().split()).strip(" .!?।")


def _mime(value) -> str:
    return str(value or "").split(";")[0].strip().lower()


def _in(action: str) -> str:
    """Status list for SQL. Built from the constants above only, never from a message."""
    return ", ".join(f"'{x}'" for x in ELIGIBLE[action])


def _when(value) -> str:
    if isinstance(value, datetime):
        return value.astimezone(IST).strftime("%d %b %Y, %H:%M IST")
    return str(value)


def _areas(master: dict) -> set:
    return {a for m in master.values() for a in m.get("talukas", [])}


def _save(s, org, wa_id, **fields) -> None:
    if not fields:
        return
    if unknown := set(fields) - COLUMNS:
        raise ValueError(f"Unknown session columns: {sorted(unknown)}")
    sets = ", ".join(f"{k}=cast(:{k} as jsonb)" if k in JSONB else f"{k}=:{k}" for k in fields)
    values = {k: json.dumps(v) if k in JSONB and v is not None else v for k, v in fields.items()}
    s.run(
        f"update whatsapp_sessions set updated=now(), {sets} where org=:o and wa_id=:w",
        o=org,
        w=wa_id,
        **values,
    )


class Chat:
    """One inbound message: the sender's session and the replies collected for it."""

    def __init__(self, org, wa_id: str, ses: dict):
        self.org = org
        self.wa_id = wa_id
        self.ses = ses
        self.out: list[str] = []
        # Tap buttons or a list for one of the replies, and the list page that was asked for.
        self.ui: dict | None = None
        self.page = 0
        # The voice note this message put in the media basket, and the flag it replaced.
        self.voice: tuple[str, bool] | None = None

    @property
    def lang(self) -> str:
        return self.ses.get("language") or "en"

    @property
    def uid(self):
        return self.ses["uid"]

    @property
    def actor(self) -> Actor:
        return Actor(org=self.org, uid=self.uid, role="citizen", restricted=False)

    def say(self, key: str, **kw) -> None:
        self.out.append(t(self.lang, key, **kw))

    def add(self, text: str) -> None:
        self.out.append(text)

    def ask(self, text: str, ui: dict | None = None) -> None:
        """A reply that may be shown with tap buttons or a list; the text is its fallback."""
        self.out.append(text)
        self.ui = {**ui, "at": len(self.out) - 1} if ui else None

    def save(self, **fields) -> None:
        with db.begin() as s:
            _save(s, self.org, self.wa_id, **fields)
        self.ses.update(fields)


def _session(org, wa_id: str) -> dict:
    """Finds the sender's session. A first message creates an anonymous citizen account."""
    with db.begin() as s:
        row = s.one(
            "update whatsapp_sessions set last_inbound_at=now() where org=:o and wa_id=:w returning *",
            o=org,
            w=wa_id,
        )
        if not row:
            uid = uuid4()
            s.run("insert into users(id) values(:u) on conflict do nothing", u=uid)
            s.run(
                "insert into organization_memberships(org,uid) values(:o,:u) on conflict do nothing",
                o=org,
                u=uid,
            )
            row = s.one(
                """insert into whatsapp_sessions(org,wa_id,uid) values(:o,:w,:u)
                on conflict(org,wa_id) do update set last_inbound_at=now() returning *""",
                o=org,
                w=wa_id,
                u=uid,
            )
        return dict(row)


def _expire(c: Chat) -> None:
    """Drops a report the citizen left unfinished for too long."""
    ses = c.ses
    busy = (
        ses.get("state") != "IDLE"
        or ses.get("pending_action")
        or ses.get("pending_attachments")
        or ses.get("pending_location")
    )
    updated = ses.get("updated")
    age = timedelta(hours=settings.whatsapp_draft_hours)
    if busy and updated and datetime.now(UTC) - updated > age:
        c.save(**_blank())


def _lang_of(wa_id: str) -> str:
    try:
        with db.begin() as s:
            row = s.one(
                "select language from whatsapp_sessions where org=:o and wa_id=:w",
                o=settings.org_id,
                w=wa_id,
            )
        return row["language"] if row else "en"
    except Exception:  # noqa: BLE001 - the apology must still go out when the database is down
        return "en"


def handle_inbound_message(payload: dict) -> str:
    """Handles one message once. Returns done, duplicate, or busy (another worker has it)."""
    sid = str(payload.get("message_sid") or "")
    wa_id = str(payload.get("wa_id") or "")
    if not 1 <= len(sid) <= 64 or not wa_id.startswith("whatsapp:") or len(wa_id) > 120:
        log.warning("whatsapp_inbound_invalid")
        return "done"
    with db.begin() as s:
        row = s.one(CLAIM, sid=sid)
        if not row:
            seen = s.one(
                "select done from whatsapp_processed_messages where message_sid=:sid", sid=sid
            )
            return "duplicate" if not seen or seen["done"] else "busy"
        attempts = row["attempts"]
    who = wa.wa_hash(wa_id)
    log.info("whatsapp_inbound_claimed", wa=who, attempt=attempts)
    ui, lang = None, "en"
    if attempts > 3:
        replies = [t(_lang_of(wa_id), "error")]
    else:
        try:
            c = converse(payload)
            replies, ui, lang = c.out, c.ui, c.lang
        except Exception as exc:  # noqa: BLE001 - the citizen always gets an answer
            log.warning("whatsapp_inbound_failed", wa=who, error=type(exc).__name__)
            replies = [t(_lang_of(wa_id), "error")]
    # Marked before sending: a crash here costs one reply, never a second registered case.
    with db.begin() as s:
        s.run("update whatsapp_processed_messages set done=true where message_sid=:sid", sid=sid)
    try:
        _deliver(wa_id, lang, replies, ui, str(payload.get("hook") or ""))
    except Exception as exc:  # noqa: BLE001 - buttons are an extra; the text must still go out
        log.warning("whatsapp_deliver_failed", wa=who, error=type(exc).__name__)
        wa.safe_reply(wa_id, "\n\n".join(x for x in replies if x))
    log.info("whatsapp_inbound_done", wa=who, blocks=len(replies), ui=(ui or {}).get("kind"))
    return "done"


def _deliver(wa_id: str, lang: str, replies: list[str], ui: dict | None, hook: str) -> None:
    """Sends the replies; one of them goes out with tap buttons or a list when that is possible."""
    ready = whatsapp_ui.prepare(wa_id, lang, ui, hook) if ui else None
    if not ready:
        whatsapp_ui.clear(wa_id)
        body = "\n\n".join(x for x in replies if x)
        if body:
            wa.safe_reply(wa_id, body)
        return
    at = ui.get("at", len(replies) - 1)
    before = [x for n, x in enumerate(replies) if n != at and x]
    if ui.get("lead"):
        before.append(ui["lead"])
    # The same question in words, sent instead when the buttons cannot be delivered.
    fallback = (ui.get("short") if ui.get("lead") else None) or replies[at]
    head = "\n\n".join(before)
    if head and wa.safe_reply(wa_id, head):
        time.sleep(GAP)  # keeps the text above the buttons that follow it
    if not whatsapp_ui.send(wa_id, ready, fallback):
        wa.safe_reply(wa_id, fallback)


def _pin(payload: dict) -> dict | None:
    try:
        lat, lon = float(payload["latitude"]), float(payload["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):  # also false for NaN
        return None
    pin = {"latitude": lat, "longitude": lon, "confirmed_by_user": True, "source": "GPS_CONFIRMED"}
    if address := str(payload.get("address") or "").strip()[:240]:
        pin["address"] = address
    return pin


def converse(payload: dict) -> Chat:
    """Runs one inbound message through the conversation; the replies are on the returned chat."""
    wa_id = str(payload["wa_id"])
    c = Chat(settings.org_id, wa_id, _session(settings.org_id, wa_id))
    _expire(c)
    text = str(payload.get("text") or "").strip()[:5000]
    # A tapped button or list row is read as if its id had been typed.
    tap = str(payload.get("tap") or "").strip()[:200]
    tapped = tap or whatsapp_ui.resolve(wa_id, text) or TAPS.get(_key(text), "")
    if tapped:
        text = tapped
    media = [m for m in (payload.get("media") or []) if isinstance(m, dict)]
    media = media[: wa.MAX_MEDIA_ITEMS]
    pin = _pin(payload)
    if more := MORE.fullmatch(text):
        _page(c, int(more.group(1)))
        return c
    if text and _command(c, text):
        return c
    if text and not tapped:
        _auto_language(c, text)
    if pin:
        c.save(pending_location=pin)
    photos = [m for m in media if _mime(m.get("type")) in wa.SUPPORTED_IMAGE_MIMES]
    voices = [m for m in media if _mime(m.get("type")) in wa.SUPPORTED_AUDIO_MIMES]
    for key in dict.fromkeys([_photo(c, m) for m in photos]):
        c.say(key)
    heard = ""
    if voices and not text:
        heard = _voice(c, voices[0])
        if heard:
            _auto_language(c, heard)
    if media and not photos and not voices and not text and not pin:
        c.say("media_unsupported")
    words = text or heard
    if words:
        _text(c, words)
    elif pin:
        if c.ses.get("active_draft_id") and not c.ses.get("pending_action"):
            _turn(c)
        else:
            c.say("location_saved")
    elif photos and c.ses.get("state") == "AWAITING_CONFIRM":
        c.say("confirm_prompt")
    return c


def _auto_language(c: Chat, words: str) -> None:
    if c.ses.get("language_fixed") or len(words) < 8:
        return
    found = language(words)
    if found in LANGS and found != c.ses.get("language"):
        c.save(language=found)


def _command(c: Chat, text: str) -> bool:
    """Whole-message commands. They win over anything the chat is waiting for."""
    key = _key(text)
    if key in MENU or JOIN.fullmatch(key):
        if key in GREETING and not c.ses.get("language_fixed"):
            c.save(language=GREETING[key])
        c.say("menu")
        if c.ses.get("active_draft_id"):
            c.say("draft_hint")
        return True
    if key in CANCEL:
        c.save(**_blank())
        c.say("cancelled")
        return True
    if key in STOP:
        c.save(opted_out=True, **_blank())
        _consent(c, "whatsapp_updates", False, was=True)
        c.say("stopped")
        return True
    if key == "start":
        c.save(opted_out=False)
        _consent(c, "whatsapp_updates", True)
        c.say("started")
        c.say("menu")
        return True
    word = key.removeprefix("language").removeprefix("भाषा").strip(" :")
    if key in {"language", "भाषा"}:
        c.ask(t(c.lang, "lang_ask"), {"kind": "lang"})
        return True
    if word in LANG:
        c.save(language=LANG[word], language_fixed=True)
        c.say("lang_set")
        return True
    if key in PRIVACY:
        c.say("privacy")
        return True
    if key in CATS:
        _categories(c)
        return True
    if key in FORGET:
        _forget(c)
        return True
    if key in LIST:
        _list(c)
        return True
    found = TRACK.search(text)
    tid = found.group(0).upper() if found else None
    if tid and _key(TRACK.sub(" ", text, count=1)) in TRACK_WORDS:
        _status(c, tid)
        return True
    return _action(c, text, tid)


def _action(c: Chat, text: str, tid: str | None) -> bool:
    """REPLY, REOPEN, CLOSE and RATE. Ordinary sentences that start alike are left alone."""
    parts = text.split(None, 1)
    word = parts[0].casefold().strip(" .!?:")
    if word not in ACTIONS:
        return False
    rest = parts[1] if len(parts) > 1 else ""
    if tid:
        rest = TRACK.sub(" ", rest, count=1)
    rest = re.sub(r"[ \t]{2,}", " ", rest).strip(" \t\r\n:")
    if word == "close":
        if rest:
            return False
        if g := _pick(c, "close", tid):
            _act(c, g, "close")
        return True
    if word == "rate":
        if not rest:
            c.say("ask_rate")
            return True
        m = re.fullmatch(r"([1-5])(?:\s+(.*))?", rest, re.DOTALL)
        if not m:
            if rest[0].isdigit():
                c.say("ask_rate")
                return True
            return False
        if g := _pick(c, "feedback", tid):
            _act(c, g, "feedback", note=m.group(2) or "", score=int(m.group(1)))
        return True
    if rest and not tid and not _eligible(c, word):
        return False
    g = _pick(c, word, tid)
    if not g:
        return True
    if rest:
        _act(c, g, word, note=rest)
    else:
        c.save(pending_action={"kind": word, "gid": str(g["id"])}, focus_gid=g["id"])
        c.say("ask_reply" if word == "reply" else "ask_reopen", id=g["tracking_id"])
    return True


def _eligible(c: Chat, action: str) -> bool:
    with db.begin() as s:
        return bool(
            s.one(
                f"select 1 ok from grievances where org=:o and citizen=:u and status in ({_in(action)}) limit 1",
                o=c.org,
                u=c.uid,
            )
        )


def _pick(c: Chat, action: str, tid: str | None) -> dict | None:
    """The case an action is about: the one named, the one last discussed, or the only one."""
    with db.begin() as s:
        if tid:
            g = s.one(
                f"select {CASE} from grievances where org=:o and citizen=:u and upper(tracking_id)=:t",
                o=c.org,
                u=c.uid,
                t=tid,
            )
            if not g:
                c.say("unknown_case", id=tid)
                return None
            return dict(g)
        if c.ses.get("focus_gid"):
            g = s.one(
                f"select {CASE} from grievances where org=:o and citizen=:u and id=:g and status in ({_in(action)})",
                o=c.org,
                u=c.uid,
                g=c.ses["focus_gid"],
            )
            if g:
                return dict(g)
        found = s.rows(
            f"select {CASE} from grievances where org=:o and citizen=:u and status in ({_in(action)}) order by created desc limit 2",
            o=c.org,
            u=c.uid,
        )
    if len(found) == 1:
        return dict(found[0])
    c.say("which_case" if found else "none_eligible")
    return None


def _case(c: Chat, gid) -> dict | None:
    if not gid:
        return None
    with db.begin() as s:
        row = s.one(
            "select * from grievances where org=:o and citizen=:u and id=cast(:g as uuid)",
            o=c.org,
            u=c.uid,
            g=str(gid),
        )
    return dict(row) if row else None


def _act(c: Chat, g: dict, action: str, note: str = "", score: int | None = None) -> bool:
    fields = {"version": g["version"], "action": action, "note": (note or "").strip()[:1000]}
    if score is not None:
        fields["score"] = score
    with db() as s:
        try:
            cases.change(s, c.actor, g["id"], Action(**fields))
        except ValidationError:
            s.rollback()
            c.say("check_input")
            return False
        except HTTPException as exc:
            s.rollback()
            _refused(c, g, exc)
            return False
    pending = c.ses.get("pending_action") or {}
    changes = {"focus_gid": g["id"]}
    if pending.get("kind") in ("reply", "reopen") and pending.get("gid") == str(g["id"]):
        changes["pending_action"] = None
    c.save(**changes)
    c.say(DONE[action], id=g["tracking_id"])
    return True


def _refused(c: Chat, g: dict, exc: HTTPException) -> None:
    if exc.status_code == 404:
        c.say("unknown_case", id=g["tracking_id"])
    elif exc.status_code == 422:
        c.say("check_input")
    else:
        now = _case(c, g["id"]) or g
        c.say("not_now", id=g["tracking_id"], status=status_label(c.lang, now["status"]))


def _question(s, org, g) -> str:
    """The officer's open question, if the case is waiting for the citizen."""
    if g["status"] != "AWAITING_CLARIFICATION":
        return ""
    row = s.one(
        """select note from status_history where org=:o and gid=:g
        and status='AWAITING_CLARIFICATION' order by created desc limit 1""",
        o=org,
        g=g["id"],
    )
    return str(row["note"] or "").strip() if row else ""


def _status(c: Chat, track: str) -> None:
    with db.begin() as s:
        g = s.one(
            "select * from grievances where org=:o and citizen=:u and upper(tracking_id)=:t",
            o=c.org,
            u=c.uid,
            t=track,
        )
        if not g:
            c.say("unknown_case", id=track)
            return
        g = dict(g)
        master = rules(s, c.org) or {}
        question = _question(s, c.org, g)
    lang = c.lang
    status = g["status"]
    lines = [t(lang, "status_head", id=g["tracking_id"], status=status_label(lang, status))]
    private = bool(g.get("restricted") or g.get("identity_hidden"))
    entry = master.get(g.get("category") or "", {})
    if entry and not private and status not in ("SUBMITTED", "TRIAGE", "UNDER_REVIEW"):
        lines.append(t(lang, "status_issue", issue=entry.get("subcategory") or g["category"]))
    if g.get("due") and status not in ("RESOLVED", "CLOSED"):
        lines.append(t(lang, "status_due", due=_when(g["due"])))
    idle = c.ses.get("state") == "IDLE" and not c.ses.get("pending_action")
    changes: dict = {"focus_gid": g["id"]}
    if question:
        lines.append(t(lang, "status_question", question=question[:700]))
        if idle:
            changes["pending_action"] = {"kind": "reply", "gid": str(g["id"])}
            lines.append(t(lang, "push_reply_here"))
        else:
            lines.append(t(lang, "push_reply_cmd"))
    elif status == "RESOLVED":
        lines.append(t(lang, "status_resolved"))
    elif status == "CLOSED":
        lines.append(t(lang, "status_closed"))
    c.save(**changes)
    c.add("\n".join(lines))
    if g.get("policy_pending") and idle and not question:
        _ask_case_policy(c, g, master)


def _list(c: Chat) -> None:
    with db.begin() as s:
        found = s.rows(
            """select tracking_id,status from grievances where org=:o and citizen=:u
            order by created desc limit 5""",
            o=c.org,
            u=c.uid,
        )
    if not found:
        c.say("no_cases")
        return
    if len(found) == 1:
        _status(c, found[0]["tracking_id"].upper())
        return
    lang = c.lang
    lines = [t(lang, "list_head")]
    lines += [f"{r['tracking_id']} – {status_label(lang, r['status'])}" for r in found]
    lines.append(t(lang, "list_hint"))
    c.add("\n".join(lines))


def _categories(c: Chat) -> None:
    with db.begin() as s:
        master = rules(s, c.org) or {}
    if not master:
        c.say("error")
        return
    lines = [t(c.lang, "cat_head")]
    lines += [f"{code} {m.get('subcategory') or ''}".strip() for code, m in sorted(master.items())]
    lines.append(t(c.lang, "cat_tail"))
    c.add("\n".join(lines))


def _consent(c: Chat, purpose: str, granted: bool, was: bool = False) -> None:
    """Writes the consent ledger. A ledger fault must never stop the chat."""
    try:
        with db.begin() as s:
            privacy.record(s, c.org, c.uid, purpose, granted, c.lang, "whatsapp", was=was)
    except SoftTimeLimitExceeded:
        raise
    except Exception as error:  # noqa: BLE001
        log.warning("consent_ledger_failed", purpose=purpose, error=type(error).__name__)


def _forget(c: Chat) -> None:
    """Cuts the phone number from the account. Registered cases stay, with no number on them."""
    voiced = bool(c.ses.get("voice_consent_at"))
    gone = "deleted:" + hashlib.sha256(f"{c.wa_id}:{uuid4()}".encode()).hexdigest()
    with db.begin() as s:
        s.run(
            """update drafts set body=jsonb_build_object('text','[deleted by citizen]'),
            analysis=cast('{}' as jsonb), embedding=null
            where org=:o and owner_id=:u and gid is null""",
            o=c.org,
            u=c.uid,
        )
        s.run(
            """update attachments set transcript=null
            where org=:o and owner_id=:u and gid is null and transcript is not null""",
            o=c.org,
            u=c.uid,
        )
        s.run(FORGET_SESSION, n=gone, o=c.org, w=c.wa_id)
    # Forgetting the number also ends every consent that was given through it.
    _consent(c, "whatsapp_updates", False, was=True)
    if voiced:
        _consent(c, "voice_transcription", False, was=True)
    c.say("deleted")


def _text(c: Chat, text: str) -> None:
    """Free text: an answer the chat is waiting for, a confirmation, or part of a report."""
    key = _key(text)
    pending = c.ses.get("pending_action") or {}
    kind = pending.get("kind")
    if kind == "voice":
        # Agreeing to voice notes must not lose the question the voice note was answering.
        then = pending.get("then")
        c.save(pending_action=then)
        if key in YES:
            c.save(voice_consent_at=datetime.now(UTC))
            _consent(c, "voice_transcription", True)
            if heard := _transcribe(c, pending):
                _auto_language(c, heard)
                _text(c, heard)
            return
        if key in NO:
            c.say("voice_discarded")
            return
        pending = then or {}
        kind = pending.get("kind")
    if kind == "policy" and _draft_answer(c, pending, text):
        return
    if kind == "policy_case" and _case_answer(c, pending, text):
        _drop_voice(c)
        return
    if kind in ("reply", "reopen"):
        g = _case(c, pending.get("gid"))
        if g and g["status"] in ELIGIBLE[kind]:
            _act(c, g, kind, note=text)
            _drop_voice(c)
            return
        c.save(pending_action=None)
    state = c.ses.get("state")
    if state == "AWAITING_CONFIRM":
        if key in YES or key == "1":
            _confirm(c)
            return
        if key in NO or key in EDIT:
            c.say("edit_hint")
            return
    elif key in YES or key in NO:
        if state == "IDLE" or not c.ses.get("active_draft_id"):
            c.say("nothing_to_confirm")
        else:
            _turn(c)
        return
    if c.ses.get("active_draft_id") and _choice(c, key):
        return
    _turn(c, text)


def _choice(c: Chat, key: str) -> bool:
    """A category or taluka named exactly, in answer to a question from the chat."""
    if not key:
        return False
    with db.begin() as s:
        master = rules(s, c.org) or {}
    for code, m in master.items():
        if key in (_key(str(code)), _key(str(m.get("subcategory") or code))):
            c.save(picked_category=code)
            _turn(c)
            return True
    for area in _areas(master):
        if key == _key(str(area)):
            c.save(picked_taluka=area)
            _turn(c)
            return True
    return False


def _load(c: Chat) -> tuple[dict, dict | None, dict | None]:
    """Session, its live draft and the catalog, read together so they agree."""
    with db.begin() as s:
        row = s.one(LOAD, o=c.org, w=c.wa_id)
        master = rules(s, c.org) or {}
    if not row:
        raise RuntimeError("WhatsApp session is gone")
    row = dict(row)
    body, analysis = row.pop("draft_body"), row.pop("draft_analysis")
    c.ses = row
    return master, body, analysis


def _move(s, c: Chat, before: dict, state: str, draft, version: int, pending) -> bool:
    """Points the session at the new draft version, unless another message got there first."""
    return bool(
        s.one(
            MOVE,
            o=c.org,
            w=c.wa_id,
            st=state,
            i=draft,
            nv=version,
            pa=json.dumps(pending) if pending else None,
            pi=before["active_draft_id"],
            pv=before["active_draft_version"],
        )
    )


def _turn(c: Chat, new: str = "") -> None:
    """Adds text to the report, analyses it again and asks for what is still missing.

    No database transaction is held while the analysis runs; the draft version guards
    against two messages from the same number being handled at once.
    """
    told = False
    for _ in range(3):
        master, body, analysis = _load(c)
        if not master:
            c.say("error")
            return
        ses = c.ses
        has = bool(ses["active_draft_id"] and body)
        prior = str(body.get("text") or "") if has else ""
        extra = new
        if has and extra and len(prior) + 1 + len(extra) > 5000:
            if not told:
                c.say("too_long")
                told = True
            extra = ""
        combined = (f"{prior}\n{extra}" if prior and extra else prior or extra).strip()[:5000]
        if len(combined) < 5:
            c.say("too_short")
            return
        protected = has and bool(analysis.get("identity_hidden") or analysis.get("sensitive"))
        hide = bool(protected or sensitive(combined))
        try:
            report = Submit(
                text=combined,
                language_hint=ses["language"] if ses["language_fixed"] else "auto",
                incident_location=ses["pending_location"]
                or (body.get("incident_location") if has else None),
                sensitive=hide,
                attachment_ids=ses["pending_attachments"] or [],
                transcript_confirmed=False,
                policy_answers=(body.get("policy_answers") or {}) if has else {},
            )
            turn = Turn(
                allow_ai=settings.ai_enabled and settings.whatsapp_allow_ai and not hide,
                report=report,
                category=ses["picked_category"] if ses["picked_category"] in master else None,
                taluka=ses["picked_taluka"] if ses["picked_taluka"] in _areas(master) else None,
                draft_id=ses["active_draft_id"] if has else None,
                version=ses["active_draft_version"] if has else 0,
            )
        except ValidationError:
            c.say("check_input")
            return
        i = ses["active_draft_id"] if has else uuid4()
        try:
            with span(i, "intake") as trace:
                cache: dict = {}
                result = intake(turn, master, i, c.org, cache)
                if result.sensitive or result.identity_hidden or not result.category:
                    cache.clear()
                trace.update(missing=len(result.missing), language=result.language)
        except HTTPException as exc:
            if exc.status_code == 422:
                c.say("check_input")
                return
            raise
        entry = master.get(result.category or "", {})
        asked = {q["field_id"] for q in entry.get("questions", [])}
        fresh = json.loads(report.model_dump_json())
        fresh["policy_answers"] = {k: v for k, v in fresh["policy_answers"].items() if k in asked}
        found = json.loads(result.model_dump_json())
        state, pending, message, ui = _plan(c, master, found, fresh)
        with db() as s:
            row = s.one(
                DRAFT_UPDATE if has else DRAFT_INSERT,
                o=c.org,
                u=c.uid,
                i=i,
                b=json.dumps(fresh),
                d=json.dumps(found),
                v=ses["active_draft_version"],
                vec=str(cache["vector"]) if cache else None,
                model=providers.space() if cache else None,
            )
            if row and _move(s, c, ses, state, i, row["version"], pending):
                s.commit()
                c.ses.update(
                    state=state,
                    active_draft_id=i,
                    active_draft_version=row["version"],
                    pending_action=pending,
                )
                c.ask(message, ui)
                return
            s.rollback()
    raise RuntimeError("WhatsApp draft kept changing")


def _page(c: Chat, offset: int) -> None:
    """Shows the next rows of a long list; nothing is saved and no AI call is made."""
    master, body, analysis = _load(c)
    if not c.ses.get("active_draft_id") or not body or not analysis:
        c.say("menu")
        return
    c.page = offset
    _state, _pending, message, ui = _plan(c, master, analysis, body)
    c.ask(message, ui)


def _listing(c: Chat, body: str, button: str, items) -> dict | None:
    """A tap list for the rows; a long one is cut into pages with a "More…" row.

    A row is (id, title) or (id, title, note). The note is shown in full under the title.
    """
    rows = [tuple(str(x).strip() for x in row) for row in items]
    rows = [row for row in rows if len(row) > 1 and row[0] and row[1]]
    total = len(rows)
    if total < 2:
        return None
    start = c.page if 0 < c.page <= total - 2 else 0
    rows = rows[start:]
    if len(rows) > PAGE + 1:
        then = start + PAGE
        span = f"{then + 1}–{min(total, then + PAGE)} / {total}"
        rows = [*rows[:PAGE], (f"more:{then}", t(c.lang, "list_more"), span)]
    return {"kind": "list", "body": body, "button": button, "items": rows}


def _plan(c: Chat, master: dict, analysis: dict, body: dict) -> tuple:
    """What to ask next: the service, the taluka, a policy question, or the confirmation.

    Returns the session state, the pending action, the text, and its tap buttons or list.
    """
    lang = c.lang
    entry = master.get(analysis.get("category") or "", {})
    missing = analysis.get("missing") or []
    if missing:
        if missing[0] == "category":
            # The row title is short on a phone, so the full name and its group go underneath.
            names = (
                (
                    code,
                    str(m.get("subcategory") or code),
                    " · ".join(x for x in (m.get("subcategory"), m.get("category")) if x),
                )
                for code, m in master.items()
            )
            rows = sorted(names, key=lambda row: row[1].casefold())
            ui = _listing(c, t(lang, "list_service"), t(lang, "list_service_btn"), rows)
            return "COLLECTING", None, t(lang, "ask_category"), ui
        areas = sorted(entry.get("talukas") or _areas(master))
        ui = _listing(c, t(lang, "list_area"), t(lang, "list_area_btn"), [(a, a) for a in areas])
        return "COLLECTING", None, t(lang, "ask_taluka", areas=", ".join(areas)), ui
    if entry.get("questions"):
        answers = body.get("policy_answers") or {}
        need = policy.resolve(entry, analysis.get("taluka"), datetime.now(UTC), answers)["missing"]
        for item in need:
            q = _full(entry, item)
            if q and q.get("prompt"):
                pending = {"kind": "policy", "field": q["field_id"]}
                return "COLLECTING", pending, _prompt(c, q), _prompt_ui(c, q)
    return "AWAITING_CONFIRM", None, *_summary(c, master, analysis, body)


def _target(entry: dict, analysis: dict, body: dict) -> tuple[str, str]:
    """The department that will get the case and the date it is expected by, for the review."""
    try:
        answers = body.get("policy_answers") or {}
        found = policy.resolve(entry, analysis.get("taluka"), datetime.now(UTC), answers)
        due = found["due"].astimezone(IST).strftime("%d %b %Y")
        return str(found.get("department") or ""), due
    except (KeyError, ValueError, TypeError, AttributeError):
        return str(entry.get("responsible_department") or ""), ""


def _summary(c: Chat, master: dict, analysis: dict, body: dict) -> tuple[str, dict]:
    """The review before registering: as text, and as a card with Confirm, Edit and Cancel."""
    lang = c.lang
    lines = [t(lang, "sum_head")]
    hidden = analysis.get("sensitive") or analysis.get("identity_hidden") or body.get("sensitive")
    extras = [t(lang, "sum_loc_yes" if body.get("incident_location") else "sum_loc_no")]
    if count := len(body.get("attachment_ids") or []):
        extras.append(t(lang, "sum_photos", count=count))
    values: list[str] = []
    if hidden:
        lines.append(t(lang, "sum_protected"))
    else:
        entry = master.get(analysis.get("category") or "", {})
        issue = entry.get("subcategory") or analysis.get("category") or ""
        words = " ".join(str(body.get("text") or "").split())
        area = analysis.get("taluka") or ""
        dept, due = _target(entry, analysis, body)
        lines.append(t(lang, "status_issue", issue=issue))
        if dept:
            lines.append(t(lang, "sum_dept", dept=dept))
        lines.append(t(lang, "sum_area", area=area))
        if due:
            lines.append(t(lang, "status_due", due=due))
        lines.append(t(lang, "sum_text", text=words[:300] + ("…" if len(words) > 300 else "")))
        values = [issue, dept, area, due, words, " · ".join(extras)]
    lines += extras
    if hidden:
        # A protected report is never copied into a template; only the buttons are.
        ui = {
            "kind": "confirm",
            "body": t(lang, "card_ask"),
            "lead": "\n".join(lines),
            "short": t(lang, "confirm_prompt"),
        }
    else:
        ui = {"kind": "card", "vars": values}
    lines += ["", t(lang, "confirm_prompt")]
    return "\n".join(lines), ui


def _prompt_ui(c: Chat, q: dict, head: str = "") -> dict | None:
    """Tap buttons for a yes/no question and a list for a choice; other answers are typed."""
    body = " ".join((head + str(q.get("prompt") or "")).split())
    kind = q.get("type")
    if kind == "boolean":
        return {"kind": "yesno", "body": body}
    if kind == "enum":
        options = [o.strip() for o in str(q.get("constraint") or "").split("|")]
        return _listing(c, body, t(c.lang, "list_pick_btn"), [(o, o) for o in options])
    return None


def _full(entry: dict, item) -> dict | None:
    """The whole policy question for a field id, or for a question that names one."""
    fid = item.get("field_id") if isinstance(item, dict) else item
    return {q["field_id"]: q for q in entry.get("questions", [])}.get(fid)


def _prompt(c: Chat, q: dict) -> str:
    lang = c.lang
    kind, rule = q.get("type"), str(q.get("constraint") or "")
    lines = [str(q["prompt"])]
    if kind == "integer":
        lo, _, hi = rule.partition("..")
        lines.append(t(lang, "pol_int", lo=lo, hi=hi) if lo and hi else t(lang, "pol_number"))
    elif kind == "boolean":
        lines.append(t(lang, "pol_bool"))
    elif kind == "enum":
        lines.append(t(lang, "pol_enum"))
        lines += [f"{n}. {option}" for n, option in enumerate(rule.split("|"), 1)]
    else:
        lines.append(t(lang, "pol_text"))
    return "\n".join(lines)


def _answer(q: dict, text: str):
    """Turns a chat reply into the typed value the policy check expects, or None."""
    raw = text.strip()
    kind = q.get("type")
    value = None
    if kind == "integer":
        if re.fullmatch(r"-?\d{1,9}", raw):
            value = int(raw)
    elif kind == "boolean":
        key = _key(raw)
        value = True if key in YES else False if key in NO else None
    elif kind == "enum":
        options = str(q.get("constraint") or "").split("|")
        if raw.isdecimal() and len(raw) <= 3:
            n = int(raw)
            value = options[n - 1] if 1 <= n <= len(options) else None
        else:
            value = next((o for o in options if o.casefold() == raw.casefold()), None)
    else:
        value = raw[:500] or None
    try:
        return value if value is not None and policy.valid(q, value) else None
    except (KeyError, ValueError):
        return None


def _draft_answer(c: Chat, pending: dict, text: str) -> bool:
    """Stores the answer to a policy question asked before registration."""
    master, body, analysis = _load(c)
    ses = c.ses
    entry = master.get((analysis or {}).get("category") or "", {})
    q = _full(entry, pending.get("field")) if body else None
    if not q:
        c.save(pending_action=None)
        return False
    value = _answer(q, text)
    if value is None:
        c.say("pol_invalid")
        c.ask(_prompt(c, q), _prompt_ui(c, q))
        return True
    answers = dict(body.get("policy_answers") or {})
    answers[q["field_id"]] = value
    body = dict(body, policy_answers=answers)
    state, upcoming, message, ui = _plan(c, master, analysis, body)
    with db() as s:
        row = s.one(
            DRAFT_ANSWER,
            a=json.dumps(answers),
            o=c.org,
            u=c.uid,
            i=ses["active_draft_id"],
            v=ses["active_draft_version"],
        )
        if not row or not _move(s, c, ses, state, ses["active_draft_id"], row["version"], upcoming):
            s.rollback()
            raise RuntimeError("WhatsApp draft changed while answering")
        s.commit()
    c.ses.update(state=state, active_draft_version=row["version"], pending_action=upcoming)
    c.ask(message, ui)
    return True


def _outstanding(master: dict, g: dict) -> list[dict]:
    """Policy questions a registered case still waits on."""
    entry = master.get(g.get("category") or "", {})
    if not g.get("policy_pending") or not entry.get("questions"):
        return []
    found = [_full(entry, item) for item in policy.for_case(entry, g)["missing"]]
    return [q for q in found if q and q.get("prompt")]


def _ask_case_policy(c: Chat, g: dict, master: dict) -> bool:
    need = _outstanding(master, g)
    if not need:
        return False
    q = need[0]
    c.save(
        pending_action={"kind": "policy_case", "gid": str(g["id"]), "field": q["field_id"]},
        focus_gid=g["id"],
    )
    head = t(c.lang, "pol_case", id=g["tracking_id"])
    c.ask(head + "\n" + _prompt(c, q), _prompt_ui(c, q, head + " "))
    return True


def _case_answer(c: Chat, pending: dict, text: str) -> bool:
    """Stores the answer to a policy question on a registered case, one at a time."""
    g = _case(c, pending.get("gid"))
    with db.begin() as s:
        master = rules(s, c.org) or {}
    need = _outstanding(master, g) if g else []
    if not need:
        c.save(pending_action=None)
        return False
    q = next((x for x in need if x["field_id"] == pending.get("field")), need[0])
    value = _answer(q, text)
    if value is None:
        c.say("pol_invalid")
        c.ask(_prompt(c, q), _prompt_ui(c, q))
        return True
    with db() as s:
        try:
            answers = live_policy.Answers(version=g["version"], answers={q["field_id"]: value})
            live_policy.answer(s, c.actor, g["id"], answers)
        except (HTTPException, ValidationError):
            s.rollback()
            c.save(pending_action=None)
            c.say("not_now", id=g["tracking_id"], status=status_label(c.lang, g["status"]))
            return True
    # Saving an answer changes the case version, so read it again before the next question.
    g = _case(c, g["id"])
    if g and _ask_case_policy(c, g, master):
        return True
    c.save(pending_action=None)
    c.say("pol_done", id=(g or {}).get("tracking_id") or "")
    return True


def _confirm(c: Chat) -> None:
    """Registers the confirmed draft through the same checks as the web portal."""
    changed = False
    g = None
    with db() as s:
        ses = s.one(
            "select * from whatsapp_sessions where org=:o and wa_id=:w for update",
            o=c.org,
            w=c.wa_id,
        )
        r = None
        if ses and ses["active_draft_id"]:
            r = s.one(
                "select * from drafts where org=:o and owner_id=:u and id=:i for update",
                o=c.org,
                u=c.uid,
                i=ses["active_draft_id"],
            )
        if not r or (not r["gid"] and r["version"] != ses["active_draft_version"]):
            s.rollback()
            c.save(**_blank())
            c.say("no_draft")
            return
        if r["gid"]:
            done = s.one(
                "select id,tracking_id from grievances where org=:o and id=:g", o=c.org, g=r["gid"]
            )
            s.rollback()
            c.save(**_blank(), focus_gid=r["gid"])
            c.say("already", id=done["tracking_id"] if done else "")
            return
        read_master(s, c.org)
        d = r["analysis"] or {}
        if d.get("category") and rules(s, c.org).get(d["category"], {}).get("revision") != d.get(
            "revision"
        ):
            s.rollback()
            changed = True
        else:
            body = dict(r["body"])
            body["incident_location"] = ses["pending_location"] or body.get("incident_location")
            body["attachment_ids"] = ses["pending_attachments"] or []
            body["transcript_confirmed"] = bool(ses["pending_transcript"])
            try:
                report = Submit.model_validate(body)
                clean = json.loads(report.model_dump_json())
                s.run(
                    "update drafts set body=cast(:b as jsonb) where org=:o and id=:i",
                    b=json.dumps(clean),
                    o=c.org,
                    i=r["id"],
                )
                g = cases.submit(s, c.actor, report, str(r["id"]), draft=dict(r, body=clean))
            except (HTTPException, ValidationError) as exc:
                s.rollback()
                detail = str(getattr(exc, "detail", ""))
                if detail in ("Invalid attachment", "Confirm the transcript"):
                    c.save(pending_attachments=[], pending_transcript=False)
                    c.say("attachment_retry")
                else:
                    log.warning(
                        "whatsapp_submit_refused",
                        wa=wa.wa_hash(c.wa_id),
                        error=type(exc).__name__,
                    )
                    c.say("submit_failed")
                return
            # Same as the portal: an order hidden in the report is logged, never obeyed.
            if kinds := guard.injection(report.text):
                guard.note(s, c.org, g["id"], kinds, "complaint")
                s.commit()
    if changed:
        c.say("changed")
        _turn(c)
        return
    c.save(**_blank(), focus_gid=g["id"])
    now = _case(c, g["id"]) or {}
    lang = c.lang
    lines = [
        t(lang, "registered"),
        t(lang, "track_id", id=now.get("tracking_id") or g.get("tracking_id") or ""),
        t(lang, "reg_status", status=status_label(lang, now.get("status") or "SUBMITTED")),
    ]
    if now.get("due"):
        lines.append(t(lang, "status_due", due=_when(now["due"])))
    lines.append(t(lang, "reg_updates"))
    c.add("\n".join(lines))
    if now.get("policy_pending"):
        with db.begin() as s:
            master = rules(s, c.org) or {}
        _ask_case_policy(c, now, master)


def _photo(c: Chat, item: dict) -> str:
    """Stores one photo for the report. Returns the key of the line to tell the citizen."""
    if len(c.ses.get("pending_attachments") or []) >= 4:
        return "photo_limit"
    try:
        data, got = wa.download_twilio_media(str(item.get("url") or ""))
        mime = _mime(got) if _mime(got) in wa.SUPPORTED_IMAGE_MIMES else _mime(item.get("type"))
        photo = describe(data, mime)
        clean = sanitize(data, mime)
    except SoftTimeLimitExceeded:
        raise
    except Exception as exc:  # noqa: BLE001 - a bad or unreachable photo must not end the chat
        log.warning("whatsapp_photo_failed", wa=wa.wa_hash(c.wa_id), error=type(exc).__name__)
        return "photo_bad"
    aid = _store(c, clean, mime, consent=False, photo=photo)
    if not aid:
        return "storage_off"
    if not _attach(c, aid):
        return "photo_limit"
    return "photo_added" if c.ses.get("active_draft_id") else "photo_idle"


def _store(
    c: Chat,
    data: bytes,
    mime: str,
    *,
    consent: bool,
    transcript: str | None = None,
    photo: str | None = None,
):
    """Puts cleaned media in private storage, already verified. None when storage is off."""
    if not (settings.storage_service_credential and settings.supabase_url.startswith("https://")):
        return None
    aid = uuid4()
    try:
        storage("POST", f"evidence/{c.org}/{aid}", headers={"Content-Type": mime}, content=data)
    except (HTTPException, httpx.HTTPError) as exc:
        log.warning("whatsapp_storage_failed", error=type(exc).__name__)
        return None
    with db.begin() as s:
        s.run(
            """insert into attachments(org,id,owner_id,mime,size,verified,consent,transcript,photo)
            values(:o,:i,:u,:m,:n,true,:c,:t,cast(:photo as jsonb))""",
            o=c.org,
            i=aid,
            u=c.uid,
            m=mime,
            n=len(data),
            c=consent,
            t=transcript,
            photo=photo,
        )
    return aid


def _attach(c: Chat, aid) -> bool:
    with db.begin() as s:
        row = s.one(
            """update whatsapp_sessions
            set pending_attachments = pending_attachments || cast(:a as jsonb), updated=now()
            where org=:o and wa_id=:w and jsonb_array_length(pending_attachments) < 4
            returning pending_attachments""",
            a=json.dumps([str(aid)]),
            o=c.org,
            w=c.wa_id,
        )
    if not row:
        return False
    c.ses["pending_attachments"] = row["pending_attachments"]
    return True


def _voice(c: Chat, item: dict) -> str:
    """A voice note. It is sent to the speech service only after the citizen has agreed once."""
    if not (settings.speech_api_key and settings.whatsapp_allow_ai):
        c.say("voice_unavailable")
        return ""
    ref = {"url": str(item.get("url") or ""), "mime": _mime(item.get("type"))}
    if not c.ses.get("voice_consent_at"):
        then = c.ses.get("pending_action")
        if then and then.get("kind") == "voice":
            then = then.get("then")
        c.save(pending_action={"kind": "voice", "then": then, **ref})
        c.say("voice_ask")
        return ""
    return _transcribe(c, ref)


def _transcribe(c: Chat, ref: dict) -> str:
    mime = _mime(ref.get("mime"))
    try:
        data, got = wa.download_twilio_media(str(ref.get("url") or ""))
        mime = _mime(got) if _mime(got) in wa.SUPPORTED_AUDIO_MIMES else mime
        clean = sanitize(data, mime)
        heard = str(providers.transcribe(clean, mime, []) or "").strip()[:5000]
    except SoftTimeLimitExceeded:
        raise
    except Exception as exc:  # noqa: BLE001 - a failed voice note must not end the chat
        log.warning("whatsapp_voice_failed", wa=wa.wa_hash(c.wa_id), error=type(exc).__name__)
        c.say("voice_failed")
        return ""
    if len(heard) < 5:
        c.say("voice_failed")
        return ""
    c.say("voice_heard", text=heard[:600])
    aid = _store(c, clean, mime, consent=True, transcript=heard)
    had = bool(c.ses.get("pending_transcript"))
    if aid and _attach(c, aid):
        c.voice = (str(aid), had)
        c.save(pending_transcript=True)
    return heard


def _drop_voice(c: Chat) -> None:
    """A voice note that answered a question on a case is not evidence for the next report."""
    if not c.voice:
        return
    aid, had = c.voice
    c.voice = None
    rest = [x for x in c.ses.get("pending_attachments") or [] if x != aid]
    c.save(pending_attachments=rest, pending_transcript=had)


def send_whatsapp_update(event) -> None:
    """Pushes a case update to the citizen's WhatsApp. Private cases reveal nothing."""
    p = event["payload"]
    code = str(p.get("message") or "")
    if code == "SUBMITTED" or not p.get("uid"):
        return  # the chat already answered the registration itself
    org, gid = event["org"], event["gid"]
    with db.begin() as s:
        ses = s.one(
            """select * from whatsapp_sessions where org=:o and uid=:u and not opted_out
            and starts_with(wa_id, 'whatsapp:') order by last_inbound_at desc limit 1""",
            o=org,
            u=p["uid"],
        )
        g = ses and s.one(
            "select * from grievances where org=:o and id=:g and citizen=:u",
            o=org,
            g=gid,
            u=p["uid"],
        )
        if not ses or not g:
            return
        ses, g = dict(ses), dict(g)
        lang = ses["language"]
        # Free-form messages are allowed only within 24 hours of the citizen's last message.
        fresh = datetime.now(UTC) - ses["last_inbound_at"] < timedelta(hours=23, minutes=55)
        private = bool(g.get("restricted") or g.get("identity_hidden"))
        reply_here = False
        if private:
            lines = [t(lang, "private_update"), t(lang, "private_hint")]
        else:
            known = code in TEMPLATES
            head = simulate(code, lang)["whatsapp_body"] if known else t(lang, "push_generic")
            lines = [head, t(lang, "track_id", id=g["tracking_id"])]
            question = _question(s, org, g) if code == "AWAITING_CLARIFICATION" else ""
            if question:
                lines.append(t(lang, "status_question", question=question[:700]))
                waiting = ses.get("pending_action")
                free = waiting in (None, {"kind": "reply", "gid": str(g["id"])})
                reply_here = bool(fresh and ses["state"] == "IDLE" and free)
                lines.append(t(lang, "push_reply_here" if reply_here else "push_reply_cmd"))
            elif code == "RESOLVED" and g["status"] == "RESOLVED":
                lines.append(t(lang, "status_resolved"))
            elif code == "CLOSED":
                lines.append(t(lang, "status_closed"))
        # Not through _save: a push must not restart the clock on an unfinished report.
        s.run(
            """update whatsapp_sessions set focus_gid=:g,
            pending_action=case when :here then cast(:pa as jsonb) else pending_action end
            where org=:o and wa_id=:w""",
            g=g["id"],
            here=reply_here,
            pa=json.dumps({"kind": "reply", "gid": str(g["id"])}),
            o=org,
            w=ses["wa_id"],
        )
    to, body, who = ses["wa_id"], "\n".join(lines), wa.wa_hash(ses["wa_id"])
    sent = False
    try:
        if fresh:
            sent = bool(wa.send_twilio_whatsapp(to, body))
        elif settings.twilio_update_content_sid:
            wa.send_twilio_whatsapp(
                to,
                content_sid=settings.twilio_update_content_sid,
                variables={
                    "1": "—" if private else g["tracking_id"],
                    "2": " ".join(body.split())[:300],
                },
            )
        else:
            log.info("whatsapp_window_closed", wa=who, code=code)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status >= 500 or status == 429:
            raise  # the outbox retries with backoff
        log.warning("whatsapp_push_rejected", wa=who, status=status)
    if sent and not private and code == "RESOLVED" and g["status"] == "RESOLVED":
        # One tap to say whether the work is really done. The text above already says how to
        # answer by typing, so a problem with the buttons must never fail the update itself.
        try:
            ask = {"kind": "fixed", "body": t(lang, "fixed_ask", id=g["tracking_id"])}
            whatsapp_ui.deliver(to, lang, ask)
        except Exception as exc:  # noqa: BLE001
            log.warning("whatsapp_buttons_skipped", wa=who, error=type(exc).__name__)
