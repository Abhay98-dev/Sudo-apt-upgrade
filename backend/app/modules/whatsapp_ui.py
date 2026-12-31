"""Tap buttons and list pickers for WhatsApp, built on Twilio Content Templates.

Every interactive message has a plain-text twin. The twin is sent instead whenever buttons are
switched off, a template cannot be prepared, Twilio refuses the send, or Twilio later reports that
the message never arrived. A citizen who types the answer is handled exactly like one who taps.

Create the templates ahead of the first message with:  python -m app.modules.whatsapp_ui sync
"""

import hashlib
import json
import sys
import time
from functools import cache
from urllib.parse import urlsplit

import httpx
import redis
import structlog
from redis.exceptions import RedisError

from app.core.config import settings
from app.modules import whatsapp_twilio as wa
from app.modules.whatsapp_text import LANGS, t

log = structlog.get_logger()

CONTENT_HOST = "content.twilio.com"
CONTENT_API = f"https://{CONTENT_HOST}/v1/Content"
SID_TTL = 30 * 86400  # how long a template SID is remembered in Redis
MISS_TTL = 60  # how long one worker waits before trying a failed template again
OFF_TTL = 3600  # how long nobody asks for templates after Twilio refuses the whole account
PENDING_TTL = 600  # how long a plain-text twin waits for a delivery failure
PHONE_OFF_TTL = 86400  # buttons stay off this long for a phone that did not receive them
LAST_TTL = 86400  # how long the titles of the last buttons or list are remembered
MAX_ROWS = 10  # WhatsApp shows at most ten rows in one list
TITLE = 24  # longest list row title
NOTE = 72  # longest second line under a list row
BUTTON = 20  # longest button label
BODY = 900  # longest body passed as one variable
CARD_LIMITS = (80, 80, 40, 40, 300, 120)  # issue, department, area, expected by, details, extras

BUTTONS = {
    "card": (("yes", "btn_confirm"), ("edit", "btn_edit"), ("cancel", "btn_cancel")),
    "confirm": (("yes", "btn_confirm"), ("edit", "btn_edit"), ("cancel", "btn_cancel")),
    "yesno": (("yes", "btn_yes"), ("no", "btn_no")),
    "fixed": (("close", "btn_fixed"), ("reopen", "btn_not_fixed")),
}
LANG_BUTTONS = (("english", "English"), ("hindi", "हिंदी"), ("marathi", "मराठी"))

_MEM: dict[str, tuple[str, float]] = {}
_OFF: dict[str, tuple[float, str]] = {}  # account -> (recheck time, why Twilio refused it)
_client: redis.Redis | None = None


def _line(value: object, limit: int) -> str:
    """One line, never empty, never longer than the limit: what a template variable must be."""
    text = " ".join(str(value or "").split())
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text or "—"


def _norm(text: object) -> str:
    return " ".join(str(text).casefold().split())


def _card_body(lang: str) -> str:
    return "\n".join(
        [
            t(lang, "sum_head"),
            t(lang, "status_issue", issue="{{1}}"),
            t(lang, "sum_dept", dept="{{2}}"),
            t(lang, "sum_area", area="{{3}}"),
            t(lang, "status_due", due="{{4}}"),
            t(lang, "sum_text", text="{{5}}"),
            "{{6}}",
            "",
            t(lang, "card_ask"),
        ]
    )


@cache
def specs() -> dict[str, dict]:
    """Every template this service uses, keyed by a short name. The name carries a content hash."""
    out: dict[str, dict] = {}

    def add(key: str, language: str, kind: str, content: dict, samples: dict) -> None:
        types = {kind: content}
        mark = json.dumps([language, types], sort_keys=True, ensure_ascii=False).encode()
        out[key] = {
            "friendly_name": f"civicai_{key}_{hashlib.sha256(mark).hexdigest()[:8]}",
            "language": language,
            "variables": samples,
            "types": types,
        }

    def quick(lang: str, kind: str, body: str) -> dict:
        actions = [{"id": i, "title": t(lang, label)} for i, label in BUTTONS[kind]]
        return {"body": body, "actions": actions}

    card = {
        "1": "Pipeline leakage",
        "2": "Water Supply Department",
        "3": "Nanded",
        "4": "02 Jan 2027",
        "5": "The water pipe near the market is leaking.",
        "6": "Location shared",
    }
    for lang in LANGS:
        add(f"card_{lang}", lang, "twilio/quick-reply", quick(lang, "card", _card_body(lang)), card)
        for kind in ("confirm", "yesno", "fixed"):
            content = quick(lang, kind, "{{1}}")
            add(f"{kind}_{lang}", lang, "twilio/quick-reply", content, {"1": "Is this correct?"})
    choose = {
        "body": t("en", "lang_ask"),
        "actions": [{"id": i, "title": title} for i, title in LANG_BUTTONS],
    }
    add("lang", "en", "twilio/quick-reply", choose, {})
    # A list of each length, plain and with a second line under every row ("listd").
    for n in range(2, MAX_ROWS + 1):
        for noted in (False, True):
            step = 3 if noted else 2
            rows, samples = [], {"1": "Please choose one:", "2": "Choose"}
            for k in range(n):
                at = 3 + step * k
                row = {"id": f"{{{{{at}}}}}", "item": f"{{{{{at + 1}}}}}"}
                samples[str(at)] = f"option-{k + 1}"
                samples[str(at + 1)] = f"Option {k + 1}"
                if noted:
                    row["description"] = f"{{{{{at + 2}}}}}"
                    samples[str(at + 2)] = f"More about option {k + 1}"
                rows.append(row)
            content = {"body": "{{1}}", "button": "{{2}}", "items": rows}
            name = f"{'listd' if noted else 'list'}_{n}"
            add(name, "en", "twilio/list-picker", content, samples)
    return out


def _redis() -> redis.Redis:
    global _client  # one lazy connection pool for each process
    if _client is None:
        _client = redis.Redis.from_url(
            settings.redis_url, socket_timeout=2, socket_connect_timeout=2, decode_responses=True
        )
    return _client


def _get(key: str) -> str | None:
    try:
        return _redis().get(key)
    except RedisError:
        return None


def _set(key: str, value: str, ttl: int, nx: bool = False) -> bool:
    try:
        return bool(_redis().set(key, value, ex=ttl, nx=nx))
    except RedisError:
        return False


def _pop(key: str) -> str | None:
    """Read and delete in one step, so two delivery reports cannot both claim the same twin."""
    try:
        with _redis().pipeline() as pipe:
            pipe.get(key)
            pipe.delete(key)
            return pipe.execute()[0]
    except RedisError:
        return None


def _api(method: str, url: str, **kw) -> httpx.Response:
    auth = (settings.twilio_account_sid, settings.twilio_auth_token)
    with httpx.Client(timeout=15.0, trust_env=False, follow_redirects=False) as client:
        return client.request(method, url, auth=auth, **kw)


def _find(name: str) -> str:
    """The SID of an existing template with this exact name, or ""."""
    url = f"{CONTENT_API}?PageSize=100"
    for _ in range(20):
        r = _api("GET", url)
        r.raise_for_status()
        data = r.json()
        for item in data.get("contents") or []:
            if item.get("friendly_name") == name:
                return str(item.get("sid") or "")
        after = urlsplit(str((data.get("meta") or {}).get("next_page_url") or ""))
        if after.scheme != "https" or after.hostname != CONTENT_HOST:
            break
        url = after.geturl()
    return ""


def _create(spec: dict) -> str:
    r = _api("POST", CONTENT_API, json=spec)
    r.raise_for_status()
    return str(r.json().get("sid") or "")


def _account() -> str:
    return hashlib.sha256(settings.twilio_account_sid.encode()).hexdigest()[:8]


def _slot(name: str) -> str:
    return f"wa:tpl:{_account()}:{name}"


def refused() -> str:
    """Why Twilio refuses templates for this account, or "". It refuses a Trial account."""
    account = _account()
    until, why = _OFF.get(account, (0.0, ""))
    if until > time.monotonic():
        return why
    if why := _get(f"wa:tpl:off:{account}") or "":
        _OFF[account] = (time.monotonic() + MISS_TTL, why)
    else:
        _OFF.pop(account, None)
    return why


def sid_for(key: str, force: bool = False) -> str:
    """The template SID for a spec, creating the template on first use. "" means: use text."""
    spec = specs().get(key)
    if not spec or not (settings.twilio_account_sid and settings.twilio_auth_token):
        return ""
    name = spec["friendly_name"]
    hit = _MEM.get(name)
    if hit and (hit[0] or (hit[1] > time.monotonic() and not force)):
        return hit[0]
    if sid := _get(_slot(name)):
        _MEM[name] = (sid, 0.0)
        return sid
    if not force and refused():
        return ""
    sid = ""
    # One worker creates a template; the others answer in plain text until it exists.
    if _set(f"wa:tpl:lock:{name}", "1", 30, nx=True) or force:
        try:
            sid = _find(name) or _create(spec)
        except httpx.HTTPStatusError as exc:
            try:
                detail = exc.response.json()
            except ValueError:
                detail = {}
            status = exc.response.status_code
            message = str(detail.get("message") or "")[:200]
            log.warning(
                "whatsapp_template_failed",
                template=key,
                status=status,
                code=str(detail.get("code") or "")[:12],
                message=message,
            )
            if status in {401, 403}:
                # Twilio refused the account, not this template. Every other one would fail too.
                why = f"HTTP {status} {message}".strip()
                _OFF[_account()] = (time.monotonic() + MISS_TTL, why)
                _set(f"wa:tpl:off:{_account()}", why, OFF_TTL)
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("whatsapp_template_failed", template=key, error=type(exc).__name__)
    _MEM[name] = (sid, time.monotonic() + MISS_TTL)
    if sid:
        _set(_slot(name), sid, SID_TTL)
    return sid


def forget(key: str) -> None:
    """Drop a remembered SID after Twilio refused it, so the template is looked up again."""
    spec = specs().get(key)
    if not spec:
        return
    _MEM.pop(spec["friendly_name"], None)
    _pop(_slot(spec["friendly_name"]))


def _render(lang: str, ui: dict) -> tuple[str, dict[str, str], list[tuple[str, str]]] | None:
    """Template key, variables, and (title, id) pairs of what the citizen can tap."""
    kind = ui.get("kind")
    if kind == "lang":
        return "lang", {}, [(title, i) for i, title in LANG_BUTTONS]
    if kind in BUTTONS:
        taps = [(t(lang, label), i) for i, label in BUTTONS[kind]]
        if kind == "card":
            values = list(ui.get("vars") or [])
            if len(values) != len(CARD_LIMITS):
                return None
            limits = zip(values, CARD_LIMITS, strict=True)
            return (
                f"card_{lang}",
                {str(n): _line(v, cap) for n, (v, cap) in enumerate(limits, 1)},
                taps,
            )
        if not str(ui.get("body") or "").strip():
            return None
        return f"{kind}_{lang}", {"1": _line(ui["body"], BODY)}, taps
    if kind == "list":
        # A row is (id, title) or (id, title, note); the note is the second line under the title.
        rows = [[str(x).strip() for x in row] for row in ui.get("items") or []]
        if not 2 <= len(rows) <= MAX_ROWS:
            return None
        if any(len(row) < 2 or not row[0] or len(row[0]) > 200 for row in rows):
            return None
        if len({row[0] for row in rows}) != len(rows) or not str(ui.get("body") or "").strip():
            return None
        noted = len(rows[0]) > 2 and bool(rows[0][2])
        step = 3 if noted else 2
        values = {"1": _line(ui["body"], BODY), "2": _line(ui.get("button"), BUTTON)}
        taps = []
        for k, row in enumerate(rows):
            at, title = 3 + step * k, _line(row[1], TITLE)
            values[str(at)] = row[0]
            values[str(at + 1)] = title
            if noted:
                values[str(at + 2)] = _line(row[2] if len(row) > 2 else "", NOTE)
            taps.append((title, row[0]))
        return f"{'listd' if noted else 'list'}_{len(rows)}", values, taps
    return None


def prepare(to: str, lang: str, ui: dict | None, hook: str = "") -> dict | None:
    """Everything needed to send `ui` with buttons, or None when plain text must be used."""
    if not ui or not (settings.whatsapp_enabled and settings.whatsapp_interactive):
        return None
    # Without a delivery report there is no way to notice a lost message and resend it as text.
    # A push has no request to take the address from, so the last one Twilio signed is kept.
    callback = (hook or settings.whatsapp_webhook_url).split("#", 1)[0].strip()
    if not callback.startswith("https://"):
        callback = str(_get("wa:ui:hook") or "")
    if not callback.startswith("https://"):
        return None
    if hook and not settings.whatsapp_webhook_url:
        _set("wa:ui:hook", callback, SID_TTL)
    if _get(f"wa:ui:off:{wa.wa_hash(to)}"):
        return None
    made = _render(lang if lang in LANGS else "en", ui)
    if not made:
        return None
    key, values, taps = made
    sid = sid_for(key)
    if not sid:
        return None
    return {"key": key, "sid": sid, "variables": values, "callback": callback, "taps": taps}


def send(to: str, ready: dict, fallback: str = "") -> bool:
    """Send a prepared interactive message. False means the caller sends the text twin now."""
    try:
        sid = wa.send_content(to, ready["sid"], ready["variables"], ready["callback"])
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status in (400, 404):
            forget(ready["key"])
        log.warning(
            "whatsapp_interactive_rejected",
            wa=wa.wa_hash(to),
            template=ready["key"],
            status=status,
        )
        return False
    except httpx.HTTPError as exc:
        log.warning(
            "whatsapp_interactive_failed",
            wa=wa.wa_hash(to),
            template=ready["key"],
            error=type(exc).__name__,
        )
        return False
    if not sid:
        return False
    who = wa.wa_hash(to)
    if fallback:
        twin = json.dumps({"to": to, "body": fallback}, ensure_ascii=False)
        _set(f"wa:ui:{sid}", twin, PENDING_TTL)
    titles = {_norm(title): i for title, i in ready.get("taps") or []}
    _set(f"wa:ui:last:{who}", json.dumps(titles, ensure_ascii=False), LAST_TTL)
    log.info("whatsapp_interactive_sent", wa=who, template=ready["key"])
    return True


def deliver(to: str, lang: str, ui: dict | None, fallback: str = "", hook: str = "") -> bool:
    ready = prepare(to, lang, ui, hook)
    return bool(ready) and send(to, ready, fallback)


def failed(message_sid: str) -> tuple[str, str] | None:
    """Twilio reported a lost interactive message: (recipient, text twin) to send once, or None."""
    raw = _pop(f"wa:ui:{message_sid}") if message_sid else None
    if not raw:
        return None
    try:
        item = json.loads(raw)
    except ValueError:
        return None
    to, body = str(item.get("to") or ""), str(item.get("body") or "")
    if not to or not body:
        return None
    _set(f"wa:ui:off:{wa.wa_hash(to)}", "1", PHONE_OFF_TTL)
    log.warning("whatsapp_interactive_undelivered", wa=wa.wa_hash(to))
    return to, body


def resolve(wa_id: str, text: str) -> str:
    """The id behind a button or list title that came back as ordinary text, or ""."""
    if not text or len(text) > 60:
        return ""
    if not (settings.whatsapp_enabled and settings.whatsapp_interactive):
        return ""
    raw = _get(f"wa:ui:last:{wa.wa_hash(wa_id)}")
    if not raw:
        return ""
    try:
        titles = json.loads(raw)
    except ValueError:
        return ""
    found = titles.get(_norm(text)) if isinstance(titles, dict) else None
    return found if isinstance(found, str) else ""


def clear(wa_id: str) -> None:
    """Forget the last buttons shown, so an old title is not read as a tap."""
    if settings.whatsapp_enabled and settings.whatsapp_interactive:
        _pop(f"wa:ui:last:{wa.wa_hash(wa_id)}")


def sync() -> dict[str, str]:
    """Create every missing template now, so the first citizen does not wait for it."""
    _OFF.pop(_account(), None)
    _pop(f"wa:tpl:off:{_account()}")
    done: dict[str, str] = {}
    for key in specs():
        # Once Twilio refuses the account, the remaining templates are not attempted.
        done[key] = "" if refused() else sid_for(key, force=True)
    return done


if __name__ == "__main__":
    if sys.argv[1:] != ["sync"]:
        raise SystemExit("usage: python -m app.modules.whatsapp_ui sync")
    result = sync()
    for name, value in result.items():
        sys.stdout.write(f"{name}: {'ready' if value else 'FAILED'}\n")
    if reason := refused():
        sys.stdout.write(f"Twilio refused templates for this account: {reason}\n")
        sys.stdout.write("Replies stay plain text. A Trial account must be upgraded first.\n")
    raise SystemExit(0 if all(result.values()) else 1)
