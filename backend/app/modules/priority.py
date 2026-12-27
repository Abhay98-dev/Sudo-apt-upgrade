"""Use the same priority floor during recommendation and execution."""

LEVELS = ("LOW", "MEDIUM", "HIGH", "URGENT", "CRITICAL")


def floor(rule, intake, threshold):
    intake = intake or {}
    base = rule["default_priority"]
    if intake.get("urgency") or (intake.get("affected") or 0) >= threshold:
        return "CRITICAL" if base == "CRITICAL" else "URGENT"
    return base
