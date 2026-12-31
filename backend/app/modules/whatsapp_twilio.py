"""Twilio WhatsApp transport: webhook verification, sending and safe media download.

The conversation itself lives in whatsapp_flow. This module never imports it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import math
import socket
from urllib.parse import parse_qsl, urljoin, urlsplit

import httpx
import structlog
from fastapi import APIRouter, HTTPException, Request, Response
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.core.config import settings

router = APIRouter()
log = structlog.get_logger()

MAX_WEBHOOK_BYTES = 64_000
MAX_MEDIA_BYTES = 8_000_000
MAX_MEDIA_ITEMS = 4
MAX_REDIRECTS = 3
SUPPORTED_IMAGE_MIMES = {"image/jpeg", "image/png"}
SUPPORTED_AUDIO_MIMES = {"audio/ogg", "audio/webm"}
TWILIO_API_HOST = "api.twilio.com"
EMPTY_TWIML = '<?xml version="1.0" encoding="UTF-8"?><Response></Response>'


def wa_hash(wa_id: str) -> str:
    """Return a short non-reversible digest so phone numbers are never logged."""
    return hashlib.sha256(wa_id.encode("utf-8")).hexdigest()[:12]


def normalize_mime(content_type: str | None) -> str:
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().lower()


def same(left: str, right: str) -> bool:
    """Constant-time comparison that also accepts non-ASCII input without raising."""
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def verify_twilio_signature(
    url: str, params: dict[str, str], signature: str, auth_token: str
) -> bool:
    """Verify Twilio's HMAC-SHA1 X-Twilio-Signature header."""
    if not url or not signature or not auth_token:
        return False
    payload = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    digest = hmac.new(auth_token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1).digest()
    return same(base64.b64encode(digest).decode("ascii"), signature.strip())


def reconstruct_public_url(
    scheme: str, host: str, path: str, query: str, headers: dict[str, str]
) -> str:
    """Rebuild the external URL signed by Twilio behind a tunnel or reverse proxy."""
    lower = {k.lower(): v for k, v in headers.items()}
    fwd_proto = lower.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
    use_scheme = fwd_proto if fwd_proto in {"http", "https"} else scheme
    fwd_host = lower.get("x-forwarded-host", "").split(",", 1)[0].strip()
    use_host = fwd_host or lower.get("host", "").strip() or host
    suffix = f"?{query}" if query else ""
    return f"{use_scheme}://{use_host}{path}{suffix}"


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


def ack(background: BackgroundTask | None = None) -> Response:
    """Empty TwiML: Twilio is told the message arrived and sends nothing back itself."""
    return Response(content=EMPTY_TWIML, media_type="application/xml", background=background)


async def _read_capped(request: Request) -> bytes:
    declared = request.headers.get("content-length", "")
    if declared and (
        not declared.isdecimal() or len(declared) > 7 or int(declared) > MAX_WEBHOOK_BYTES
    ):
        raise HTTPException(413, "Webhook payload too large")
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_WEBHOOK_BYTES:
            raise HTTPException(413, "Webhook payload too large")
        chunks.append(chunk)
    return b"".join(chunks)


def _signed(request: Request, params: dict[str, str]) -> str:
    """The public URL Twilio signed (without any #fragment), or "" when the signature is wrong."""
    signature = request.headers.get("x-twilio-signature", "")
    fixed = settings.whatsapp_webhook_url.strip()
    if fixed:
        # Twilio's connection overrides (#rc=3&rp=5xx) may or may not be part of the signed URL.
        candidates = [fixed, fixed.split("#", 1)[0]]
    else:
        candidates = [
            reconstruct_public_url(
                request.url.scheme,
                request.url.netloc,
                request.url.path,
                request.url.query,
                dict(request.headers),
            )
        ]
    token = settings.twilio_auth_token
    for url in candidates:
        if verify_twilio_signature(url, params, signature, token):
            return url.split("#", 1)[0]
    return ""


def _undelivered(message_sid: str) -> tuple[str, str] | None:
    """The plain-text twin of a tap-button message that Twilio could not deliver, if any."""
    from app.modules import whatsapp_ui

    return whatsapp_ui.failed(message_sid)


def _enqueue(payload: dict) -> None:
    from app.workers.jobs import process_whatsapp_message

    process_whatsapp_message.apply_async(args=[payload], queue=settings.whatsapp_queue, retry=False)


@router.post("/webhooks/whatsapp/twilio", include_in_schema=False)
async def twilio_webhook(request: Request) -> Response:
    """Verify an inbound Twilio message, queue it and acknowledge at once.

    The reply is sent later by the worker. A 503 here makes Twilio retry when the webhook URL
    carries the override "#rc=3&rp=5xx"; MessageSid de-duplication makes that retry safe.
    """
    from app import main

    if not (
        settings.whatsapp_enabled and settings.twilio_auth_token and settings.twilio_account_sid
    ):
        raise HTTPException(503, "WhatsApp integration is disabled")
    host = request.client.host if request.client else "local"
    await run_in_threadpool(main.limit, f"hook:{host}", settings.whatsapp_webhook_rpm)
    raw = await _read_capped(request)
    if normalize_mime(request.headers.get("content-type")) != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Unsupported webhook content type")
    try:
        pairs = parse_qsl(raw.decode("utf-8"), keep_blank_values=True, max_num_fields=200)
    except ValueError:
        raise HTTPException(422, "Invalid WhatsApp webhook payload") from None
    params = dict(pairs)
    hook = _signed(request, params)
    if not hook:
        log.warning("whatsapp_signature_rejected")
        raise HTTPException(403, "Invalid signature")
    if not same(params.get("AccountSid", ""), settings.twilio_account_sid):
        log.warning("whatsapp_account_rejected")
        raise HTTPException(403, "Invalid signature")

    if status := params.get("MessageStatus"):
        if status in {"failed", "undelivered"}:
            log.warning(
                "whatsapp_delivery_status",
                status=status,
                code=params.get("ErrorCode", "")[:12],
                message_sid=params.get("MessageSid", "")[:64],
            )
            # Buttons or a list that did not arrive are sent again as ordinary text.
            resend = await run_in_threadpool(_undelivered, params.get("MessageSid", "")[:64])
            if resend:
                return ack(BackgroundTask(safe_reply, *resend))
        return ack()

    message_sid = params.get("MessageSid", "")
    wa_id = params.get("From", "")
    if not 1 <= len(message_sid) <= 64 or not wa_id.startswith("whatsapp:") or len(wa_id) > 120:
        raise HTTPException(422, "Invalid WhatsApp webhook payload")
    sender = wa_hash(wa_id)
    try:
        await run_in_threadpool(main.limit, f"wa:{sender}", settings.whatsapp_sender_rpm)
    except HTTPException:
        # Acknowledge so Twilio does not retry a sender who is flooding the channel.
        log.warning("whatsapp_rate_limited", wa=sender)
        return ack()

    place = parse_location(params.get("Latitude"), params.get("Longitude"))
    count = params.get("NumMedia", "")
    count = min(int(count), MAX_MEDIA_ITEMS) if count.isdecimal() and len(count) <= 3 else 0
    payload = {
        "message_sid": message_sid,
        "wa_id": wa_id,
        "text": params.get("Body", "").strip()[:5000],
        # A tapped button or list row carries the id it was sent with.
        "tap": (params.get("ButtonPayload") or params.get("ListId") or "").strip()[:200],
        "hook": hook,
        "latitude": place[0] if place else None,
        "longitude": place[1] if place else None,
        "address": (params.get("Address") or params.get("Label") or "").strip()[:240],
        "media": [
            {
                "url": params[f"MediaUrl{n}"][:2000],
                "type": normalize_mime(params.get(f"MediaContentType{n}")),
            }
            for n in range(count)
            if params.get(f"MediaUrl{n}")
        ],
    }
    try:
        await run_in_threadpool(_enqueue, payload)
    except (OperationalError, OSError, RedisError) as exc:
        log.warning("whatsapp_enqueue_failed", wa=sender, error=type(exc).__name__)
        raise HTTPException(503, "Try again shortly") from None
    log.info(
        "whatsapp_inbound_queued",
        message_sid=message_sid,
        wa=sender,
        has_media=bool(payload["media"]),
        has_location=place is not None,
    )
    return ack()


def split_message(body: str, limit: int = 1500, parts: int = 4) -> list[str]:
    """Break a long reply at line or word boundaries; WhatsApp rejects bodies over 1600."""
    rest = body.strip()
    out: list[str] = []
    while rest and len(out) < parts:
        if len(rest) <= limit:
            out.append(rest)
            break
        cut = rest.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = rest.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        piece = rest[:cut].rstrip()
        if piece:
            out.append(piece)
        rest = rest[cut:].lstrip()
    return out


def send_twilio_whatsapp(
    to: str, body: str = "", *, content_sid: str = "", variables: dict | None = None
) -> bool:
    """Send free-form text, or an approved Content Template outside the 24-hour window."""
    sid = settings.twilio_account_sid
    token = settings.twilio_auth_token
    if not (settings.whatsapp_enabled and sid and token) or not to.startswith("whatsapp:"):
        log.info("whatsapp_send_skipped", wa=wa_hash(to))
        return False
    if content_sid:
        forms = [{"ContentSid": content_sid, "ContentVariables": json.dumps(variables or {})}]
    else:
        forms = [{"Body": part} for part in split_message(body)]
    if not forms:
        return False
    url = f"https://{TWILIO_API_HOST}/2010-04-01/Accounts/{sid}/Messages.json"
    with httpx.Client(timeout=15.0, trust_env=False, follow_redirects=False) as client:
        for form in forms:
            client.post(
                url,
                auth=(sid, token),
                data={"From": settings.twilio_whatsapp_from, "To": to, **form},
            ).raise_for_status()
    return True


def send_content(to: str, content_sid: str, variables: dict, callback: str = "") -> str:
    """Send tap buttons or a list inside the 24-hour window; returns the message SID.

    Twilio accepts the request before WhatsApp delivers it, so a failure can arrive later on the
    status callback. Returns "" when nothing was sent.
    """
    sid = settings.twilio_account_sid
    token = settings.twilio_auth_token
    ready = settings.whatsapp_enabled and sid and token and content_sid
    if not ready or not to.startswith("whatsapp:"):
        log.info("whatsapp_send_skipped", wa=wa_hash(to))
        return ""
    form = {"From": settings.twilio_whatsapp_from, "To": to, "ContentSid": content_sid}
    if variables:
        form["ContentVariables"] = json.dumps(variables, ensure_ascii=False)
    if callback:
        form["StatusCallback"] = callback
    url = f"https://{TWILIO_API_HOST}/2010-04-01/Accounts/{sid}/Messages.json"
    with httpx.Client(timeout=15.0, trust_env=False, follow_redirects=False) as client:
        r = client.post(url, auth=(sid, token), data=form)
        r.raise_for_status()
        try:
            return str(r.json().get("sid") or "accepted")
        except (ValueError, AttributeError):
            return "accepted"


def safe_reply(wa_id: str, body: str) -> bool:
    """Reply inside the conversation; a failed send is logged and never raised."""
    try:
        return send_twilio_whatsapp(wa_id, body)
    except httpx.HTTPError as exc:
        log.warning("whatsapp_reply_failed", wa=wa_hash(wa_id), error=type(exc).__name__)
        return False


def _blocked_address(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return True
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return (
        not ip.is_global
        or ip.is_multicast
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_unspecified
    )


def _blocked_host(host: str) -> bool:
    name = host.strip("[]").rstrip(".").lower()
    if not name or name in {"localhost", "ip6-localhost"}:
        return True
    if name.endswith((".localhost", ".local", ".internal")):
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return _blocked_address(name)


def validate_media_url(url: str, *, require_twilio_host: bool, resolve: bool = False) -> str:
    """Allow only public HTTPS media URLs; the first hop must be Twilio's API host.

    With resolve=True the host is looked up and refused when any address is private. The
    connection is made after this check, so a DNS answer that changes in between is not caught.
    """
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host:
        raise ValueError("Media URL must use HTTPS")
    if parsed.username or parsed.password:
        raise ValueError("Media URL must not carry credentials")
    if parsed.port not in (None, 443):
        raise ValueError("Media URL must use the default port")
    if _blocked_host(host):
        raise ValueError("Media host is not allowed")
    if require_twilio_host and host != TWILIO_API_HOST:
        raise ValueError("Media URL must come from Twilio")
    if resolve:
        try:
            found = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except OSError:
            raise ValueError("Media host does not resolve") from None
        if not found or any(_blocked_address(str(item[4][0])) for item in found):
            raise ValueError("Media host is not allowed")
    return url


def download_twilio_media(media_url: str, *, max_bytes: int = MAX_MEDIA_BYTES) -> tuple[bytes, str]:
    """Download WhatsApp media without leaking Basic Auth across redirects."""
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
                    following = urljoin(current, target)
                    validate_media_url(following, require_twilio_host=False, resolve=True)
                    # Twilio credentials go only to Twilio, never to the media CDN.
                    send_auth = (urlsplit(following).hostname or "").lower() == TWILIO_API_HOST
                    current = following
                    continue
                response.raise_for_status()
                declared = response.headers.get("content-length", "")
                if declared.isdecimal() and int(declared) > max_bytes:
                    raise ValueError("Media exceeds maximum allowed size")
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError("Media exceeds maximum allowed size")
                    chunks.append(chunk)
                return b"".join(chunks), normalize_mime(response.headers.get("content-type"))
    raise ValueError("Too many media redirects")
