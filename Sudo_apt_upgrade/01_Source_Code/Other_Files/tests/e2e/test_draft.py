"""An unfinished or unsent report survives a lost connection and is registered once.

Run from backend with PYTHONPATH=.:tests and CIVIC_TEST=1.
"""

import os
import subprocess
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright
from test_security import issuer

from app.catalog import install, read
from app.core.database import db, settings
from app.main import app
from app.seed import demo_id, seed

PORTAL = "http://127.0.0.1:15173"
WAITING = "Your report is waiting for a connection."
SAVED = "Draft saved on this device for 7 days."
UNSURE = "Not saved on this device yet."
PRIVATE = "Private reports are not saved on this device."


@pytest.fixture
def portal(monkeypatch):
    """A signed-in citizen in a real browser, with the official catalogue installed."""
    assert os.getenv("CIVIC_TEST") == "1" and settings.database_url.split("?")[0].endswith(
        "/civic_test"
    )
    monkeypatch.setattr(settings, "ai_enabled", False)
    with db.begin() as s:
        s.run("truncate civic.organizations cascade")
        seed(s, settings.org_id, True)
        install(s, settings.org_id, read())
    token = issuer(monkeypatch)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=18111, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    web = Path("../frontend").resolve()
    process = subprocess.Popen(
        ["node", str(web / "node_modules/vite/bin/vite.js")]
        + ["--host", "127.0.0.1", "--port", "15173", "--strictPort"],
        cwd=web,
        env={
            **os.environ,
            "VITE_API_URL": "http://127.0.0.1:18111",
            "VITE_SUPABASE_URL": settings.supabase_url,
            "VITE_SUPABASE_PUBLIC_KEY": "fixture",
        },
    )
    session = {
        "access_token": token("other"),
        "expires_in": 3600,
        "token_type": "bearer",
        "refresh_token": "fixture",
        "user": {"id": str(demo_id("other")), "email": "other@example.invalid"},
    }
    try:
        for _ in range(100):
            try:
                if httpx.get(PORTAL).is_success:
                    break
            except httpx.TransportError:
                time.sleep(0.2)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 1320, "height": 840})
            page.route("https://fixture.invalid/auth/v1/**", lambda r: r.fulfill(json=session))
            page.route("https://tile.openstreetmap.org/**", lambda r: r.abort())
            page.goto(PORTAL)
            # The first check of a new server also loads the language rules.
            expect.set_options(timeout=20000)
            sign_in(page)
            yield page
            browser.close()
    finally:
        expect.set_options(timeout=5000)
        process.terminate()
        process.wait(5)
        server.should_exit = True
        thread.join(5)


def sign_in(page):
    page.locator("[name=email]").fill("other@example.invalid")
    page.locator("[name=password]").fill("synthetic-fixture")
    page.get_by_role("button", name="Sign in").click()
    page.get_by_text("Sign out").wait_for(timeout=20000)


def write(page, text, service="C004"):
    page.goto(PORTAL + "/new")
    page.get_by_role("textbox").first.fill(text)
    page.get_by_label("Service", exact=True).select_option(service)
    page.get_by_label("Taluka", exact=True).select_option("Nanded")


def review(page):
    page.get_by_role("button", name="Review draft").click()
    expect(page.get_by_role("button", name="Confirm and register")).to_be_enabled()


def device(page):
    """Everything the portal keeps in this browser, apart from the sign-in session."""
    return page.evaluate(
        """() => JSON.stringify(Object.entries({...localStorage, ...sessionStorage})
             .filter(([name]) => !name.startsWith('sb-')))"""
    )


def cases():
    with db.begin() as s:
        return s.rows("select id,tracking_id from grievances")


def lose_answer(page):
    """The server registers the report, but its answer never reaches the browser."""

    def handle(route):
        assert route.fetch().status == 201
        page.context.set_offline(True)
        route.abort("connectionfailed")

    page.route("**/confirm", handle, times=1)


def test_lost_answer_leaves_one_case(portal):
    page, text = portal, "No water supply near the market since Monday"
    write(page, text)
    expect(page.get_by_text(SAVED, exact=False)).to_be_visible()
    review(page)
    lose_answer(page)
    page.get_by_role("button", name="Confirm and register").click()
    expect(page.get_by_text(WAITING, exact=False)).to_contain_text("It is saved on this device")
    # The report may be registered already, so its words can no longer change.
    expect(page.get_by_role("textbox").first).to_be_disabled()
    (first,) = cases()
    page.context.set_offline(False)
    expect(page.get_by_text("Report registered")).to_be_visible()
    expect(page.get_by_text(first["tracking_id"], exact=False).first).to_be_visible()
    assert [x["id"] for x in cases()] == [first["id"]]
    assert "civic-draft" not in device(page)


@pytest.mark.parametrize("arrived", [True, False], ids=["answer-lost", "request-lost"])
def test_closed_page_sends_the_same_request(portal, arrived):
    page = portal
    write(page, "Street tap near the school has had no water for two days")
    expect(page.get_by_text(SAVED, exact=False)).to_be_visible()
    review(page)
    if arrived:
        lose_answer(page)
    else:
        page.route("**/confirm", lambda r: r.abort("connectionfailed"), times=1)
    page.get_by_role("button", name="Confirm and register").click()
    expect(page.get_by_text(WAITING, exact=False)).to_be_visible()
    assert len(cases()) == arrived
    # Close the page first, or it can resend by itself as soon as the network returns.
    page.goto("about:blank")
    page.context.set_offline(False)
    page.goto(PORTAL + "/new")
    expect(page.get_by_text("Report registered")).to_be_visible()
    assert len(cases()) == 1
    assert "civic-draft" not in device(page)


def test_private_report_retries_without_being_saved(portal):
    page, text = portal, "The watchman beat my child near the water tank"
    write(page, text)
    expect(page.get_by_text(PRIVATE)).to_be_visible()
    review(page)
    assert "watchman" not in device(page)
    lose_answer(page)
    page.get_by_role("button", name="Confirm and register").click()
    expect(page.get_by_text(WAITING, exact=False)).to_contain_text("not saved on this device")
    assert "watchman" not in device(page) and "civic-draft" not in device(page)
    page.context.set_offline(False)
    expect(page.get_by_text("Report registered")).to_be_visible()
    assert len(cases()) == 1


def test_saved_draft_is_removed_when_it_becomes_private(portal):
    page = portal
    write(page, "Water pipe is leaking beside the library")
    expect(page.get_by_text(SAVED, exact=False)).to_be_visible()
    assert "library" in device(page)
    page.get_by_label("Restricted handling").check()
    expect(page.get_by_text(PRIVATE)).to_be_visible()
    assert "library" not in device(page)


def test_draft_returns_and_can_be_cleared(portal):
    page, text = portal, "Water pipe is leaking beside the library"
    write(page, text)
    expect(page.get_by_text(SAVED, exact=False)).to_be_visible()
    page.reload()
    expect(page.get_by_role("textbox").first).to_have_value(text)
    expect(page.get_by_label("Service", exact=True)).to_have_value("C004")
    page.get_by_role("button", name="Clear draft").click()
    expect(page.get_by_role("textbox").first).to_have_value("")
    assert "civic-draft" not in device(page)
    # Signing out on a shared phone removes the draft too.
    write(page, text)
    expect(page.get_by_text(SAVED, exact=False)).to_be_visible()
    page.get_by_text("Sign out").click()
    page.get_by_role("button", name="Sign in").wait_for()
    assert "library" not in device(page)
    assert not cases()


def test_lost_review_is_asked_again(portal):
    page = portal
    write(page, "Water supply timing is wrong in our lane")
    page.route("**/drafts", lambda r: r.abort("connectionfailed"), times=1)
    page.get_by_role("button", name="Review draft").click()
    expect(page.get_by_text("The connection was lost.", exact=False)).to_be_visible()
    page.get_by_role("button", name="Send now").click()
    expect(page.get_by_role("button", name="Confirm and register")).to_be_enabled()
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_unknown_service_is_not_saved(portal):
    page = portal
    write(page, "My husband hits me every night", service="")
    expect(page.get_by_text(UNSURE, exact=False)).to_be_visible()
    assert "husband" not in device(page)
    page.get_by_label("Service", exact=True).select_option("C004")
    expect(page.get_by_text(SAVED, exact=False)).to_be_visible()


def test_unchecked_words_are_not_saved(portal):
    page = portal
    page.route("**/drafts/screen", lambda r: r.abort("connectionfailed"))
    write(page, "Water pipe is leaking beside the library")
    page.wait_for_timeout(2500)
    assert "library" not in device(page)
