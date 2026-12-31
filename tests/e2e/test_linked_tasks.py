"""Extension 03 in a real browser: linked tasks, waiting order, and a hand-off loop that stops.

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
from test_cases import act, route, send
from test_security import issuer

from app.core.database import db, settings
from app.main import app
from app.modules.registry import Roster, roster
from app.seed import demo_id, seed

PORTAL, API = "http://127.0.0.1:15173", "http://127.0.0.1:18111"
PIPE, LIGHT, ROAD = "Repair burst water pipe", "Inspect streetlight", "Repair road surface"
STOPPED = "Transfers are stopped. This task was sent back without any progress."


@pytest.fixture
def desk(monkeypatch):
    """Returns (login, call): a signed-in browser page, or a plain API client, for any role."""
    assert os.getenv("CIVIC_TEST") == "1" and settings.database_url.split("?")[0].endswith(
        "/civic_test"
    )
    monkeypatch.setattr(settings, "ai_enabled", False)
    with db.begin() as s:
        s.run("truncate civic.organizations cascade")
        seed(s, settings.org_id, True)
        # One senior officer, so that the stopped loop has a named person to land on.
        roster(
            s,
            settings.org_id,
            Roster(uid=demo_id("GARBAGE"), department="Electrical", tier=2, capacity=100),
        )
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


def card(page, title):
    """The card of one task. Other cards may mention this title as the task they wait for."""
    return page.locator(".task", has=page.locator(".row > strong", has_text=title))


def state(page, title):
    return card(page, title).locator(".pill")


def mine(login, role):
    page = login(role)
    page.goto(PORTAL + "/tasks")
    page.get_by_role("heading", name="My tasks").wait_for()
    return page


def test_blocked_task_and_stopped_loop(desk):
    login, call = desk
    g = send(call("citizen"), text="Burst pipe has damaged the road and a streetlight").json()
    g = act(call("reviewer"), g, "assign", route=route).json()

    # A reviewer splits the report into three linked tasks.
    lead = login("reviewer")
    lead.goto(PORTAL + "/case/" + g["id"])
    panel = lead.locator("section", has=lead.get_by_role("heading", name="Linked tasks"))
    panel.get_by_role("button", name="Burst pipe example").click()
    panel.get_by_role("button", name="Save tasks").click()
    expect(state(lead, PIPE)).to_have_text("Can start now")
    expect(state(lead, LIGHT)).to_have_text("Can start now")
    expect(state(lead, ROAD)).to_have_text("Must wait")
    expect(card(lead, ROAD)).to_contain_text("Must wait until this is complete: " + PIPE)
    expect(panel).to_contain_text("Required tasks still open: 3")

    # The road team cannot start before the pipe is fixed.
    roads = mine(login, "ROADS")
    card(roads, ROAD).get_by_role("button", name="Start task").click()
    expect(card(roads, ROAD).get_by_role("alert")).to_contain_text(
        "This task must wait until these are complete: " + PIPE
    )
    expect(state(roads, ROAD)).to_have_text("Must wait")

    # Electricity sends its task to Water supply, which sends it straight back.
    power = mine(login, "ELECTRICITY")
    card(power, LIGHT).get_by_label("Note", exact=True).fill("Not an electrical fault")
    card(power, LIGHT).get_by_label("Department", exact=True).select_option("Water supply")
    card(power, LIGHT).get_by_role("button", name="Transfer task").click()
    expect(card(power, LIGHT)).to_have_count(0)

    water = mine(login, "WATER")
    card(water, LIGHT).get_by_label("Note", exact=True).fill("Not a water fault")
    card(water, LIGHT).get_by_label("Department", exact=True).select_option("Electrical")
    card(water, LIGHT).get_by_role("button", name="Transfer task").click()
    expect(card(water, LIGHT)).to_have_count(0)

    # The loop stops. A senior officer is responsible and the history is kept.
    lead.reload()
    expect(state(lead, LIGHT)).to_have_text("With a senior officer")
    expect(card(lead, LIGHT)).to_contain_text(STOPPED)
    expect(card(lead, LIGHT)).to_contain_text("Responsible now: Senior officer")
    card(lead, LIGHT).get_by_text("Transfer history · 2").click()
    expect(card(lead, LIGHT).locator("li")).to_have_count(2)
    expect(card(lead, LIGHT).locator("li").last).to_contain_text("Loop stopped here")
    senior = mine(login, "GARBAGE")
    expect(card(senior, LIGHT)).to_contain_text("Responsible now: Senior officer (you)")
    expect(card(senior, LIGHT).get_by_role("button", name="Assign to a department")).to_be_visible()
    expect(card(senior, LIGHT).get_by_role("button", name="Transfer task")).to_have_count(0)

    # Water supply fixes the pipe. Only then can the road team start.
    card(water, PIPE).get_by_role("button", name="Start task").click()
    expect(state(water, PIPE)).to_have_text("In progress")
    card(water, PIPE).get_by_label("Note", exact=True).fill("Leak sealed")
    card(water, PIPE).get_by_role("button", name="Mark task complete").click()
    roads.reload()
    expect(state(roads, ROAD)).to_have_text("Can start now")
    card(roads, ROAD).get_by_role("button", name="Start task").click()
    expect(state(roads, ROAD)).to_have_text("In progress")
    lead.reload()
    expect(state(lead, PIPE)).to_have_text("Done")
    expect(panel).to_contain_text("Required tasks still open: 2")
