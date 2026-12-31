"""My data & privacy in a real browser: what is held, consent, download, and officer decisions.

Run from backend with PYTHONPATH=.:tests and CIVIC_TEST=1.
"""

import json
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

from app.core.database import db, settings
from app.main import app
from app.seed import demo_id, seed

PORTAL, API = "http://127.0.0.1:15173", "http://127.0.0.1:18111"
PAGE = "My data & privacy"
ERASE = "Delete my data that is not part of a registered report"
FIX = "Correct my data"
EMAIL = "Email updates about my reports"


@pytest.fixture
def desk(monkeypatch):
    """Returns (login, call): a signed-in browser page, or a plain API client, for any role."""
    assert os.getenv("CIVIC_TEST") == "1" and settings.database_url.split("?")[0].endswith(
        "/civic_test"
    )
    monkeypatch.setattr(settings, "ai_enabled", False)
    monkeypatch.setattr(settings, "smtp_host", "")
    with db.begin() as s:
        s.run("truncate civic.organizations cascade")
        seed(s, settings.org_id, True)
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
            "VITE_API_URL": API,
            "VITE_SUPABASE_URL": settings.supabase_url,
            "VITE_SUPABASE_PUBLIC_KEY": "fixture",
        },
    )
    clients = []

    def call(role):
        clients.append(
            httpx.Client(base_url=API, headers={"Authorization": "Bearer " + token(role)})
        )
        return clients[-1]

    try:
        for _ in range(100):
            try:
                if httpx.get(PORTAL).is_success:
                    break
            except httpx.TransportError:
                time.sleep(0.2)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)

            def login(role):
                page = browser.new_page(viewport={"width": 1320, "height": 840})
                session = {
                    "access_token": token(role),
                    "expires_in": 3600,
                    "token_type": "bearer",
                    "refresh_token": "fixture",
                    "user": {"id": str(demo_id(role)), "email": role + "@example.invalid"},
                }
                page.route("https://fixture.invalid/auth/v1/**", lambda r: r.fulfill(json=session))
                page.route("https://tile.openstreetmap.org/**", lambda r: r.abort())
                page.goto(PORTAL)
                page.locator("[name=email]").fill(role + "@example.invalid")
                page.locator("[name=password]").fill("synthetic-fixture")
                page.get_by_role("button", name="Sign in").click()
                page.get_by_text("Sign out").wait_for(timeout=20000)
                page.get_by_role("link", name=PAGE).click()
                return page

            # The first check of a new server also loads the language rules.
            expect.set_options(timeout=20000)
            yield login, call
            browser.close()
    finally:
        expect.set_options(timeout=5000)
        for c in clients:
            c.close()
        process.terminate()
        process.wait(5)
        server.should_exit = True
        thread.join(5)


def card(page, kind):
    """The card of one request: the citizen's own, or the one waiting on the officer's desk."""
    return page.locator("article.stack").filter(has_text=kind)


def test_citizen_sees_downloads_and_agrees(desk, monkeypatch):
    login, call = desk
    citizen = login("citizen")
    expect(citizen.get_by_role("heading", name=PAGE)).to_be_visible()
    expect(citizen.get_by_role("heading", name="Grievance Officer", exact=True)).to_be_visible()
    expect(citizen.get_by_text(settings.grievance_officer_name)).to_be_visible()
    expect(citizen.get_by_role("heading", name="What we hold about you")).to_be_visible()
    expect(citizen.get_by_text("No consent decisions recorded yet.")).to_be_visible()
    # No mail server: the page says so and offers no switch that would do nothing.
    expect(citizen.get_by_text("Email is not set up on this server")).to_be_visible()
    expect(citizen.get_by_label(EMAIL)).to_have_count(0)

    with citizen.expect_download() as got:
        citizen.get_by_role("button", name="Download my data").click()
    assert got.value.suggested_filename == "my-data.json"
    mine = json.loads(Path(got.value.path()).read_text(encoding="utf-8"))
    assert mine["account"]["id"] == str(demo_id("citizen"))
    assert mine["account"]["role"] == "citizen"
    assert mine["grievances"] == [] and mine["consent"] == []

    # With a mail server the switch appears. The record keeps the language the notice was read in.
    monkeypatch.setattr(settings, "smtp_host", "smtp.fixture.invalid")
    citizen.locator("label.locale select").select_option("mr")
    expect(citizen.get_by_role("heading", name="माझा डेटा आणि गोपनीयता")).to_be_visible()
    citizen.reload()
    box = citizen.get_by_label("माझ्या तक्रारींचे ईमेल अपडेट")
    expect(box).not_to_be_checked()
    box.click()
    expect(box).to_be_checked()
    expect(citizen.locator(".badge")).to_have_text(["संमती दिली"])
    expect(citizen.get_by_text("सूचनेची भाषा: मराठी")).to_be_visible()
    seen = call("citizen").get("/api/v1/privacy").json()
    assert seen["email"]["granted"] is True
    assert [(c["purpose"], c["granted"], c["language"], c["source"]) for c in seen["history"]] == [
        ("email_updates", True, "mr", "web")
    ]

    # Withdrawing is as easy as agreeing, and adds a row instead of rewriting the first one.
    citizen.locator("label.locale select").select_option("en")
    box = citizen.get_by_label(EMAIL)
    box.click()
    expect(box).not_to_be_checked()
    expect(citizen.locator(".badge")).to_have_text(["Withdrawn", "Agreed"])
    seen = call("citizen").get("/api/v1/privacy").json()
    assert [(c["granted"], c["language"]) for c in seen["history"]] == [(False, "en"), (True, "mr")]


def test_requests_reach_the_officer_and_come_back(desk):
    login, _ = desk
    citizen = login("citizen")
    send = citizen.get_by_role("button", name="Send request")

    citizen.get_by_label("Request type").select_option("correction")
    send.click()
    expect(citizen.get_by_role("alert")).to_have_text(
        "Say what should be corrected (at least five characters)."
    )
    citizen.get_by_label("What should be corrected?").fill("My taluka is recorded wrongly")
    send.click()
    expect(citizen.get_by_role("status")).to_have_text("Request sent.")
    expect(card(citizen, FIX)).to_contain_text("Waiting for the officer")
    expect(card(citizen, FIX)).to_contain_text("My taluka is recorded wrongly")

    # A second request of the same kind is refused in plain words while the first is open.
    citizen.get_by_label("What should be corrected?").fill("Please also fix my ward")
    send.click()
    expect(citizen.get_by_role("alert")).to_have_text("A request of this kind is already open")

    citizen.get_by_label("Request type").select_option("erasure")
    send.click()
    expect(citizen.get_by_role("status")).to_have_text("Request sent.")
    expect(citizen.locator("article.stack")).to_have_count(2)

    admin = login("admin")
    expect(admin.get_by_role("heading", name="Open privacy requests")).to_be_visible()
    expect(admin.locator("article.stack")).to_have_count(2)
    # Only a citizen can ask; the officer's page has the desk and no request form.
    expect(admin.get_by_role("button", name="Send request")).to_have_count(0)

    fix = card(admin, FIX)
    fix.get_by_role("button", name="Mark as done").click()
    expect(admin.get_by_role("alert")).to_have_text("Write a reply of at least three characters.")
    fix.get_by_label("Reply to the citizen (required)").fill("Taluka corrected to Ardhapur.")
    fix.get_by_role("button", name="Mark as done").click()
    expect(admin.get_by_role("status")).to_have_text("Decision saved.")
    expect(admin.locator("article.stack")).to_have_count(1)

    # Deleting cannot be undone, so the officer is asked once more before it runs.
    asked = []

    def agree(dialog):
        asked.append(dialog.message)
        dialog.accept()

    admin.once("dialog", agree)
    gone = card(admin, ERASE)
    gone.get_by_label("Reply to the citizen (required)").fill("Removed as you asked.")
    gone.get_by_role("button", name="Approve and delete").click()
    expect(admin.get_by_role("status")).to_have_text(
        "Decision saved. Removed 0 drafts and 0 voice-note texts."
    )
    expect(admin.get_by_text("No open requests.")).to_be_visible()
    assert len(asked) == 1 and "cannot be undone" in asked[0]

    citizen.reload()
    expect(card(citizen, FIX)).to_contain_text("Completed")
    expect(card(citizen, FIX)).to_contain_text("Taluka corrected to Ardhapur.")
    expect(card(citizen, ERASE)).to_contain_text("Completed")
    expect(card(citizen, ERASE)).to_contain_text("Removed as you asked.")
    expect(citizen.get_by_text("Waiting for the officer")).to_have_count(0)

    # Another citizen sees none of this.
    other = login("other")
    expect(other.get_by_role("heading", name="What we hold about you")).to_be_visible()
    expect(other.locator("article.stack")).to_have_count(0)
