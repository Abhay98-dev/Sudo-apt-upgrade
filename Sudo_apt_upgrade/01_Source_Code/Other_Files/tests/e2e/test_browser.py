"""Run from backend with PYTHONPATH=.:tests and CIVIC_TEST=1."""

import os
import re
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright
from test_field_checks import seed_hotspot_examples
from test_person_c import _jpeg_bytes, _textured_image
from test_security import issuer

from app.core.database import db, settings
from app.main import app
from app.modules import media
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
    # Local synthetic photo and private storage stand-in. Exercise the real upload and review API.
    image = _jpeg_bytes(_textured_image(1))
    file = {"name": "site.jpg", "mimeType": "image/jpeg", "buffer": image}
    monkeypatch.setattr(
        media,
        "storage",
        lambda *a, **kw: SimpleNamespace(json=lambda: {"signedURL": "/fixture.jpg"}),
    )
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
    try:
        for _ in range(60):
            try:
                if httpx.get("http://127.0.0.1:15173").is_success:
                    break
            except httpx.ConnectError:
                time.sleep(0.2)
        with sync_playwright() as p:
            browser = p.chromium.launch(
                channel="chrome",
                headless=True,
                args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
            )

            def capture(page, number):
                if os.getenv("DEMO_FRAMES"):
                    page.screenshot(path=str(Path(os.environ["DEMO_FRAMES"]) / f"{number}.png"))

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
                page.route(
                    "https://fixture.invalid/storage/v1/fixture.jpg",
                    lambda r: r.fulfill(content_type="image/jpeg", body=image),
                )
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
            uploads = []
            citizen.on(
                "request", lambda req: uploads.append(req.url) if "/uploads/" in req.url else None
            )
            citizen.get_by_text("Record voice", exact=True).click()
            citizen.get_by_text("Stop", exact=True).wait_for()
            citizen.wait_for_timeout(350)
            citizen.get_by_text("Stop", exact=True).click()
            expect(citizen.locator("audio")).to_be_visible()
            citizen.get_by_text("Remove recording").click()
            expect(citizen.locator("audio")).to_have_count(0)
            expect(citizen.get_by_text("Record voice")).to_be_enabled()
            assert not uploads
            capture(citizen, 1)
            with citizen.expect_response(
                lambda r: "/uploads/" in r.url and r.request.method == "PUT"
            ) as photo:
                citizen.locator('input[type="file"]').set_input_files(file)
            assert photo.value.ok
            citizen.get_by_text("Add location").click()
            citizen.evaluate("""() => {
               navigator.geolocation.watchPosition = (cb, fail, opts) => {
                 window.gpsOptions = opts;
                 window.fix = cb;
                 setTimeout(()=>cb({coords:{latitude:25.6,longitude:85.1,accuracy:15000}}),0);
                 return 42;
               };
               navigator.geolocation.clearWatch = () => {};
            }""")
            citizen.get_by_text("Use my location").click()
            expect(citizen.get_by_text("Approximate location", exact=False)).to_be_visible()
            expect(citizen.get_by_label("Confirm pin")).to_be_disabled()
            assert citizen.evaluate("gpsOptions.enableHighAccuracy && gpsOptions.maximumAge === 0")
            citizen.evaluate("fix({coords:{latitude:19.15,longitude:77.32,accuracy:8}})")
            expect(citizen.get_by_label("Latitude")).to_have_value("19.15")
            citizen.get_by_text("Confirm pin").click()
            citizen.get_by_text("Submit report").click()
            expect(citizen.get_by_text("Report registered")).to_be_visible()
            review = login("reviewer")
            review.get_by_text("GRV-", exact=False).first.click()
            review.get_by_label("Category").select_option("ROADS")
            review.get_by_label("Officer").select_option(str(demo_id("ROADS")))
            capture(review, 2)
            review.get_by_role("button", name="assign", exact=True).click()
            expect(review.get_by_text("assigned", exact=True).first).to_be_visible()
            officer = login("ROADS")
            expect(officer.get_by_text("Public works", exact=True)).to_be_visible()
            expect(officer.get_by_text("1 of 100 active assignments", exact=False)).to_be_visible()
            officer.get_by_text("Preventive inspections", exact=True).click()
            expect(officer.get_by_text("No recurring hotspots detected")).to_be_visible()
            officer.get_by_text("GRV-", exact=False).first.click()
            officer.get_by_role("button", name="start", exact=True).click()
            officer.get_by_role("button", name="resolve", exact=True).wait_for()
            officer.locator("textarea").fill("Surface patched")
            capture(officer, 3)
            officer.locator('input[type="file"]').set_input_files(file)
            officer.get_by_role("button", name="Send photo for review").click()
            expect(officer.get_by_text("Awaiting evidence review").first).to_be_visible()
            review.get_by_role("link", name="Reviews").click()
            review.get_by_text("Repair photos awaiting review").wait_for()
            review.get_by_role("link", name=re.compile("GRV-")).first.click()
            expect(review.get_by_text("byte-for-byte identical", exact=False)).to_be_visible()
            review.get_by_label("Decision reason (required)").fill("Please send a new view")
            review.get_by_role("button", name="Request another photo").click()
            expect(review.get_by_text("Replacement requested")).to_be_visible()
            officer.reload()
            officer.locator('input[type="file"]').set_input_files(
                dict(file, buffer=_jpeg_bytes(_textured_image(9)))
            )
            officer.get_by_label("Note or resolution details").fill("Surface patched")
            officer.get_by_role("button", name="Send photo for review").click()
            expect(officer.get_by_text("Awaiting evidence review").first).to_be_visible()
            review.reload()
            review.get_by_label("Decision reason (required)").fill("Site checked independently")
            review.get_by_role("button", name="Approve evidence").click()
            expect(review.get_by_text("Evidence approved", exact=True)).to_be_visible()
            officer.reload()
            officer.get_by_role("button", name="resolve", exact=True).click()
            expect(officer.get_by_text("resolved", exact=True).first).to_be_visible()
            citizen.reload()
            expect(citizen.get_by_text("Surface patched")).to_be_visible()
            with db() as s:
                for e in s.rows("select id from outbox_events where kind='notify'"):
                    deliver(str(e["id"]))
            feedback = citizen.get_by_role("button", name="feedback", exact=True)
            expect(feedback).to_be_disabled()
            citizen.get_by_label("Rating", exact=True).select_option("4")
            expect(feedback).to_be_enabled()
            capture(citizen, 4)
            citizen.get_by_text("Notifications").first.click()
            expect(citizen.get_by_role("heading", name="Notifications")).to_be_visible()
            expect(citizen.get_by_role("button", name="resolved", exact=False).first).to_be_visible(
                timeout=14000
            )
            citizen.get_by_role("button", name="resolved", exact=False).first.click()
            expect(citizen.get_by_text("Surface patched")).to_be_visible()
            citizen.get_by_role("button", name="Back", exact=True).click()
            expect(citizen.get_by_role("heading", name="Notifications")).to_be_visible()
            citizen.get_by_role("button", name="Back", exact=True).click()
            expect(citizen.get_by_text("Surface patched")).to_be_visible()
            # No supervisor has been configured. A reviewer can still route this dispute.
            citizen.get_by_label("Note or resolution details").fill("The surface is still broken")
            with citizen.expect_response(lambda r: r.url.endswith("/actions")) as dispute:
                citizen.get_by_role("button", name="reopen", exact=True).click()
            assert dispute.value.ok and dispute.value.json()["level"] == 1
            review.reload()
            review.get_by_label("Category", exact=True).select_option("ROADS")
            review.get_by_label("Officer", exact=True).select_option(str(demo_id("ROADS")))
            with review.expect_response(lambda r: r.url.endswith("/actions")) as reassignment:
                review.get_by_role("button", name="assign", exact=True).click()
            assert reassignment.value.ok and reassignment.value.json()["status"] == "ASSIGNED"
            officer.reload()
            expect(officer.get_by_role("button", name="start", exact=True)).to_be_visible()

            from test_graph import enable, run

            enable(monkeypatch)
            citizen.set_viewport_size({"width": 390, "height": 844})
            citizen.get_by_label("Language").select_option("hi")
            citizen.get_by_text("नई शिकायत").first.click()
            citizen.get_by_role("textbox", name="समस्या का विवरण").fill("सड़क पर गड्ढा और टूटा डामर")
            citizen.get_by_text("शिकायत दर्ज करें").click()
            expect(citizen.get_by_text("शिकायत दर्ज हुई")).to_be_visible()
            run("analyze")
            review.get_by_role("link", name="Reviews").click()
            review.get_by_text("GRV-", exact=False).first.click()
            review.get_by_placeholder("Decision reason (required)").fill("Category checked")
            review.get_by_label("Priority").select_option("HIGH")
            expect(review.get_by_role("button", name="approve", exact=True)).to_be_disabled()
            review.get_by_label("Priority").select_option("MEDIUM")
            capture(review, 5)
            with review.expect_response(lambda r: r.url.endswith("/decision")) as response:
                review.get_by_role("button", name="approve", exact=True).click()
            assert response.value.ok
            run("resume")
            citizen.reload()
            expect(citizen.get_by_text("सौंपी गई", exact=True).first).to_be_visible()
            from app.catalog import install, read

            with db.begin() as s:
                install(s, settings.org_id, read())
            person = login("other")
            person.get_by_text("New report").first.click()
            person.get_by_role("textbox").first.fill("Please help with a local service")
            person.get_by_text("Review draft").click()
            expect(person.get_by_text("Which service", exact=False)).to_be_visible()
            for width in (390, 1440):
                person.set_viewport_size({"width": width, "height": 844})
                assert person.evaluate("document.documentElement.scrollWidth <= innerWidth")
            capture(person, 6)
            person.get_by_label("Service", exact=True).select_option("C004")
            person.get_by_label("Taluka", exact=True).select_option("Nanded")
            person.get_by_role("textbox").first.fill("Irregular water supply")
            person.get_by_text("Review draft").click()
            person.get_by_text("Confirm and register").wait_for()
            capture(person, 7)
            person.get_by_text("Confirm and register").click()
            expect(person.get_by_text("Report registered")).to_be_visible()
            run("analyze")
            person.reload()
            person.get_by_text("Sign out").wait_for(timeout=8000)
            person.wait_for_timeout(750)
            capture(person, 8)
            # Reproduce a report confirmed before Marathi dumping was recognized.
            text = "खूप कचरा टाकला आहे"
            with monkeypatch.context() as old:
                old.setattr("app.ai.intake.DUMPED_WASTE", re.compile("(?!)"))
                person.get_by_text("New report").first.click()
                person.get_by_role("textbox").first.fill(text)
                person.get_by_label("Taluka", exact=True).select_option("Nanded")
                person.get_by_text("Review draft").click()
                expect(person.get_by_text("Choose a service above", exact=False)).to_be_visible()
                person.get_by_text("Confirm and register").click()
                expect(person.get_by_text("Report registered")).to_be_visible()
                run("analyze")
            case_url = person.url
            detail_url = "**/api/v1/grievances/" + case_url.rsplit("/", 1)[1]
            person.route(
                detail_url,
                lambda r: r.fulfill(status=503, json={"error": {"message": "Database busy"}}),
                times=1,
            )
            person.reload()
            expect(person.get_by_text("Open dumping / litter", exact=False)).to_be_visible(
                timeout=10000
            )
            with person.expect_response(lambda r: r.url.endswith("/actions")) as correction:
                person.get_by_text("Confirm and retry assignment").click()
            assert correction.value.ok
            run("analyze")
            review.goto(case_url)
            expect(review.get_by_text(text, exact=True).first).to_be_visible()
            expect(review.get_by_label("Category", exact=True)).to_have_value("C007")
            expect(review.get_by_text(text, exact=True).first).to_have_attribute("lang", "mr")
            expect(review.locator("details.technical")).not_to_have_attribute("open", "")
            expect(person.locator("details.technical")).to_have_count(0)
            admin = login("admin")
            admin.get_by_role("link", name="Administration").click()
            expect(admin.get_by_text("Department capacity", exact=True)).to_be_visible()
            expect(admin.get_by_text("Official policies", exact=False)).to_be_visible()
            expect(admin.get_by_text("Simulated department deliveries", exact=True)).to_be_visible()
            expect(admin.get_by_text("Citizen-confirmed examples", exact=False)).to_be_visible()
            admin.set_viewport_size({"width": 390, "height": 844})
            admin.get_by_role("button", name="Categories & SLA", exact=True).click()
            expect(admin.get_by_text("Managed by catalog import")).to_be_visible()
            admin.get_by_role("searchbox").fill("C007")
            expect(admin.locator("tbody tr")).to_have_count(1)
            expect(admin.locator("tbody")).to_contain_text("Open dumping / litter")
            admin.locator("header select").select_option("mr")
            expect(admin.locator("tbody")).to_contain_text("उघड्यावर टाकलेला कचरा")
            assert admin.evaluate("document.documentElement.scrollWidth <= innerWidth")
            admin.locator("header select").select_option("en")
            admin.get_by_role("button", name="Officers", exact=True).click()
            admin.get_by_role("button", name="Edit", exact=True).first.click()
            drawer = admin.get_by_role("dialog")
            expect(drawer).to_be_visible()
            drawer.get_by_role("spinbutton").fill("501")
            assert not drawer.locator("form").evaluate("form => form.checkValidity()")
            admin.keyboard.press("Escape")
            expect(drawer).to_have_count(0)
            admin.get_by_role("link", name="Live policies").click()
            admin.on("dialog", lambda dialog: dialog.accept())
            policy_url = "**/api/v1/admin/policy-updates"
            status = admin.get_by_role("status").filter(has_text="V2")
            previous = admin.get_by_text("The previous policy is still active.")

            # The connection drops while the update is sent. Nothing reaches the server.
            def drop(route):
                if route.request.method == "POST":
                    admin.unroute(policy_url)
                    route.abort()
                else:
                    route.continue_()

            admin.route(policy_url, drop)
            admin.get_by_role("button", name="Activate V2").click()
            expect(status).to_contain_text("Not confirmed yet", timeout=12000)
            expect(admin.get_by_text("Activating again is safe", exact=False)).to_be_visible()
            expect(previous).to_have_count(0)

            # A refusal from the server is certain, so it is a real failure.
            def refuse(route):
                if route.request.method == "POST":
                    route.fulfill(status=409, json={"error": {"message": "Refused in test"}})
                else:
                    route.continue_()

            admin.route(policy_url, refuse)
            admin.get_by_role("button", name="Activate V2").click()
            expect(status).to_contain_text("Failed · Refused in test", timeout=12000)
            expect(previous).to_be_visible()
            admin.unroute(policy_url)
            # The server saves the update, then the answer and every reload are lost.
            saved = []

            def lose(route):
                if route.request.method == "POST":
                    saved.append(route.fetch().status)
                    route.abort()
                elif saved:
                    route.abort()
                else:
                    route.continue_()

            admin.route(policy_url, lose)
            admin.get_by_role("button", name="Activate V2").click()
            expect(status).to_contain_text("Not confirmed yet", timeout=12000)
            expect(previous).to_have_count(0)
            assert saved == [200]
            # The page corrects itself when the connection returns.
            admin.unroute(policy_url)
            expect(status).to_contain_text("V2 · Activated", timeout=15000)
            expect(admin.get_by_text("V2 · Active", exact=True)).to_be_visible()
            expect(admin.get_by_text("Nearest public landmark", exact=False)).to_be_visible()
            person.set_viewport_size({"width": 390, "height": 844})
            person.get_by_role("link", name="Chat", exact=True).click()
            person.get_by_role("textbox").fill("Streetlight not working in Nanded")
            with person.expect_response(lambda r: r.url.endswith("/drafts")) as chat_response:
                person.get_by_role("button", name="Send", exact=True).click()
            assert chat_response.value.ok
            expect(person.get_by_role("combobox", name="Service")).to_be_visible()
            person.get_by_label("Service", exact=True).select_option("C009")
            person.get_by_label("Taluka", exact=True).select_option("Nanded")
            person.get_by_label("Nearest public landmark").fill("Town square")
            person.get_by_role("button", name="Review draft").click()
            person.get_by_role("button", name="Confirm and register").click()
            expect(person.get_by_text("Report registered", exact=True)).to_be_visible()
            assert person.evaluate("document.documentElement.scrollWidth <= innerWidth")
            ref = person.get_by_text(re.compile("^GRV-")).first.inner_text().strip()
            person.get_by_text("Start over", exact=True).click()
            person.get_by_role("textbox").fill(ref)
            person.get_by_role("button", name="Send", exact=True).click()
            expect(person.get_by_text("Case status", exact=True)).to_be_visible()
            person.get_by_role("link", name="Open report").click()
            expect(person.get_by_role("heading", name="Streetlight not working")).to_be_visible()
            expect(person.get_by_text(ref, exact=True)).to_be_visible()
            seed_hotspot_examples()
            officer.goto("http://127.0.0.1:15173/")
            officer.get_by_text("Preventive inspections", exact=True).click()
            inspections = officer.locator("details").filter(has_text="Preventive inspections").first
            expect(inspections.get_by_text("GRV-SAMPLE-2", exact=False)).to_be_visible()
            inspections.get_by_label("Decision reason (required)").fill(
                "Inspect the repeated failure"
            )
            inspections.get_by_role("button", name="Recommend inspection").click()
            expect(inspections.get_by_text("Inspection recommended", exact=True)).to_be_visible()
            browser.close()
    finally:
        process.terminate()
        process.wait(5)
        server.should_exit = True
        thread.join(5)
