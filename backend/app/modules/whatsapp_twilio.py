"""Twilio WhatsApp Sandbox webhook, SSRF-safe media download, and session flow.

Reuses CivicAI's existing intake, privacy screening, media sanitization,
submission, and notification templates without duplicating domain rules.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import math
import re
from typing import Any
from urllib.parse import urljoin, urlsplit
from uuid import UUID, uuid4

import httpx
import structlog
from fastapi import APIRouter, HTTPException, Request, Response

from app.core.config import settings

router = APIRouter()
log = structlog.get_logger()

MAX_WEBHOOK_BYTES = 64_000
MAX_MEDIA_BYTES = 8_000_000
MAX_REDIRECTS = 3
SUPPORTED_IMAGE_MIMES = {"image/jpeg", "image/png"}
SUPPORTED_AUDIO_MIMES = {"audio/ogg", "audio/webm"}
HELP_WORDS = {"help", "hi", "hello", "menu", "start", "मदद", "मदत"}
CANCEL_WORDS = {"cancel", "reset", "stop", "रद्द"}
CONFIRM_WORDS = {"confirm", "yes", "ok", "1", "हां", "हाँ", "होय", "हो"}
STATUS_RE = re.compile(r"^status\s+(GRV-[A-Z0-9-]+)$", re.IGNORECASE)
TWILIO_API_HOST = "api.twilio.com"

WELCOME_TEXT = (
    "Welcome to CivicAI (सहायक)!\n"
    "• Send a description of your issue (English / हिंदी / मराठी), a voice note, "
    "photo (JPEG/PNG), or location pin to file a report.\n"
    "• Send 'status GRV-...' to track an existing report.\n"
    "• Send 'cancel' at any time to start over."
)


def wa_hash(wa_id: str) -> str:
    """Return a short non-reversible digest so phone numbers are never logged."""
    return hashlib.sha256(wa_id.encode("utf-8")).hexdigest()[:12]


def normalize_mime(content_type: str | None) -> str:
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().lower()


def verify_twilio_signature(
    url: str,
    params: dict[str, str],
    signature: str,
    auth_token: str,
) -> bool:
    """Verify Twilio's HMAC-SHA1 X-Twilio-Signature header."""
    if not url or not signature or not auth_token:
        return False
    payload = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    digest = hmac.new(
        auth_token.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha1,
    ).digest()
    expected = base64.b64encode(digest).decode("ascii")
    return hmac.compare_digest(expected, signature.strip())


def reconstruct_public_url(
    scheme: str,
    host: str,
    path: str,
    query: str,
    headers: dict[str, str],
) -> str:
    """Rebuild the external URL signed by Twilio behind ngrok or reverse proxies."""
    lower = {k.lower(): v for k, v in headers.items()}
    fwd_proto = lower.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
    use_scheme = fwd_proto if fwd_proto in {"http", "https"} else scheme
    fwd_host = lower.get("x-forwarded-host", "").split(",", 1)[0].strip()
    use_host = fwd_host or lower.get("host", "").strip() or host
    suffix = f"?{query}" if query else ""
    return f"{use_scheme}://{use_host}{path}{suffix}"


def _is_blocked_ip(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host.lower() in {"localhost", "ip6-localhost"}
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_media_url(url: str, *, require_twilio_host: bool) -> str:
    """Prevent SSRF and credential leaks when downloading WhatsApp media."""
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        raise ValueError("Media URL must be HTTPS without credentials")
    if _is_blocked_ip(host):
        raise ValueError("Media URL points to a blocked address")
    if require_twilio_host and host != TWILIO_API_HOST:
        raise ValueError("Initial media URL must be hosted on api.twilio.com")
    return url


def parse_location(lat_raw: str | None, lon_raw: str | None) -> tuple[float, float] | None:
    if not lat_raw or not lon_raw:
        return None
    try:
        lat, lon = float(lat_raw), float(lon_raw)
    except ValueError:
        return None
    if not (math.isfinite(lat) and math.isfinite(lon)):
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return lat, lon


def extract_tracking_id(text: str) -> str | None:
    match = STATUS_RE.match(text.strip())
    return match.group(1).upper() if match else None


def classify_command(text: str, state: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        return "empty"
    low = cleaned.lower()
    if low in CANCEL_WORDS:
        return "cancel"
    if extract_tracking_id(cleaned):
        return "status"
    if state == "AWAITING_CONFIRM" and low in CONFIRM_WORDS:
        return "confirm"
    if state == "IDLE" and low in HELP_WORDS:
        return "help"
    return "text"


def send_twilio_whatsapp(to: str, body: str) -> None:
    """Send an outbound WhatsApp message via Twilio's REST API."""
    sid = settings.twilio_account_sid
    token = settings.twilio_auth_token
    if not settings.whatsapp_enabled or not sid or not token:
        log.info("whatsapp_send_skipped", recipient=wa_hash(to))
        return
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    with httpx.Client(timeout=15.0, trust_env=False, follow_redirects=False) as client:
        response = client.post(
            url,
            auth=(sid, token),
            data={
                "From": settings.twilio_whatsapp_from,
                "To": to,
                "Body": body[:1600],
            },
        )
        response.raise_for_status()


def download_twilio_media(
    media_url: str,
    *,
    max_bytes: int = MAX_MEDIA_BYTES,
) -> tuple[bytes, str]:
    """Download WhatsApp media safely without leaking Basic Auth across redirects."""
    sid = settings.twilio_account_sid
    token = settings.twilio_auth_token
    current = validate_media_url(media_url, require_twilio_host=True)
    send_auth = True
    with httpx.Client(timeout=20.0, trust_env=False, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            auth = (sid, token) if send_auth and sid and token else None
            with client.stream("GET", current, auth=auth) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    target = response.headers.get("location", "")
                    if not target:
                        raise ValueError("Redirect missing location header")
                    next_url = urljoin(current, target)
                    validate_media_url(next_url, require_twilio_host=False)
                    # Drop Twilio credentials before following cross-origin redirects.
                    next_host = (urlsplit(next_url).hostname or "").lower()
                    send_auth = next_host == TWILIO_API_HOST
                    current = next_url
                    continue
                response.raise_for_status()
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError("Media exceeds maximum allowed size")
                    chunks.append(chunk)
                mime = normalize_mime(response.headers.get("content-type"))
                return b"".join(chunks), mime
    raise ValueError("Too many media redirects")


def _safe_reply(wa_id: str, body: str) -> None:
    try:
        send_twilio_whatsapp(wa_id, body)
    except httpx.HTTPError as exc:
        log.warning("whatsapp_reply_failed", recipient=wa_hash(wa_id), error=type(exc).__name__)


@router.post("/webhooks/whatsapp/twilio")
async def twilio_webhook(request: Request) -> Response:
    """Verify Twilio signature, enqueue inbound processing, and ACK quickly."""
    if not settings.whatsapp_enabled or not settings.twilio_auth_token:
        raise HTTPException(503, "WhatsApp integration is disabled")
    raw_body = await request.body()
    if len(raw_body) > MAX_WEBHOOK_BYTES:
        raise HTTPException(413, "Webhook payload too large")
    form = await request.form()
    params = {str(k): str(v) for k, v in form.multi_items()}
    public_url = reconstruct_public_url(
        request.url.scheme,
        request.url.netloc,
        request.url.path,
        request.url.query,
        dict(request.headers),
    )
    signature = request.headers.get("X-Twilio-Signature", "")
    if not verify_twilio_signature(public_url, params, signature, settings.twilio_auth_token):
        raise HTTPException(403, "Invalid signature")
    message_sid = params.get("MessageSid", "").strip()
    wa_id = params.get("From", "").strip()
    if not message_sid or not wa_id.startswith("whatsapp:"):
        raise HTTPException(422, "Invalid WhatsApp webhook payload")
    coords = parse_location(params.get("Latitude"), params.get("Longitude"))
    normalized: dict[str, Any] = {
        "message_sid": message_sid,
        "wa_id": wa_id,
        "text": params.get("Body", "").strip()[:5000],
        "latitude": coords[0] if coords else None,
        "longitude": coords[1] if coords else None,
        "address": params.get("Address", "").strip()[:240],
        "media_url": params.get("MediaUrl0"),
        "media_type": normalize_mime(params.get("MediaContentType0")),
    }
    from app.workers.jobs import process_whatsapp_message

    process_whatsapp_message.delay(normalized)
    log.info(
        "whatsapp_inbound_queued",
        message_sid=message_sid,
        sender=wa_hash(wa_id),
        has_media=bool(normalized["media_url"]),
        has_location=bool(coords),
    )
    return Response(content="<Response></Response>", media_type="application/xml")


def _reset_session(s: Any, org: UUID, wa_id: str) -> None:
    s.run(
        """update whatsapp_sessions set state='IDLE',active_draft_id=null,active_draft_version=0,
        pending_location=null,pending_attachments='[]'::jsonb,pending_transcript=false,
        updated=now() where org=:o and wa_id=:w""",
        o=org,
        w=wa_id,
    )


def _get_or_create_session(s: Any, org: UUID, wa_id: str) -> dict[str, Any]:
    row = s.one(
        "select * from whatsapp_sessions where org=:o and wa_id=:w for update",
        o=org,
        w=wa_id,
    )
    if row:
        return dict(
            s.one(
                """update whatsapp_sessions set last_inbound_at=now(),updated=now()
                where org=:o and wa_id=:w returning *""",
                o=org,
                w=wa_id,
            )
        )
    uid = uuid4()
    s.run("insert into users(id) values(:u) on conflict do nothing", u=uid)
    s.run(
        "insert into organization_memberships(org,uid) values(:o,:u) on conflict do nothing",
        o=org,
        u=uid,
    )
    return dict(
        s.one(
            """insert into whatsapp_sessions(org,wa_id,uid) values(:o,:w,:u)
            on conflict(org,wa_id) do update set last_inbound_at=now(),updated=now()
            returning *""",
            o=org,
            w=wa_id,
            u=uid,
        )
    )


def _store_media(
    s: Any,
    org: UUID,
    uid: UUID,
    content: bytes,
    mime: str,
) -> UUID | None:
    from app.modules.media import sanitize, storage

    data = sanitize(content, mime)
    if not (settings.storage_service_credential and settings.supabase_url.startswith("https://")):
        return None
    aid = uuid4()
    storage(
        "POST",
        f"evidence/{org}/{aid}",
        headers={"Content-Type": mime},
        content=data,
    )
    s.run(
        """insert into attachments(org,id,owner_id,mime,size,verified,consent)
        values(:o,:i,:u,:m,:sz,true,:c)""",
        o=org,
        i=aid,
        u=uid,
        m=mime,
        sz=len(data),
        c=mime.startswith("audio/"),
    )
    return aid


def handle_inbound_message(payload: dict[str, Any]) -> None:
    """Process one deduplicated inbound WhatsApp message via existing domain logic."""
    from app.ai.intake import Turn, intake
    from app.ai.providers import transcribe as speech_transcribe
    from app.catalog import rules
    from app.core.auth import Actor
    from app.core.database import db
    from app.modules import cases
    from app.modules.common import sensitive
    from app.modules.schemas import Pin, Submit

    org = settings.org_id
    sid = str(payload.get("message_sid", "")).strip()
    wa_id = str(payload.get("wa_id", "")).strip()
    if not sid or not wa_id.startswith("whatsapp:"):
        return

    with db.begin() as s:
        if not s.one(
            """insert into whatsapp_processed_messages(message_sid)
            values(:sid) on conflict do nothing returning message_sid""",
            sid=sid,
        ):
            return
        session = _get_or_create_session(s, org, wa_id)
        uid = session["uid"]
        state = session["state"]
        pending_location = session["pending_location"]
        pending_attachments = list(session["pending_attachments"] or [])
        pending_transcript = bool(session["pending_transcript"])
        draft_id = session["active_draft_id"]
        draft_version = int(session["active_draft_version"] or 0)

    actor = Actor(org=org, uid=uid, role="citizen", restricted=False)
    text = str(payload.get("text") or "").strip()
    lat, lon = payload.get("latitude"), payload.get("longitude")
    media_url = payload.get("media_url")
    media_type = normalize_mime(payload.get("media_type"))

    if lat is not None and lon is not None:
        pending_location = {
            "latitude": float(lat),
            "longitude": float(lon),
            "confirmed_by_user": True,
            "source": "GPS_CONFIRMED",
            "address": str(payload.get("address") or "")[:240],
        }
        with db.begin() as s:
            s.run(
                """update whatsapp_sessions set pending_location=cast(:loc as jsonb),
                state=case when state='IDLE' then 'COLLECTING' else state end,
                updated=now() where org=:o and wa_id=:w""",
                loc=json.dumps(pending_location),
                o=org,
                w=wa_id,
            )
        if not text and not media_url:
            _safe_reply(wa_id, "Location saved. Now describe the issue or send a photo/voice note.")
            return

    if media_url:
        try:
            raw_bytes, detected_mime = download_twilio_media(str(media_url))
            mime = media_type or detected_mime
            if mime in SUPPORTED_IMAGE_MIMES:
                with db.begin() as s:
                    aid = _store_media(s, org, uid, raw_bytes, mime)
                    if aid and len(pending_attachments) < 4:
                        pending_attachments.append(str(aid))
                        s.run(
                            """update whatsapp_sessions
                            set pending_attachments=cast(:att as jsonb),
                            state=case when state='IDLE' then 'COLLECTING' else state end,
                            updated=now() where org=:o and wa_id=:w""",
                            att=json.dumps(pending_attachments),
                            o=org,
                            w=wa_id,
                        )
                if not text:
                    reply = (
                        "Photo received. Now describe the issue or share a location pin."
                        if aid
                        else "Photo validated (storage not configured in local demo)."
                    )
                    _safe_reply(wa_id, reply)
                    return
            elif mime in SUPPORTED_AUDIO_MIMES:
                if not settings.speech_api_key:
                    _safe_reply(
                        wa_id,
                        "Voice transcription is currently disabled. Please type your complaint.",
                    )
                    return
                from app.modules.media import sanitize

                clean_audio = sanitize(raw_bytes, mime)
                usage: list[dict[str, Any]] = []
                transcript = speech_transcribe(clean_audio, mime, usage)
                text = (text + " " + transcript).strip() if text else transcript.strip()
                pending_transcript = True
                with db.begin() as s:
                    aid = _store_media(s, org, uid, clean_audio, mime)
                    if aid and len(pending_attachments) < 4:
                        pending_attachments.append(str(aid))
                    s.run(
                        """update whatsapp_sessions
                        set pending_attachments=cast(:att as jsonb),
                        pending_transcript=true,updated=now() where org=:o and wa_id=:w""",
                        att=json.dumps(pending_attachments),
                        o=org,
                        w=wa_id,
                    )
            else:
                _safe_reply(wa_id, "Please send a JPEG/PNG photo or an OGG/WebM voice note.")
                return
        except (httpx.HTTPError, HTTPException, ValueError) as exc:
            log.warning("whatsapp_media_failed", message_sid=sid, error=type(exc).__name__)
            _safe_reply(wa_id, "Could not process that attachment. Please retry or send text.")
            return

    command = classify_command(text, state)
    if command == "empty":
        _safe_reply(wa_id, WELCOME_TEXT)
        return
    if command == "help":
        _safe_reply(wa_id, WELCOME_TEXT)
        return
    if command == "cancel":
        with db.begin() as s:
            _reset_session(s, org, wa_id)
        _safe_reply(wa_id, "Draft cleared. Send a new message to start a report.")
        return
    if command == "status":
        tracking = extract_tracking_id(text)
        with db() as s:
            row = s.one(
                """select tracking_id,status,category,effective_department,due,restricted
                from grievances where org=:o and citizen=:u and tracking_id=:t""",
                o=org,
                u=uid,
                t=tracking,
            )
        if not row:
            _safe_reply(wa_id, f"No matching report found for {tracking} in your account.")
            return
        if row["restricted"]:
            _safe_reply(wa_id, f"{row['tracking_id']}: Status is {row['status']} (private case).")
            return
        due_text = row["due"].strftime("%Y-%m-%d %H:%M UTC") if row["due"] else "Pending"
        dept = row["effective_department"] or "Pending assignment"
        _safe_reply(
            wa_id,
            f"Tracking ID: {row['tracking_id']}\n"
            f"Status: {row['status']}\n"
            f"Category: {row['category'] or 'Pending'}\n"
            f"Department: {dept}\n"
            f"Deadline: {due_text}",
        )
        return

    if command == "confirm" and draft_id:
        with db() as s:
            draft_row = s.one(
                """select * from drafts where org=:o and owner_id=:u and id=:i
                and version=:v for update""",
                o=org,
                u=uid,
                i=draft_id,
                v=draft_version,
            )
            if not draft_row or draft_row["gid"]:
                _reset_session(s, org, wa_id)
                s.commit()
                _safe_reply(wa_id, "No active draft to confirm. Send a new message to start.")
                return
            submit_body = Submit.model_validate(draft_row["body"])
            if pending_transcript:
                submit_body = submit_body.model_copy(update={"transcript_confirmed": True})
            try:
                submitted = cases.submit(s, actor, submit_body, str(draft_id), draft=draft_row)
            except HTTPException as exc:
                s.rollback()
                _safe_reply(
                    wa_id,
                    f"Could not register that draft ({exc.detail}). Send a new message to retry.",
                )
                return
        with db.begin() as s:
            _reset_session(s, org, wa_id)
        due = submitted["due"].strftime("%Y-%m-%d %H:%M UTC") if submitted.get("due") else "Pending"
        _safe_reply(
            wa_id,
            f"Report registered!\n"
            f"Tracking ID: {submitted['tracking_id']}\n"
            f"Status: {submitted['status']}\n"
            f"Deadline: {due}\n"
            f"Updates will be sent right here on WhatsApp.",
        )
        return

    with db() as s:
        master = rules(s, org)
        if not master:
            _safe_reply(wa_id, "Service catalog is not active yet. Please try again later.")
            return
        prior_body: dict[str, Any] = {}
        prior_sensitive = False
        if draft_id and draft_version:
            prev = s.one(
                """select body,analysis from drafts
                where org=:o and owner_id=:u and id=:i and version=:v and gid is null""",
                o=org,
                u=uid,
                i=draft_id,
                v=draft_version,
            )
            if prev:
                prior_body = prev["body"] or {}
                prior_analysis = prev["analysis"] or {}
                prior_sensitive = bool(
                    prior_analysis.get("sensitive") or prior_analysis.get("identity_hidden")
                )
    if prior_body.get("text") and state == "COLLECTING":
        combined_text = f"{prior_body['text']}\n{text}"[:5000]
    else:
        combined_text = text[:5000]
    if len(combined_text) < 5:
        _safe_reply(wa_id, "Please describe the issue in at least 5 characters.")
        return

    pin = Pin.model_validate(pending_location) if pending_location else None
    is_sensitive = prior_sensitive or sensitive(combined_text)
    report = Submit(
        text=combined_text,
        incident_location=pin,
        sensitive=is_sensitive,
        attachment_ids=[UUID(a) for a in pending_attachments[:4]],
        transcript_confirmed=False,
    )
    new_draft_id = draft_id if (draft_id and prior_body) else uuid4()
    turn = Turn(
        allow_ai=settings.ai_enabled and not is_sensitive,
        report=report,
        draft_id=new_draft_id if (draft_id and prior_body) else None,
        version=draft_version if (draft_id and prior_body) else 0,
    )
    # Run intake outside the DB session so external AI calls never hold a pool connection.
    analysis = intake(turn, master, new_draft_id, org, {})
    with db.begin() as s:
        if draft_id and prior_body:
            saved = s.one(
                """update drafts set body=cast(:b as jsonb),analysis=cast(:d as jsonb),
                version=version+1 where org=:o and id=:i and owner_id=:u and version=:v
                and gid is null returning id,version""",
                o=org,
                i=new_draft_id,
                u=uid,
                v=draft_version,
                b=report.model_dump_json(),
                d=analysis.model_dump_json(),
            )
        else:
            saved = s.one(
                """insert into drafts(org,id,owner_id,body,analysis)
                values(:o,:i,:u,cast(:b as jsonb),cast(:d as jsonb)) returning id,version""",
                o=org,
                i=new_draft_id,
                u=uid,
                b=report.model_dump_json(),
                d=analysis.model_dump_json(),
            )
        next_state = "COLLECTING" if analysis.missing else "AWAITING_CONFIRM"
        s.run(
            """update whatsapp_sessions set state=:st,active_draft_id=:d,
            active_draft_version=:v,pending_transcript=:tr,updated=now()
            where org=:o and wa_id=:w""",
            st=next_state,
            d=saved["id"],
            v=saved["version"],
            tr=pending_transcript,
            o=org,
            w=wa_id,
        )

    if analysis.missing:
        _safe_reply(wa_id, analysis.question or "Please share the service and taluka.")
        return

    if analysis.sensitive or analysis.identity_hidden:
        summary = "Protected report prepared (details kept private)."
    else:
        cat_label = analysis.category or "Pending review"
        area_label = analysis.taluka or "Pending"
        summary = f"Summary: {cat_label} · {area_label} · {analysis.severity or 'MEDIUM'}"
        if pending_transcript:
            summary += f"\nTranscript: {text[:300]}"
    _safe_reply(
        wa_id,
        f"{summary}\nReply YES to confirm and register, or CANCEL to discard.",
    )


def send_whatsapp_update(event: dict[str, Any]) -> None:
    """Deliver an async status notification while respecting 24h window and privacy."""
    from app.core.database import db
    from app.modules.templates import simulate

    if not settings.whatsapp_enabled or not settings.twilio_account_sid:
        return
    uid = event["payload"].get("uid")
    message_code = str(event["payload"].get("message", ""))
    language = str(event["payload"].get("language", "en"))
    with db() as s:
        row = s.one(
            """select ws.wa_id,g.tracking_id,g.restricted,g.identity_hidden
            from whatsapp_sessions ws
            join organization_memberships m on m.org=ws.org and m.uid=ws.uid
            join grievances g on g.org=ws.org and g.id=:g
            where ws.org=:o and ws.uid=:u and m.active
              and ws.last_inbound_at > now() - interval '24 hours'
              and (g.citizen=m.uid or ((not g.restricted or m.restricted)
                and (m.role='reviewer' or g.officer=m.uid)))""",
            o=event["org"],
            u=uid,
            g=event["gid"],
        )
    if not row:
        return
    if row["restricted"] or row["identity_hidden"]:
        body = "CivicAI: You have a private update on your case."
    else:
        preview = simulate(message_code, language)["whatsapp_body"]
        body = f"{preview}\nTracking ID: {row['tracking_id']}"
    send_twilio_whatsapp(row["wa_id"], body)
