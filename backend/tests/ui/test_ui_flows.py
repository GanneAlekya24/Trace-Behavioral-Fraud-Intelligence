"""Browser tests of the key screens, against a running TRACE (they change nothing).

Run with TRACE up:  TRACE_UI_URL=http://localhost:3000 DEMO_PASSWORD=... python -m pytest tests/ui -q
Needs: pip install playwright pytest   (uses the Microsoft Edge or Chrome already on the computer)
"""
import os
import re

import pytest

URL = os.getenv("TRACE_UI_URL", "")
PW = os.getenv("DEMO_PASSWORD", "")
pytestmark = pytest.mark.skipif(not URL or not PW, reason="set TRACE_UI_URL and DEMO_PASSWORD to run browser tests")
sync_api = pytest.importorskip("playwright.sync_api") if URL else None


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch(channel=os.getenv("TRACE_UI_BROWSER", "msedge"))
        yield b
        b.close()


def sign_in(browser, user: str):
    page = browser.new_page(viewport=dict(width=1440, height=900))
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{URL}/login")
    page.fill("#username", user)
    page.fill("#password", PW)
    page.click("button[type=submit]")
    page.wait_for_url(f"{URL}/", timeout=60_000)
    return page, errors


def test_wrong_password_is_refused(browser):
    page = browser.new_page()
    page.goto(f"{URL}/login")
    page.fill("#username", "analyst")
    page.fill("#password", "not-the-password")
    page.click("button[type=submit]")
    page.wait_for_timeout(1500)
    assert page.url.endswith("/login")


def test_analyst_reviews_a_case(browser):
    page, errors = sign_in(browser, "analyst")
    page.goto(f"{URL}/cases")
    first = page.locator("table a[href^='/cases/']").first
    first.click()
    page.wait_for_url(re.compile(r"/cases/\d+$"))
    assert page.get_by_text("Why TRACE flagged this").is_visible()
    assert page.get_by_text("Your decision").is_visible()
    page.get_by_role("button", name="Dismiss").click()  # no note: refused, nothing saved
    page.get_by_text("Please add a short note").wait_for(timeout=10_000)
    assert errors == []


def test_analyst_cannot_use_admin_or_senior_tools(browser):
    page, _ = sign_in(browser, "analyst")
    menu = page.locator("nav[aria-label=Main]").inner_text()
    assert "Patterns" in menu and "Rules gap" in menu and "Settings" not in menu
    page.goto(f"{URL}/settings")
    assert "could not be found" in page.content()
    page.goto(f"{URL}/patterns")
    assert page.get_by_role("button", name="Look for new patterns").count() == 0


def test_analyst_sees_masked_personal_data(browser):
    page, _ = sign_in(browser, "analyst")
    page.goto(f"{URL}/customers")
    page.locator("table a[href^='/customers/']").first.click()
    page.wait_for_url(re.compile(r"/customers/"))
    assert "Hidden for your role" in page.content() and "XXXXXX" in page.content()


def test_admin_pages_open(browser):
    page, errors = sign_in(browser, "admin")
    for path, heading in (("/settings", "Settings"), ("/rules-gap", "Rules gap"), ("/patterns", "Emerging patterns"), ("/activity", "Activity log")):
        page.goto(f"{URL}{path}")
        assert page.get_by_role("heading", level=1, name=heading).is_visible(), path
        if path == "/settings":
            assert page.get_by_role("button", name=re.compile("Retrain now|Retraining is running")).count() == 1
    assert errors == []
