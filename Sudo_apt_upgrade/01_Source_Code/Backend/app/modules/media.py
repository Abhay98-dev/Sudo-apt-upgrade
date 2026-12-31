import json
import struct
from io import BytesIO
from typing import Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Body, HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import Field

from app.core.auth import DB, User
from app.core.config import settings
from app.core.metrics import spent
from app.modules.cases import get
from app.modules.common import check, emit, lock
from app.modules.privacy import note
from app.modules.schemas import Input

router = APIRouter(prefix="/api/v1/uploads")


class Upload(Input):
    mime: Literal["image/jpeg", "image/png", "audio/webm", "audio/ogg"]
    size: int = Field(gt=0, le=8_000_000)
    consent: bool = False
    # The language the consent was given in, kept with the consent ledger row.
    language: Literal["en", "hi", "mr"] = "en"


def storage(method, path, **kwargs):
    token = settings.storage_service_credential
    check(token and settings.supabase_url.startswith("https://"), "Configure private storage", 503)
    headers = {"apikey": token, "Authorization": "Bearer " + token, **kwargs.pop("headers", {})}
    try:
        with spent("external"):
            r = httpx.request(
                method,
                settings.supabase_url + "/storage/v1/object/" + path,
                headers=headers,
                timeout=12,
                **kwargs,
            )
        r.raise_for_status()
        return r
    except httpx.HTTPError:
        raise HTTPException(502, "Storage unavailable") from None


def sanitize(content, mime):
    if mime.startswith("image"):
        try:
            image = Image.open(BytesIO(content), formats=["PNG", "JPEG"])
            check(
                Image.MIME[image.format] == mime and image.width * image.height <= 12_000_000,
                "Invalid image",
                422,
            )
            dest = BytesIO()
            fmt = image.format
            try:
                image = ImageOps.exif_transpose(image)
            except (struct.error, TypeError, KeyError, ValueError, OverflowError):
                # A malformed orientation tag should not discard otherwise valid pixels.
                image.load()
            if image.has_transparency_data:
                rgba = image.convert("RGBA")
                image = Image.new("RGB", rgba.size, "white")
                image.paste(rgba, mask=rgba.getchannel("A"))
            image.convert("RGB").save(dest, format=fmt)
            check(dest.tell() <= 8_000_000, "Image too large", 422)
            return dest.getvalue()
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            raise HTTPException(422, "Invalid image") from None
    valid = (
        content.startswith(b"OggS")
        if mime == "audio/ogg"
        else content.startswith(bytes.fromhex("1a45dfa3")) and b"webm" in content[:100]
    )
    check(valid and b"OpusHead" in content[:4096], "Invalid Opus recording", 422)
    return content


def describe(content, mime, aid=None):
    """Capture time, GPS, hashes and sharpness for photo checks. Run it before sanitize()."""
    import structlog

    from app.modules.evidence_verify import extract_image_evidence

    try:
        evidence = extract_image_evidence(content, expected_mime=mime)
        structlog.get_logger().info(
            "image_evidence_extracted",
            attachment_id=str(aid) if aid else None,
            **evidence.to_safe_log_dict(),
        )
        return json.dumps(evidence.to_staff_dict())
    except ValueError:
        raise HTTPException(422, "Invalid image") from None
    except Exception as error:  # noqa: BLE001 - damaged photo details must not stop the upload
        structlog.get_logger().warning("image_evidence_failed", error=type(error).__name__)
        return None


@router.post("/sign")
def ticket(s: DB, user: User, body: Upload):
    user.require("citizen", "officer")
    i = uuid4()
    lock(s, f"upload:{user.org}:{user.uid}")
    count = s.one(
        "select count(*) n from attachments where org=:o and owner_id=:u and created>now()-interval '1 hour'",
        o=user.org,
        u=user.uid,
    )["n"]
    check(count < 25, "Hourly upload limit", 429)
    s.run(
        "insert into attachments(org,id,owner_id,mime,size,consent) values(:o,:i,:u,:mime,:size,:consent)",
        o=user.org,
        u=user.uid,
        i=i,
        **body.model_dump(exclude={"language"}),
    )
    if body.consent and body.mime.startswith("audio"):
        note(s, user.org, user.uid, "voice_transcription", True, body.language, reference=i)
    s.commit()
    return {"id": i, "expires_in": 300}


@router.put("/{aid}")
def upload(
    s: DB, user: User, aid: UUID, content: bytes = Body(media_type="application/octet-stream")
):
    row = s.one(
        """select * from attachments where org=:o and id=:i and owner_id=:u and not verified and created>now()-interval '5 minutes'""",
        o=user.org,
        i=aid,
        u=user.uid,
    )
    check(row and row["size"] == len(content), "Upload unavailable", 404)
    s.rollback()
    photo = describe(content, row["mime"], aid) if row["mime"].startswith("image") else None
    data = sanitize(content, row["mime"])
    storage(
        "POST", f"evidence/{user.org}/{aid}", headers={"Content-Type": row["mime"]}, content=data
    )
    check(
        s.one(
            """update attachments set verified=true,photo=cast(:photo as jsonb)
        where org=:o and id=:i and not verified and owner_id=:u returning id""",
            photo=photo,
            o=user.org,
            i=aid,
            u=user.uid,
        ),
        "Upload already completed",
    )
    if row["mime"].startswith("audio") and row["consent"]:
        emit(s, user.org, None, "speech", attachment=aid)
    s.commit()
    return {"id": aid}


@router.get("/{aid}")
def download(s: DB, user: User, aid: UUID):
    row = s.one("select * from attachments where org=:o and id=:i and verified", o=user.org, i=aid)
    check(row, "Unavailable", 404)
    if row["gid"]:
        case = get(s, user, row["gid"])
        check(user.role == "citizen" or not case["identity_hidden"], "Unavailable", 404)
        if user.role == "citizen" and row["owner_id"] != user.uid:
            # Repair photos from before photo checks have no row here and stay visible.
            check(
                not s.one(
                    """select 1 from evidence_checks where org=:o and gid=:g
                and attachment=:a and decision is distinct from 'approved'""",
                    o=user.org,
                    g=row["gid"],
                    a=aid,
                ),
                "Unavailable",
                404,
            )
    else:
        check(row["owner_id"] == user.uid, "Unavailable", 404)
    s.rollback()
    url = storage("POST", f"sign/evidence/{user.org}/{aid}", json={"expiresIn": 60}).json()[
        "signedURL"
    ]
    return {
        "url": settings.supabase_url + "/storage/v1" + url,
        "transcript": row["transcript"] if row["owner_id"] == user.uid else None,
    }


def transcribe(event, usage):
    from app.ai.providers import transcribe as speech
    from app.core.database import db

    org, i = event["org"], event["payload"]["attachment"]
    with db() as s:
        file = s.one(
            """select mime from attachments where org=:o and id=:i and consent and verified and gid is null and transcript is null""",
            o=org,
            i=i,
        )
    if file:
        data = storage("GET", f"authenticated/evidence/{org}/{i}").content
        draft = speech(data, file["mime"], usage)
        with db.begin() as s:
            s.run(
                "update attachments set transcript=:text where org=:o and id=:i and gid is null",
                o=org,
                i=i,
                text=draft,
            )
