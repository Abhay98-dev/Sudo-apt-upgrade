"""Extension 04: privacy-safe photo evidence extraction & anti-spoofing checks.

Pure Pillow + stdlib implementation (no GPU, no heavy native deps, zero API cost).
EXIF metadata (timestamp, GPS) must be extracted BEFORE upload sanitization strips
it from the stored/served image bytes. EXIF GPS/time are staff-only and never prove
fraud or confirm a repair by themselves.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from io import BytesIO
from math import asin, cos, isfinite, radians, sin, sqrt
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

IST = timezone(timedelta(hours=5, minutes=30))
MAX_IMAGE_PIXELS = 12_000_000

EXIF_TAG_DATETIME_ORIGINAL = 36867
EXIF_TAG_DATETIME_DIGITIZED = 36868
EXIF_TAG_DATETIME = 306
EXIF_TAG_GPS_IFD = 34853

EXIF_SUBTAG_EXIF = 34665

# Conservative defaults for deterministic triage; doubtful cases always go to human review.
DHASH_EXACT_OR_RECOMPRESSED_MAX = 8
CROP_HASH_MAX = 8
DEFAULT_MAX_GPS_DISTANCE_M = 250.0
DEFAULT_MIN_SHARPNESS = 18.0
DEFAULT_TIME_SKEW_MINUTES = 5

EARTH_RADIUS_M = 6_371_000.0


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = radians(lat1), radians(lat2)
    dp = radians(lat2 - lat1)
    dl = radians(lon2 - lon1)
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * asin(min(1.0, sqrt(a)))


def _rational_to_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        num, den = value
        return float(num) / float(den)


def _dms_to_decimal(dms: Any, ref: str | bytes | None) -> float | None:
    try:
        if not dms or len(dms) != 3:
            return None
        deg = _rational_to_float(dms[0])
        minutes = _rational_to_float(dms[1])
        seconds = _rational_to_float(dms[2])
        decimal = deg + minutes / 60.0 + seconds / 3600.0
        if not isfinite(decimal):
            return None
        if isinstance(ref, bytes):
            ref = ref.decode("ascii", errors="ignore")
        if not isinstance(ref, str):
            return None
        ref_norm = ref.strip().upper()
        if ref_norm not in ("N", "S", "E", "W"):
            return None
        if ref_norm in ("S", "W"):
            decimal = -decimal
        return round(decimal, 6)
    except (TypeError, ValueError, ZeroDivisionError, OverflowError, AttributeError, IndexError):
        return None


def _parse_exif_datetime(raw: Any, default_tz: timezone = IST) -> str | None:
    """Parse EXIF timestamps. Naive camera times default to IST (Nanded local time)."""
    if not raw:
        return None
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("ascii", errors="ignore")
        text = str(raw).strip().strip("\x00")
    except (TypeError, ValueError, AttributeError):
        return None
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M:%S%z"):
        try:
            dt = datetime.strptime(text, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=default_tz)
            return dt.astimezone(UTC).isoformat()
        except (ValueError, OverflowError):
            continue
    return None


def _pixels(image: Image.Image) -> list[int]:
    if hasattr(image, "get_flattened_data"):
        return list(image.get_flattened_data())
    return list(image.getdata())


def dhash(image: Image.Image, hash_size: int = 8) -> str:
    """Compute a 64-bit horizontal difference hash as a 16-char hex string."""
    gray = image.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = _pixels(gray)
    bits = 0
    width = hash_size + 1
    for row in range(hash_size):
        row_offset = row * width
        for col in range(hash_size):
            bits = (bits << 1) | int(pixels[row_offset + col] > pixels[row_offset + col + 1])
    return f"{bits:0{(hash_size * hash_size) // 4}x}"


def hamming_distance(hex_a: str, hex_b: str) -> int:
    """Return Hamming distance between two equal-length hex hashes."""
    if not hex_a or not hex_b or len(hex_a) != len(hex_b):
        return 64
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


def crop_hashes(image: Image.Image) -> dict[str, str]:
    """Compute regional dHashes to catch cropped copies without heavy ML libs."""
    w, h = image.size
    if w < 16 or h < 16:
        return {"full": dhash(image)}
    # Center + 4 quadrants + middle band catch common edge/screenshot crops.
    regions = {
        "center_70": (int(w * 0.15), int(h * 0.15), int(w * 0.85), int(h * 0.85)),
        "top_left": (0, 0, int(w * 0.6), int(h * 0.6)),
        "top_right": (int(w * 0.4), 0, w, int(h * 0.6)),
        "bottom_left": (0, int(h * 0.4), int(w * 0.6), h),
        "bottom_right": (int(w * 0.4), int(h * 0.4), w, h),
    }
    return {name: dhash(image.crop(box)) for name, box in regions.items()}


def sharpness_score(image: Image.Image) -> float:
    """Estimate image clarity via discrete Laplacian variance on a small thumbnail."""
    thumb = image.convert("L")
    thumb.thumbnail((192, 192), Image.Resampling.BILINEAR)
    w, h = thumb.size
    if w < 3 or h < 3:
        return 0.0
    px = _pixels(thumb)
    values: list[float] = []
    for y in range(1, h - 1):
        row = y * w
        for x in range(1, w - 1):
            idx = row + x
            lap = 4 * px[idx] - px[idx - 1] - px[idx + 1] - px[idx - w] - px[idx + w]
            values.append(float(lap))
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    return round(variance, 2)


@dataclass(frozen=True)
class ImageEvidence:
    sha256: str
    dhash: str
    crop_hashes: dict[str, str]
    width: int
    height: int
    sharpness: float
    exif_time: str | None = None
    exif_lat: float | None = None
    exif_lng: float | None = None

    def to_staff_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_safe_log_dict(self) -> dict[str, Any]:
        """Privacy-safe summary without EXIF coordinates or exact timestamp."""
        return {
            "width": self.width,
            "height": self.height,
            "sharpness": self.sharpness,
            "has_exif_time": self.exif_time is not None,
            "has_exif_gps": self.exif_lat is not None and self.exif_lng is not None,
        }


def extract_image_evidence(
    raw_bytes: bytes,
    *,
    expected_mime: str | None = None,
    default_tz: timezone = IST,
) -> ImageEvidence:
    """Extract integrity hashes, sharpness, and EXIF time/GPS BEFORE sanitization."""
    sha = hashlib.sha256(raw_bytes).hexdigest()
    try:
        with Image.open(BytesIO(raw_bytes), formats=["PNG", "JPEG"]) as img:
            if expected_mime and Image.MIME.get(img.format or "") != expected_mime:
                raise ValueError("Image format does not match declared MIME type")
            if img.width * img.height > MAX_IMAGE_PIXELS:
                raise ValueError("Image exceeds pixel limit")
            exif_time: str | None = None
            exif_lat: float | None = None
            exif_lng: float | None = None
            try:
                exif = img.getexif()
            except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError):
                exif = None
            if exif:
                try:
                    exif_sub = exif.get_ifd(EXIF_SUBTAG_EXIF) if hasattr(exif, "get_ifd") else {}
                    raw_time = (
                        exif_sub.get(EXIF_TAG_DATETIME_ORIGINAL)
                        or exif_sub.get(EXIF_TAG_DATETIME_DIGITIZED)
                        or exif.get(EXIF_TAG_DATETIME)
                    )
                    exif_time = _parse_exif_datetime(raw_time, default_tz=default_tz)
                except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError):
                    exif_time = None

                try:
                    gps = exif.get_ifd(EXIF_TAG_GPS_IFD) if hasattr(exif, "get_ifd") else {}
                    if gps and 2 in gps and 4 in gps:
                        lat = _dms_to_decimal(gps.get(2), gps.get(1))
                        lng = _dms_to_decimal(gps.get(4), gps.get(3))
                        if (
                            lat is not None
                            and lng is not None
                            and -90 <= lat <= 90
                            and -180 <= lng <= 180
                        ):
                            exif_lat, exif_lng = lat, lng
                except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError):
                    exif_lat = exif_lng = None

            oriented = ImageOps.exif_transpose(img).convert("RGB")
            return ImageEvidence(
                sha256=sha,
                dhash=dhash(oriented),
                crop_hashes=crop_hashes(oriented),
                width=oriented.width,
                height=oriented.height,
                sharpness=sharpness_score(oriented),
                exif_time=exif_time,
                exif_lat=exif_lat,
                exif_lng=exif_lng,
            )
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid image for evidence extraction") from exc


def _as_utc(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _crop_similarity_hit(a: ImageEvidence, b: dict[str, Any]) -> tuple[bool, int, str]:
    """Check whether any crop region of `a` matches full or regional hash of `b`."""
    b_full = str(b.get("dhash") or "")
    b_crops: dict[str, str] = dict(b.get("crop_hashes") or {})
    best_dist = 64
    best_label = ""
    if b_full:
        for name, h in a.crop_hashes.items():
            d = hamming_distance(h, b_full)
            if d < best_dist:
                best_dist = d
                best_label = f"{name}~full"
    for b_name, bh in b_crops.items():
        if a.dhash:
            d = hamming_distance(a.dhash, bh)
            if d < best_dist:
                best_dist = d
                best_label = f"full~{b_name}"
        if b_name in a.crop_hashes:
            d = hamming_distance(a.crop_hashes[b_name], bh)
            if d < best_dist:
                best_dist = d
                best_label = f"{b_name}~{b_name}"
    return best_dist <= CROP_HASH_MAX, best_dist, best_label


@dataclass
class VerificationReport:
    matched: list[str] = field(default_factory=list)
    suspicious: list[str] = field(default_factory=list)
    uncertain: list[str] = field(default_factory=list)
    gps_distance_m: float | None = None
    needs_human_review: bool = True
    ai_confirms_repair: bool = False  # AI alone can never confirm a repair.
    summary: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_staff_dict(self) -> dict[str, Any]:
        return asdict(self)


def verify_resolution_evidence(
    *,
    after: ImageEvidence,
    complaint_created: datetime | str | None,
    incident_pin: tuple[float, float] | None = None,
    checked_at: datetime | None = None,
    before: ImageEvidence | None = None,
    archive: list[dict[str, Any]] | None = None,
    evidence_mode: str = "before_after",
    max_gps_distance_m: float = DEFAULT_MAX_GPS_DISTANCE_M,
    min_sharpness: float = DEFAULT_MIN_SHARPNESS,
) -> VerificationReport:
    """Compare an officer's after-photo against before-photo, pin, time, and archive.

    Missing EXIF or blurry images produce `uncertain` (request more evidence),
    NOT an accusation of cheating.
    """
    report = VerificationReport()
    created_dt = _as_utc(complaint_created)

    # 1. Visual clarity check.
    if after.sharpness < min_sharpness:
        report.uncertain.append(
            f"After photo appears blurry or low-detail (sharpness {after.sharpness:.1f}); "
            "request a clearer photograph."
        )
    else:
        report.matched.append(
            f"After photo is clear enough for inspection ({after.width}x{after.height})."
        )

    if before:
        if before.sharpness < min_sharpness:
            report.uncertain.append("Before photo lacks detail. Ask for a clearer starting view.")
        if not before.exif_time:
            report.uncertain.append(
                "Before photo has no capture time. Confirm the sequence manually."
            )
        if before.exif_lat is not None and before.exif_lng is not None:
            if (
                incident_pin
                and _haversine_m(before.exif_lat, before.exif_lng, *incident_pin)
                > max_gps_distance_m
            ):
                report.suspicious.append("Before photo is away from the confirmed location.")
            if (
                after.exif_lat is not None
                and after.exif_lng is not None
                and _haversine_m(before.exif_lat, before.exif_lng, after.exif_lat, after.exif_lng)
                > max_gps_distance_m
            ):
                report.suspicious.append(
                    "Before and after photos appear to show different locations."
                )

    # 2. Before vs after photo comparison.
    if before is None:
        report.uncertain.append(
            "Before photo details are unavailable. Compare the original complaint with the site."
        )
    elif before is not None:
        if after.sha256 == before.sha256:
            report.suspicious.append("After photo is byte-for-byte identical to the before photo.")
        else:
            full_dist = hamming_distance(after.dhash, before.dhash)
            crop_hit, crop_dist, crop_label = _crop_similarity_hit(after, asdict(before))
            if full_dist <= DHASH_EXACT_OR_RECOMPRESSED_MAX:
                report.suspicious.append(
                    "After photo is nearly identical to the before photo "
                    f"(perceptual distance {full_dist})."
                )
            elif crop_hit:
                report.suspicious.append(
                    "After photo may be a cropped copy of the before photo "
                    f"({crop_label}, distance {crop_dist})."
                )
            else:
                regions = {
                    k: hamming_distance(h, before.crop_hashes[k])
                    for k, h in after.crop_hashes.items()
                    if k in before.crop_hashes
                }
                region = (
                    max(regions, key=regions.get).replace("_", " ") if regions else "full frame"
                )
                report.matched.append(
                    f"Light and dark patterns changed in {full_dist} of 64 comparisons. "
                    f"The strongest change appears in the {region} region. "
                    "Check the reported defect against both views. Lighting or angle can also change the pattern."
                )

    # 3. Archive reuse check across other cases.
    for item in archive or ():
        ref_id = item.get("tracking_id") or item.get("attachment_id")
        source = f"case {ref_id}" if ref_id else "an earlier submission"
        if item.get("sha256") and item["sha256"] == after.sha256:
            report.suspicious.append(f"The same file appears in {source}.")
            break
        other_hash = str(item.get("dhash") or "")
        if (
            other_hash
            and hamming_distance(after.dhash, other_hash) <= DHASH_EXACT_OR_RECOMPRESSED_MAX
        ):
            report.suspicious.append(f"The photo visually matches an image from {source}.")
            break
        crop_hit, crop_dist, crop_label = _crop_similarity_hit(after, item)
        if crop_hit:
            report.suspicious.append(
                f"Photo may be a cropped copy of an image from {source} "
                f"({crop_label}, distance {crop_dist})."
            )
            break

    # 4. EXIF timestamp check (missing => uncertain, NOT cheating).
    after_dt = _as_utc(after.exif_time)
    before_dt = _as_utc(before.exif_time) if before else None
    if after_dt and before_dt and after_dt < before_dt:
        report.suspicious.append("After photo predates the before photo.")
    if (
        checked_at is not None
        and after_dt is not None
        and after_dt > checked_at + timedelta(minutes=DEFAULT_TIME_SKEW_MINUTES)
    ):
        report.uncertain.append("Capture time is in the future. Check the camera clock.")
    elif after_dt is None:
        report.uncertain.append(
            "EXIF capture timestamp is missing; ask for corroborating evidence "
            "(does not prove wrongdoing)."
        )
    elif created_dt is not None:
        skew_s = DEFAULT_TIME_SKEW_MINUTES * 60
        if after_dt.timestamp() + skew_s < created_dt.timestamp():
            report.suspicious.append("Photo capture timestamp precedes complaint submission time.")
        else:
            report.matched.append(
                "Capture time is consistent with complaint submission within the camera clock tolerance."
            )

    # 5. EXIF GPS distance check (missing => uncertain, NOT cheating).
    if after.exif_lat is None or after.exif_lng is None:
        report.uncertain.append(
            "EXIF GPS location is missing; verify site location manually "
            "(does not prove wrongdoing)."
        )
    elif incident_pin is not None:
        dist = _haversine_m(after.exif_lat, after.exif_lng, incident_pin[0], incident_pin[1])
        report.gps_distance_m = round(dist, 1)
        if dist > max_gps_distance_m:
            report.suspicious.append(
                f"Photo GPS location is {round(dist)} m from the confirmed incident pin "
                f"(limit {int(max_gps_distance_m)} m)."
            )
        else:
            report.matched.append(
                f"Photo GPS location is within {round(dist)} m of the confirmed incident pin."
            )
    else:
        report.uncertain.append("Complaint has no confirmed map pin to compare photo GPS against.")

    # Always require human confirmation; flag explicitly when suspicious or uncertain.
    report.needs_human_review = bool(report.suspicious or report.uncertain)
    if report.suspicious:
        report.summary = (
            f"Human review required: {len(report.suspicious)} suspicious signal(s) and "
            f"{len(report.uncertain)} uncertain item(s) detected. Supporting evidence only."
        )
    elif report.uncertain:
        report.summary = (
            f"Additional evidence recommended: {len(report.uncertain)} uncertain item(s). "
            "Missing metadata or unclear images do not prove wrongdoing."
        )
    else:
        report.summary = (
            "Plausible repair evidence: all automated checks matched. "
            "Human/citizen confirmation is still required to confirm the repair."
        )
    report.details = {
        "evidence_mode": evidence_mode,
        "exif_note": (
            "EXIF metadata can be edited and is treated as supporting evidence, not proof."
        ),
        "gps_distance_m": report.gps_distance_m,
    }
    return report


def sanitize_for_citizen(payload: dict[str, Any]) -> dict[str, Any]:
    """Recursively strip staff-only EXIF metadata before returning or exporting."""
    blocked = {"exif_lat", "exif_lng", "exif_time", "gps_distance_m"}

    def _clean(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: _clean(v) for k, v in value.items() if k not in blocked}
        if isinstance(value, list):
            return [_clean(item) for item in value]
        return value

    return _clean(payload)
