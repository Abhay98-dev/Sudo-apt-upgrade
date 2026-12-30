"""The portal asks this check before it keeps an unfinished report on a device."""

import pytest
from test_agents import master  # noqa: F401

from app.core.database import db

ORDINARY = {"text": "No water supply near the market since Monday", "category": "C004"}


def screen(client, **changes):
    return client.post("/api/v1/drafts/screen", json=ORDINARY | changes)


def test_ordinary_report_may_be_saved(master):  # noqa: F811
    for changes in [
        {},
        {"category": None, "text": "Irregular water supply"},
        {"details": "Tap 4\nBehind the bus stand"},
        # The citizen's own name in an ordinary report is not a request for privacy.
        {"text": "My name is Asha Patil and the tap is dry"},
    ]:
        r = screen(master(), **changes)
        assert (r.status_code, r.json()) == (200, {"private": False, "unsure": False}), changes


def test_unknown_service_is_not_called_safe(master):  # noqa: F811
    r = screen(master(), text="My husband hits me every night", category=None)
    assert (r.status_code, r.json()) == (200, {"private": False, "unsure": True})


@pytest.mark.parametrize(
    "changes",
    [
        {"sensitive": True},
        {"text": "My child was beaten by the watchman"},
        {"text": "माझा छळ होत आहे, मदत करा"},
        {"details": "Next to the HARASSMENT complaint office"},
    ],
)
def test_private_report_is_never_saved(master, changes):  # noqa: F811
    r = screen(master(), **changes)
    assert (r.status_code, r.json()) == (200, {"private": True, "unsure": False})


def test_protected_category_is_private(master):  # noqa: F811
    c = master()
    protected = [x["code"] for x in c.get("/api/v1/catalog").json() if x["protected"]]
    assert protected
    assert all(screen(c, category=code).json()["private"] for code in protected)


def test_check_is_for_citizens_and_stores_nothing(master):  # noqa: F811
    assert screen(master("reviewer")).status_code == 403
    assert screen(master(), category="C999").status_code == 422
    assert screen(master()).status_code == 200
    with db.begin() as s:
        for table in ["drafts", "grievances", "ai_runs"]:
            assert s.one(f"select count(*) n from {table}")["n"] == 0
