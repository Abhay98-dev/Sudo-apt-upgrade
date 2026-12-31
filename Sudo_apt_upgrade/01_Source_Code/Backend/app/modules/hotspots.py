"""Extension 06: spatial-temporal recurring hotspot & root-cause analysis.

Separates duplicate reports of a single incident from genuinely recurring
incidents that return after earlier repairs. Pure logic stays DB-free so it
can run in unit tests, batch jobs, and FastAPI endpoints without LLM cost.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from math import asin, cos, floor, radians, sin, sqrt
from typing import Any

EARTH_RADIUS_M = 6_371_000.0
# A little under the true length, so a grid cell is never smaller than the radius.
METRES_PER_DEGREE = 111_000.0
DEFAULT_RADIUS_M = 200.0
DEFAULT_WINDOW_DAYS = 365
DEFAULT_MIN_GAP_DAYS = 7

# Cross-category pairs that commonly share a physical root cause.
CROSS_CATEGORY_ROOT_CAUSES: list[tuple[frozenset[str], str]] = [
    (
        frozenset({"C003", "C001"}),
        "Possible leaking or damaged underground water main weakening the road surface.",
    ),
    (
        frozenset({"C003", "C008"}),
        "Possible recurring pipe leak or drainage surcharge affecting the same corridor.",
    ),
    (
        frozenset({"C008", "C001"}),
        "Possible blocked drainage causing waterlogging and repeated road surface damage.",
    ),
    (
        frozenset({"C003", "C004"}),
        "Possible intermittent supply fault linked to recurring pipeline leakage.",
    ),
    (
        frozenset({"C009", "C010"}),
        "Possible recurring electrical feeder or pole wiring fault in this corridor.",
    ),
]


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in metres between two WGS84 points."""
    p1, p2 = radians(lat1), radians(lat2)
    dp = radians(lat2 - lat1)
    dl = radians(lon2 - lon1)
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * asin(min(1.0, sqrt(a)))


def _as_utc(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value)
    else:
        parsed = value
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _cells(lat: float, lon: float, radius_m: float) -> list[tuple[int, int]]:
    """Own grid cell first, then its neighbours, so a lookup avoids O(n^2) scans.

    Columns get narrower in degrees away from the equator. Each band therefore has its
    own column width, and a point is placed in every band by that band's width.
    """
    lat_step = max(radius_m / METRES_PER_DEGREE, 1e-6)
    band = floor(lat / lat_step)
    cells = []
    for row in (band, band - 1, band + 1):
        # The far edge of the neighbouring band is the narrowest place in reach.
        narrowest = max(cos(radians(min((abs(row) + 2) * lat_step, 90.0))), 0.1)
        column = floor(lon / (lat_step / narrowest))
        cells += [(row, column), (row, column - 1), (row, column + 1)]
    return cells


def _cluster_incidents(
    incidents: list[dict[str, Any]], radius_m: float
) -> list[list[dict[str, Any]]]:
    """Cluster incidents with complete-linkage diameter cap <= radius_m.

    Prevents single-linkage chaining (e.g. a 900 m line of 180 m hops being
    reported as "within 200 m").
    """
    if not incidents:
        return []
    ordered = sorted(incidents, key=lambda item: item["_created"])
    clusters: list[list[dict[str, Any]]] = []
    buckets: dict[tuple[int, int], list[int]] = defaultdict(list)

    for item in ordered:
        lat, lon = float(item["latitude"]), float(item["longitude"])
        cells = _cells(lat, lon, radius_m)
        candidate_clusters: set[int] = set()
        for cell in cells:
            candidate_clusters.update(buckets.get(cell, ()))

        placed_idx: int | None = None
        for cidx in sorted(candidate_clusters):
            members = clusters[cidx]
            if all(
                haversine_m(lat, lon, float(m["latitude"]), float(m["longitude"])) <= radius_m
                for m in members
            ):
                members.append(item)
                placed_idx = cidx
                break

        if placed_idx is None:
            placed_idx = len(clusters)
            clusters.append([item])
        buckets[cells[0]].append(placed_idx)

    return clusters


def _root_cause_hypothesis(categories: list[str], repaired_count: int) -> tuple[str, str]:
    cat_set = set(categories)
    for pair, explanation in CROSS_CATEGORY_ROOT_CAUSES:
        if pair.issubset(cat_set):
            return (
                explanation,
                (
                    "Moderate uncertainty: inferred from nearby category co-occurrence and "
                    "timing, not a physical engineering inspection. Verify underground assets "
                    "on site."
                ),
            )
    if len(cat_set) == 1:
        only = next(iter(cat_set))
        if repaired_count >= 1:
            return (
                (
                    f"Repeated {only} failures returned after earlier repair(s) at this "
                    "location; patch repairs may not be addressing the underlying asset condition."
                ),
                (
                    "Moderate uncertainty: repeated tickets indicate correlation in space and "
                    "time, not confirmed cause. Field inspection is required before capital work."
                ),
            )
        return (
            f"Multiple distinct {only} incidents occurred at different times in this area.",
            (
                "Higher uncertainty: previous repairs are not yet confirmed complete for every "
                "incident. Confirm work-order outcomes before classifying as chronic failure."
            ),
        )
    return (
        (
            "Multiple civic categories recurred in the same area over time; check for a shared "
            "local asset or contractor issue."
        ),
        (
            "Higher uncertainty: mixed categories can reflect coincidental proximity. "
            "Verify exact site assets during preventive inspection."
        ),
    )


@dataclass(frozen=True)
class HotspotConfig:
    radius_m: float = DEFAULT_RADIUS_M
    window_days: int = DEFAULT_WINDOW_DAYS
    min_gap_days: int = DEFAULT_MIN_GAP_DAYS
    min_incidents: int = 2
    min_duplicate_reports: int = 2


def analyze_hotspots(
    records: list[dict[str, Any]],
    *,
    now: datetime | None = None,
    config: HotspotConfig = HotspotConfig(),
) -> dict[str, Any]:
    """Separate duplicate reports of one incident from recurring hotspots.

    Each input record represents a non-restricted grievance with keys:
      tracking_id, category, status, created, resolved (optional),
      incident_id (optional), latitude, longitude, taluka (optional).
    """
    ref_now = _as_utc(now) or datetime.now(UTC)
    visible: list[dict[str, Any]] = []
    for row in records:
        if row.get("restricted") or row.get("identity_hidden"):
            continue
        if row.get("latitude") is None or row.get("longitude") is None:
            continue
        created = _as_utc(row.get("created"))
        if created is None:
            continue
        age_days = (ref_now - created).total_seconds() / 86_400.0
        if age_days < 0 or age_days > config.window_days:
            continue
        visible.append(
            {
                **row,
                "_created": created,
                "_resolved": _as_utc(row.get("resolved")),
            }
        )

    # 1. Group reports belonging to the same physical incident_id.
    by_incident: dict[str, list[dict[str, Any]]] = defaultdict(list)
    incident_summaries: list[dict[str, Any]] = []
    for row in visible:
        inc_id = str(row["incident_id"]) if row.get("incident_id") else f"solo:{row['tracking_id']}"
        by_incident[inc_id].append(row)

    duplicate_groups: list[dict[str, Any]] = []
    for inc_id, members in by_incident.items():
        members.sort(key=lambda r: r["_created"])
        categories = sorted({str(r["category"]) for r in members if r.get("category")})
        created_first = members[0]["_created"]
        created_last = members[-1]["_created"]
        resolved_times = [r["_resolved"] for r in members if r["_resolved"] is not None]
        is_repaired = all(
            str(r.get("status", "")).upper() in ("RESOLVED", "CLOSED")
            and r["_resolved"] is not None
            and r["_created"] <= r["_resolved"] <= ref_now
            for r in members
        )
        avg_lat = sum(float(r["latitude"]) for r in members) / len(members)
        avg_lon = sum(float(r["longitude"]) for r in members) / len(members)
        talukas = [str(r["taluka"]) for r in members if r.get("taluka")]
        summary = {
            "incident_id": inc_id if not inc_id.startswith("solo:") else None,
            "category": categories[0] if categories else None,
            "categories": categories,
            "report_count": len(members),
            "tracking_ids": [str(r["tracking_id"]) for r in members],
            "reports": [
                {
                    "tracking_id": str(r["tracking_id"]),
                    "created": r["_created"].isoformat(),
                    "latitude": round(float(r["latitude"]), 3),
                    "longitude": round(float(r["longitude"]), 3),
                    "taluka": r.get("taluka"),
                }
                for r in members
            ],
            "first_reported": created_first.isoformat(),
            "last_reported": created_last.isoformat(),
            "repaired": is_repaired,
            "resolved_at": max(resolved_times).isoformat() if resolved_times else None,
            "latitude": avg_lat,
            "longitude": avg_lon,
            "broad_location": {
                "latitude": round(avg_lat, 3),
                "longitude": round(avg_lon, 3),
                "taluka": Counter(talukas).most_common(1)[0][0] if talukas else None,
            },
            "_created": created_first,
            "_resolved": max(resolved_times) if resolved_times else None,
        }
        incident_summaries.append(summary)

        # Multiple reports tied to ONE incident => duplicate group, NOT recurring failure.
        if len(members) >= config.min_duplicate_reports and not inc_id.startswith("solo:"):
            duplicate_groups.append(
                {
                    "incident_id": inc_id,
                    "category": summary["category"],
                    "report_count": len(members),
                    "tracking_ids": summary["tracking_ids"],
                    "reports": summary["reports"],
                    "first_reported": summary["first_reported"],
                    "last_reported": summary["last_reported"],
                    "broad_location": summary["broad_location"],
                    "classification": "duplicate_reports_of_one_incident",
                    "reason": (
                        f"{len(members)} citizen reports are linked to one physical incident; "
                        "these are duplicate reports, not a recurring failure over time."
                    ),
                }
            )

    # 2. Cluster DISTINCT incidents spatially and detect recurrence over time.
    recurring_hotspots: list[dict[str, Any]] = []
    for cluster in _cluster_incidents(incident_summaries, config.radius_m):
        if len(cluster) < config.min_incidents:
            continue
        cluster.sort(key=lambda c: c["_created"])
        total_span_days = (
            cluster[-1]["_created"] - cluster[0]["_created"]
        ).total_seconds() / 86_400.0
        if total_span_days < config.min_gap_days:
            # Close in time without prior repair => likely concurrent reports, not recurrence.
            continue

        repaired_before_next = 0
        gaps_days: list[float] = []
        # Track the first completed repair per category so a repeat requires
        # an earlier repair followed by a later incident in the SAME category.
        earliest_repair: dict[str, datetime] = {}
        for prev, nxt in pairwise(cluster):
            gap = (nxt["_created"] - prev["_created"]).total_seconds() / 86_400.0
            gaps_days.append(round(gap, 1))
        for item in cluster:
            # The gap applies to the actual repair and recurrence, even when an
            # unrelated, older complaint makes the entire cluster span months.
            if any(
                cat in earliest_repair
                and item["_created"] > earliest_repair[cat]
                and (item["_created"] - earliest_repair[cat]).days >= config.min_gap_days
                for cat in item["categories"]
            ):
                repaired_before_next += 1
            if item["repaired"]:
                for cat in item["categories"]:
                    earliest_repair[cat] = min(
                        item["_resolved"], earliest_repair.get(cat, item["_resolved"])
                    )

        if repaired_before_next == 0:
            continue

        all_categories = sorted({c for item in cluster for c in item["categories"]})
        hypothesis, uncertainty = _root_cause_hypothesis(all_categories, repaired_before_next)
        avg_lat = sum(item["latitude"] for item in cluster) / len(cluster)
        avg_lon = sum(item["longitude"] for item in cluster) / len(cluster)
        talukas = [
            item["broad_location"]["taluka"] for item in cluster if item["broad_location"]["taluka"]
        ]
        cited_cases = [
            {
                "incident_id": item["incident_id"],
                "tracking_ids": item["tracking_ids"],
                "reports": item["reports"],
                "category": item["category"],
                "first_reported": item["first_reported"],
                "resolved_at": item["resolved_at"],
                "repaired": item["repaired"],
                "broad_location": item["broad_location"],
            }
            for item in cluster
        ]
        recurring_hotspots.append(
            {
                "classification": "recurring_hotspot",
                "distinct_incidents": len(cluster),
                "total_reports": sum(item["report_count"] for item in cluster),
                "categories": all_categories,
                "repaired_then_recurred": repaired_before_next,
                "span_days": round(total_span_days, 1),
                "gaps_days": gaps_days,
                "broad_location": {
                    "latitude": round(avg_lat, 3),
                    "longitude": round(avg_lon, 3),
                    "taluka": Counter(talukas).most_common(1)[0][0] if talukas else None,
                    "radius_m": config.radius_m,
                },
                "root_cause_hypothesis": hypothesis,
                "uncertainty_note": uncertainty,
                "cited_cases": cited_cases,
                "reason": (
                    f"{len(cluster)} distinct incidents occurred within {int(config.radius_m)} m "
                    f"over {round(total_span_days, 1)} days"
                    + (
                        f" ({repaired_before_next} recurred after earlier repair)."
                        if repaired_before_next
                        else "."
                    )
                ),
                "inspection_proposal": {
                    "status": "proposed_for_officer_review",
                    "action": "PREVENTIVE_INSPECTION",
                    "recommended_categories": all_categories,
                    "summary": (
                        "Schedule one root-cause site inspection covering "
                        f"{', '.join(all_categories)} near "
                        f"({round(avg_lat, 3)}, {round(avg_lon, 3)}) "
                        "before approving another patch repair."
                    ),
                },
            }
        )

    duplicate_groups.sort(key=lambda g: g["report_count"], reverse=True)
    recurring_hotspots.sort(
        key=lambda h: (h["repaired_then_recurred"], h["distinct_incidents"], h["span_days"]),
        reverse=True,
    )
    return {
        "window_days": config.window_days,
        "radius_m": config.radius_m,
        "min_gap_days": config.min_gap_days,
        "duplicate_groups": duplicate_groups,
        "recurring_hotspots": recurring_hotspots,
        "summary": {
            "duplicate_group_count": len(duplicate_groups),
            "recurring_hotspot_count": len(recurring_hotspots),
        },
    }
