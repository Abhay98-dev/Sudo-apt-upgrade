"""Unit & regression tests for Person C: Ext 06, Ext 04, Ext 03, and B11."""

from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from PIL.TiffImagePlugin import IFDRational

from app.modules.evidence_verify import (
    EXIF_SUBTAG_EXIF,
    EXIF_TAG_DATETIME_ORIGINAL,
    EXIF_TAG_GPS_IFD,
    _dms_to_decimal,
    _parse_exif_datetime,
    extract_image_evidence,
    sanitize_for_citizen,
    verify_resolution_evidence,
)
from app.modules.hotspots import HotspotConfig, analyze_hotspots, haversine_m
from app.modules.tasks import (
    LinkedTask,
    TransferRecord,
    burst_pipe_template,
    complete_task,
    has_open_required_tasks,
    reassign_escalated,
    record_progress,
    start_task,
    transfer_task,
    validate_task_dag,
)


def _textured_image(seed: int, size: tuple[int, int] = (240, 180)) -> Image.Image:
    """Create a sharp, deterministic synthetic image with distinct visual regions."""
    img = Image.new("RGB", size, ((seed * 37) % 200, (seed * 73) % 200, (seed * 19) % 200))
    draw = ImageDraw.Draw(img)
    for i in range(0, size[0], 24):
        color = ((i * 5 + seed * 41) % 255, (i * 11 + seed * 29) % 255, (i * 17 + seed * 13) % 255)
        draw.rectangle([i, (i + seed * 13) % (size[1] - 30), i + 18, size[1] - 10], fill=color)
    for j in range(12, size[1], 36):
        draw.line([0, j, size[0], (j * 2 + seed * 7) % size[1]], fill=(250, 240, 220), width=3)
    draw.ellipse(
        [20 + (seed % 5) * 18, 25, 95 + (seed % 5) * 18, 100], outline=(10, 10, 10), width=4
    )
    return img


def _jpeg_bytes(
    img: Image.Image,
    *,
    exif_time: str | None = None,
    gps: tuple[float, float] | None = None,
    quality: int = 92,
) -> bytes:
    buf = BytesIO()
    exif = Image.Exif()
    if exif_time:
        exif.get_ifd(EXIF_SUBTAG_EXIF)[EXIF_TAG_DATETIME_ORIGINAL] = exif_time
    if gps is not None:
        lat, lng = gps
        lat_ref = "N" if lat >= 0 else "S"
        lng_ref = "E" if lng >= 0 else "W"

        def _dms(val: float) -> tuple[IFDRational, IFDRational, IFDRational]:
            v = abs(val)
            d = int(v)
            m = int((v - d) * 60)
            s = round(((v - d) * 60 - m) * 60 * 100)
            return (IFDRational(d, 1), IFDRational(m, 1), IFDRational(s, 100))

        gps_ifd = exif.get_ifd(EXIF_TAG_GPS_IFD)
        gps_ifd[1] = lat_ref
        gps_ifd[2] = _dms(lat)
        gps_ifd[3] = lng_ref
        gps_ifd[4] = _dms(lng)
    kwargs = {"format": "JPEG", "quality": quality}
    if exif_time or gps is not None:
        kwargs["exif"] = exif.tobytes()
    img.save(buf, **kwargs)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Extension 06: Recurring hotspots vs duplicate reports
# ---------------------------------------------------------------------------


def test_ext06_separates_one_leak_duplicates_from_recurring_leaks():
    now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
    records = [
        # Three reports of ONE leak in Ardhapur (same incident_id) -> duplicate only.
        {
            "tracking_id": "GRV-DUP-1",
            "category": "C003",
            "status": "ASSIGNED",
            "created": now - timedelta(days=2),
            "incident_id": "inc-dup-1",
            "latitude": 19.2850,
            "longitude": 77.3810,
            "taluka": "Ardhapur",
        },
        {
            "tracking_id": "GRV-DUP-2",
            "category": "C003",
            "status": "ASSIGNED",
            "created": now - timedelta(days=1),
            "incident_id": "inc-dup-1",
            "latitude": 19.2851,
            "longitude": 77.3811,
            "taluka": "Ardhapur",
        },
        {
            "tracking_id": "GRV-DUP-3",
            "category": "C003",
            "status": "IN_PROGRESS",
            "created": now - timedelta(hours=12),
            "incident_id": "inc-dup-1",
            "latitude": 19.2849,
            "longitude": 77.3809,
            "taluka": "Ardhapur",
        },
        # Three SEPARATE incidents months apart in Nanded within 200 m -> recurring hotspot!
        {
            "tracking_id": "GRV-REC-1",
            "category": "C003",
            "status": "CLOSED",
            "created": now - timedelta(days=210),
            "resolved": now - timedelta(days=207),
            "incident_id": "inc-rec-1",
            "latitude": 19.1383,
            "longitude": 77.3210,
            "taluka": "Nanded",
        },
        {
            "tracking_id": "GRV-REC-2",
            "category": "C001",
            "status": "CLOSED",
            "created": now - timedelta(days=120),
            "resolved": now - timedelta(days=116),
            "incident_id": "inc-rec-2",
            "latitude": 19.1386,
            "longitude": 77.3212,
            "taluka": "Nanded",
        },
        {
            "tracking_id": "GRV-REC-3",
            "category": "C003",
            "status": "ASSIGNED",
            "created": now - timedelta(days=10),
            "incident_id": "inc-rec-3",
            "latitude": 19.1384,
            "longitude": 77.3211,
            "taluka": "Nanded",
        },
        # Protected case must NEVER enter hotspot output.
        {
            "tracking_id": "GRV-PRIV-1",
            "category": "C017",
            "status": "CLOSED",
            "created": now - timedelta(days=90),
            "resolved": now - timedelta(days=89),
            "incident_id": "inc-priv",
            "latitude": 19.1384,
            "longitude": 77.3211,
            "taluka": "Nanded",
            "restricted": True,
        },
    ]

    result = analyze_hotspots(records, now=now, config=HotspotConfig(radius_m=200, window_days=365))

    assert result["summary"]["duplicate_group_count"] == 1
    dup = result["duplicate_groups"][0]
    assert dup["tracking_ids"] == ["GRV-DUP-1", "GRV-DUP-2", "GRV-DUP-3"]
    assert dup["classification"] == "duplicate_reports_of_one_incident"

    assert result["summary"]["recurring_hotspot_count"] == 1
    hs = result["recurring_hotspots"][0]
    assert hs["distinct_incidents"] == 3
    assert hs["repaired_then_recurred"] == 1
    assert hs["categories"] == ["C001", "C003"]
    assert "underground water main" in hs["root_cause_hypothesis"].lower()
    assert "uncertainty" in hs["uncertainty_note"].lower()
    assert hs["inspection_proposal"]["action"] == "PREVENTIVE_INSPECTION"
    cited_ids = [tid for c in hs["cited_cases"] for tid in c["tracking_ids"]]
    assert cited_ids == ["GRV-REC-1", "GRV-REC-2", "GRV-REC-3"]
    assert "GRV-PRIV-1" not in cited_ids
    # Broad rounded coordinates only (3 decimal places).
    assert hs["broad_location"]["latitude"] == round(hs["broad_location"]["latitude"], 3)
    assert haversine_m(19.1383, 77.3210, 19.1386, 77.3212) < 50


def test_ext06_rejects_unrepaired_mixed_category_and_chaining():
    now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
    cfg = HotspotConfig(radius_m=200, window_days=365)

    # 1. Two unrepaired potholes 60 days apart -> NOT recurring.
    unrepaired = [
        {
            "tracking_id": "U-1",
            "category": "C001",
            "status": "ASSIGNED",
            "created": now - timedelta(days=90),
            "incident_id": "iu-1",
            "latitude": 19.1383,
            "longitude": 77.3210,
        },
        {
            "tracking_id": "U-2",
            "category": "C001",
            "status": "ASSIGNED",
            "created": now - timedelta(days=30),
            "incident_id": "iu-2",
            "latitude": 19.1384,
            "longitude": 77.3211,
        },
    ]
    assert (
        analyze_hotspots(unrepaired, now=now, config=cfg)["summary"]["recurring_hotspot_count"] == 0
    )

    # 2. Repaired pothole followed by a streetlight fault -> NOT a same-category repeat.
    mixed = [
        {
            "tracking_id": "M-1",
            "category": "C001",
            "status": "CLOSED",
            "created": now - timedelta(days=90),
            "resolved": now - timedelta(days=85),
            "incident_id": "im-1",
            "latitude": 19.1383,
            "longitude": 77.3210,
        },
        {
            "tracking_id": "M-2",
            "category": "C009",
            "status": "ASSIGNED",
            "created": now - timedelta(days=20),
            "incident_id": "im-2",
            "latitude": 19.1384,
            "longitude": 77.3211,
        },
    ]
    assert analyze_hotspots(mixed, now=now, config=cfg)["summary"]["recurring_hotspot_count"] == 0

    # 3. 900 m chain of 180 m hops must NOT collapse into one "within 200 m" cluster.
    chain = [
        {
            "tracking_id": f"CH-{i}",
            "category": "C003",
            "status": "CLOSED" if i < 5 else "ASSIGNED",
            "created": now - timedelta(days=200 - i * 30),
            "resolved": now - timedelta(days=198 - i * 30) if i < 5 else None,
            "incident_id": f"ich-{i}",
            "latitude": 19.1383 + i * 0.0016,  # ~178 m apart
            "longitude": 77.3210,
        }
        for i in range(6)
    ]
    hs_list = analyze_hotspots(chain, now=now, config=cfg)["recurring_hotspots"]
    for hs in hs_list:
        assert hs["distinct_incidents"] <= 2


# ---------------------------------------------------------------------------
# Extension 04: Field photo verification & anti-spoofing
# ---------------------------------------------------------------------------


def test_ext04_plausible_repair_vs_reused_cropped_and_missing_exif():
    submitted = datetime(2026, 12, 28, 9, 0, tzinfo=UTC)
    pin = (19.1383, 77.3210)

    before_raw = _jpeg_bytes(_textured_image(1), exif_time="2026:12:28 08:55:00", gps=pin)
    after_ok_raw = _jpeg_bytes(
        _textured_image(9),
        exif_time="2026:12:29 10:30:00",
        gps=(19.1385, 77.3212),
    )

    before_ev = extract_image_evidence(before_raw)
    after_ok_ev = extract_image_evidence(after_ok_raw)

    ok_report = verify_resolution_evidence(
        after=after_ok_ev,
        before=before_ev,
        complaint_created=submitted,
        incident_pin=pin,
    )
    assert not ok_report.suspicious
    assert not ok_report.uncertain
    assert ok_report.needs_human_review is False
    assert ok_report.ai_confirms_repair is False  # Always human/citizen confirmed.
    assert any("within" in m.lower() for m in ok_report.matched)

    # Exact reuse of before photo -> suspicious.
    reused_report = verify_resolution_evidence(
        after=before_ev,
        before=before_ev,
        complaint_created=submitted,
        incident_pin=pin,
    )
    assert reused_report.needs_human_review is True
    assert any("identical" in s.lower() for s in reused_report.suspicious)

    # Cropped copy + far GPS -> suspicious.
    base_img = _textured_image(3, size=(300, 220))
    crop_img = base_img.crop((45, 33, 255, 187))  # Exact center 70% crop!
    base_ev = extract_image_evidence(
        _jpeg_bytes(base_img, exif_time="2026:12:28 11:00:00", gps=pin)
    )
    crop_ev = extract_image_evidence(
        _jpeg_bytes(crop_img, exif_time="2026:12:29 11:00:00", gps=(19.2000, 77.4000))
    )
    crop_report = verify_resolution_evidence(
        after=crop_ev,
        before=None,
        archive=[{"tracking_id": "GRV-OLD-7", **base_ev.to_staff_dict()}],
        complaint_created=submitted,
        incident_pin=pin,
        evidence_mode="officer_note",
    )
    assert crop_report.needs_human_review is True
    assert any("cropped" in s.lower() or "matches" in s.lower() for s in crop_report.suspicious)
    assert any("gps location" in s.lower() for s in crop_report.suspicious)

    # Missing EXIF + blurry solid image -> uncertain, NOT suspicious/cheating!
    blurry_raw = _jpeg_bytes(Image.new("RGB", (200, 150), (120, 120, 120)))
    blurry_ev = extract_image_evidence(blurry_raw)
    uncertain_report = verify_resolution_evidence(
        after=blurry_ev,
        before=before_ev,
        complaint_created=submitted,
        incident_pin=pin,
    )
    assert not uncertain_report.suspicious
    assert len(uncertain_report.uncertain) >= 3
    assert uncertain_report.needs_human_review is True

    # Citizen-safe sanitizer recursively strips staff-only EXIF metadata.
    clean = sanitize_for_citizen(after_ok_ev.to_staff_dict())
    assert "exif_lat" not in clean and "exif_lng" not in clean and "exif_time" not in clean
    clean_report = sanitize_for_citizen(ok_report.to_staff_dict())
    assert "gps_distance_m" not in clean_report
    assert "gps_distance_m" not in clean_report["details"]

    # Naive EXIF camera time is interpreted as IST (+05:30), catching 4h-stale photos.
    complaint_14_ist = datetime(2026, 12, 29, 8, 30, tzinfo=UTC)  # 14:00 IST
    stale_10_ist_ev = extract_image_evidence(
        _jpeg_bytes(_textured_image(11), exif_time="2026:12:29 10:00:00", gps=pin)
    )
    stale_report = verify_resolution_evidence(
        after=stale_10_ist_ev,
        before=None,
        complaint_created=complaint_14_ist,
        incident_pin=pin,
        evidence_mode="officer_note",
    )
    assert any("precedes" in s.lower() for s in stale_report.suspicious)

    # Declared MIME mismatch is rejected before heavy hashing work.
    with pytest.raises(ValueError, match="Invalid image"):
        extract_image_evidence(after_ok_raw, expected_mime="image/png")

    # Malformed GPS / extreme EXIF dates never crash -> treated as missing (None).
    assert _dms_to_decimal("abc", "N") is None
    assert _dms_to_decimal((1, 2, 3), 123) is None  # type: ignore[arg-type]
    assert _dms_to_decimal((IFDRational(1, 0), IFDRational(0, 1), IFDRational(0, 1)), "N") is None
    assert _dms_to_decimal((float("nan"), 0, 0), "N") is None
    assert _parse_exif_datetime("0001:01:01 00:00:00+05:30") is None
    assert _parse_exif_datetime("9999:12:31 23:59:59-05:30") is None

    # Oversized dimensions (>12 MP) rejected BEFORE pixel decode (prevents memory bombs).
    bomb = BytesIO()
    Image.new("RGB", (4000, 3500), (0, 0, 0)).save(bomb, format="PNG")
    with pytest.raises(ValueError, match="Invalid image"):
        extract_image_evidence(bomb.getvalue(), expected_mime="image/png")


# ---------------------------------------------------------------------------
# Extension 03: Linked department tasks, dependencies & A -> B -> A loop stop
# ---------------------------------------------------------------------------


def test_ext03_burst_pipe_dag_blocks_road_until_water_done():
    tasks = burst_pipe_template(
        "gid-1",
        water_owner="water-1",
        electricity_owner="elec-1",
        road_owner="road-1",
    )
    by_id = {t.id: t for t in tasks}
    assert by_id["task-water"].status == "READY"
    assert by_id["task-electricity"].status == "READY"
    assert by_id["task-road"].status == "BLOCKED"
    assert has_open_required_tasks(tasks) is True

    # Road repair cannot start while pipe repair is unfinished.
    with pytest.raises(ValueError, match="BLOCKED"):
        start_task(tasks, "task-road")

    # Electricity inspects in parallel with Water.
    start_task(tasks, "task-electricity")
    start_task(tasks, "task-water")
    unlocked = complete_task(tasks, "task-water")
    assert unlocked == ["task-road"]
    assert has_open_required_tasks(tasks) is True

    complete_task(tasks, "task-electricity")
    assert has_open_required_tasks(tasks) is True  # Road still open!

    start_task(tasks, "task-road")
    complete_task(tasks, "task-road")
    assert has_open_required_tasks(tasks) is False


def test_ext03_loop_stop_and_cycle_validation():
    task = LinkedTask(id="t1", gid="gid-2", title="Check valve", department="D002", owner="u-a")
    history: list[TransferRecord] = []

    stopped, _ = transfer_task(
        task,
        history,
        to_dept="D001",
        to_owner="u-b",
        reason="Road crew needed",
        senior_officer="senior-1",
    )
    assert stopped is False
    assert task.department == "D001"

    # Intra-department reassignment after A -> B is NOT a loop!
    intra_task = LinkedTask(id="ti", gid="gid-i", title="Leak", department="D002", owner="u-a")
    intra_hist: list[TransferRecord] = []
    assert (
        transfer_task(
            intra_task,
            intra_hist,
            to_dept="D001",
            to_owner="u-b1",
            reason="Send to D001",
            senior_officer="senior-1",
        )[0]
        is False
    )
    assert (
        transfer_task(
            intra_task,
            intra_hist,
            to_dept="D001",
            to_owner="u-b2",
            reason="Reassign inside D001",
            senior_officer="senior-1",
        )[0]
        is False
    )
    assert intra_task.department == "D001"
    assert intra_task.owner == "u-b2"

    # Unchanged A -> B -> A ping-pong triggers loop stop and assigns senior officer.
    stopped, rec = transfer_task(
        task,
        history,
        to_dept="D002",
        to_owner="u-a",
        reason="Not our scope",
        senior_officer="senior-1",
    )
    assert stopped is True
    assert task.status == "ESCALATED"
    assert task.owner == "senior-1"
    assert rec.to_owner == "senior-1"
    assert len(history) == 2

    # Senior officer can start & complete an ESCALATED task (no deadlock!).
    start_task([task], task.id)
    assert task.status == "IN_PROGRESS"
    complete_task([task], task.id)
    assert task.status == "DONE"
    assert has_open_required_tasks([task]) is False

    # Senior officer can also explicitly reassign an ESCALATED task.
    esc2 = LinkedTask(
        id="t-esc2",
        gid="gid-e2",
        title="Valve",
        department="D001",
        owner="senior-1",
        status="ESCALATED",
        escalated_to="senior-1",
    )
    reassign_escalated(esc2, [], to_dept="D002", to_owner="u-lead", reason="Senior directive")
    assert esc2.status == "READY"
    assert esc2.owner == "u-lead"

    # No-op self-transfer is rejected without inflating transfer_count.
    with pytest.raises(ValueError, match="already assigned"):
        transfer_task(
            LinkedTask(id="t-noop", gid="g", title="Valve", department="D002", owner="u-a"),
            [],
            to_dept="D002",
            to_owner="u-a",
            reason="No change",
            senior_officer="s1",
        )

    # Making progress resets loop guard for legitimate future hand-off.
    task2 = LinkedTask(id="t2", gid="gid-3", title="Pipe + road", department="D002", owner="u-a")
    hist2: list[TransferRecord] = []
    loop1, _ = transfer_task(
        task2, hist2, to_dept="D001", to_owner="u-b", reason="Step 1", senior_officer="s1"
    )
    assert loop1 is False
    record_progress([task2], "t2")
    loop2, _ = transfer_task(
        task2, hist2, to_dept="D002", to_owner="u-a", reason="Follow-up", senior_officer="s1"
    )
    assert loop2 is False

    # Circular DAG rejected cleanly.
    with pytest.raises(ValueError, match="Circular"):
        validate_task_dag(
            [
                LinkedTask(id="a", gid="g", title="A", department="D001", depends_on=["b"]),
                LinkedTask(id="b", gid="g", title="B", department="D002", depends_on=["a"]),
            ]
        )


# ---------------------------------------------------------------------------
# Bug B11: terminal resume failure preserves UNDER_REVIEW + creates review row
# ---------------------------------------------------------------------------


def test_b11_jobs_finish_keeps_terminal_resume_in_review_queue():
    jobs_src = (Path(__file__).resolve().parents[1] / "app/workers/jobs.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(jobs_src)
    assert tree is not None
    assert "keep_in_review = bool(terminal and e[\"kind\"] == \"resume\")" in jobs_src
    assert "insert into human_reviews(org,gid,case_version,proposal,reason,evidence)" in jobs_src
    assert "on conflict do nothing" in jobs_src
