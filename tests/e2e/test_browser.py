"""Run from backend with PYTHONPATH=.:tests and CIVIC_TEST=1."""

import os
import subprocess
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright
from test_security import issuer

from app.core.database import db, settings
from app.main import app
from app.seed import demo_id, seed
from app.workers.jobs import deliver


def test_browser(monkeypatch):
    assert os.getenv("CIVIC_TEST") == "1" and settings.database_url.split("?")[0].endswith(
        "/civic_test"
    )
    monkeypatch.setattr(settings, "ai_enabled", False)
    with db.begin() as s:
        s.run("truncate civic.organizations cascade")
        seed(s, settings.org_id, True)
    token = issuer(monkeypatch)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=18111, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    web = Path("../frontend").resolve()
    process = subprocess.Popen(
        [web / "node_modules/.bin/vite", "--host", "127.0.0.1", "--port", "15173", "--strictPort"],
        cwd=web,
        env={
            **os.environ,
            "VITE_API_URL": "http://127.0.0.1:18111",
            "VITE_SUPABASE_URL": settings.supabase_url,
            "VITE_SUPABASE_PUBLIC_KEY": "fixture",
        },
    )
    try:
        for _ in range(60):
            try:
                if httpx.get("http://127.0.0.1:15173").is_success:
                    break
            except httpx.ConnectError:
                time.sleep(0.2)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)

            def login(role):
                page = browser.new_page(viewport={"width": 1320, "height": 840})

                def sign_in(route):
                    route.fulfill(
                        json={
                            "access_token": token(role),
                            "expires_in": 3600,
                            "token_type": "bearer",
                            "refresh_token": "fixture",
                            "user": {"id": str(demo_id(role)), "email": role + "@example.invalid"},
                        }
                    )

                page.route("https://fixture.invalid/auth/v1/**", sign_in)
                page.route("https://tile.openstreetmap.org/**", lambda r: r.abort())
                page.on("pageerror", lambda err: print(str(err)[:150]))
                page.goto("http://127.0.0.1:15173")
                page.get_by_role("button", name="Sign in").wait_for()
                if role == "citizen":
                    page.screenshot(path="/tmp/civic-home.png")
                page.locator("[name=email]").fill(role + "@example.invalid")
                page.locator("[name=password]").fill("synthetic-fixture")
                page.get_by_role("button", name="Sign in").click()
                page.get_by_text("Sign out").wait_for(timeout=12000)
                return page

            citizen = login("citizen")
            citizen.get_by_text("New report").first.click()
            citizen.get_by_role("textbox").first.fill("प्रवेशद्वाराजवळ मोठा खड्डा आहे")
            citizen.get_by_text("Add location").click()
            citizen.get_by_text("Use my location").click()
            citizen.get_by_text("Confirm pin").click()
            citizen.get_by_text("Submit report").click()
            expect(citizen.get_by_text("Report registered")).to_be_visible()
            review = login("reviewer")
            review.get_by_text("GRV-", exact=False).first.click()
            review.get_by_label("Category").select_option("ROADS")
            review.get_by_label("Officer").select_option(str(demo_id("ROADS")))
            review.get_by_role("button", name="assign", exact=True).click()
            expect(review.get_by_text("assigned", exact=True).first).to_be_visible()
            officer = login("ROADS")
            officer.get_by_text("GRV-", exact=False).first.click()
            officer.get_by_role("button", name="start", exact=True).click()
            officer.get_by_role("button", name="resolve", exact=True).wait_for()
            officer.locator("textarea").fill("Surface patched")
            officer.get_by_role("button", name="resolve", exact=True).click()
            expect(officer.get_by_text("resolved", exact=True).first).to_be_visible()
            citizen.reload()
            expect(citizen.get_by_text("Surface patched")).to_be_visible()
            with db() as s:
                for e in s.rows("select id from outbox_events where kind='notify'"):
                    deliver(str(e["id"]))
            citizen.get_by_text("Notifications").first.click()
            expect(citizen.get_by_role("heading", name="Notifications")).to_be_visible()
            expect(citizen.get_by_role("button", name="resolved", exact=False).first).to_be_visible(
                timeout=14000
            )
            from test_graph import enable, run

            enable(monkeypatch)
            citizen.set_viewport_size({"width": 390, "height": 844})
            citizen.get_by_label("Language").select_option("hi")
            citizen.get_by_text("नई शिकायत").first.click()
            citizen.get_by_role("textbox").first.fill("सड़क पर गड्ढा और टूटा डामर")
            citizen.get_by_text("शिकायत दर्ज करें").click()
            expect(citizen.get_by_text("शिकायत दर्ज हुई")).to_be_visible()
            run("analyze")
            review.get_by_role("link", name="Reviews").click()
            review.get_by_text("GRV-", exact=False).first.click()
            review.get_by_placeholder("Decision reason (required)").fill("Category checked")
            with review.expect_response(lambda r: r.url.endswith("/decision")) as response:
                review.get_by_role("button", name="approve", exact=True).click()
            assert response.value.ok
            run("resume")
            citizen.reload()
            expect(citizen.get_by_text("सौंपी गई", exact=True).first).to_be_visible()
            browser.close()
    finally:
        process.terminate()
        process.wait(5)
        server.should_exit = True
        thread.join(5)
