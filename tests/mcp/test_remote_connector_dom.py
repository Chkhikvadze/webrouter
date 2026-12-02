"""Exercise send-time DOM changes in one synthetic Chromium session, without sign-in."""

from __future__ import annotations

from pathlib import Path

import pytest
from examples.remote_profile_connector.browser import ACTION
from examples.remote_profile_connector.constants import FIXTURE_BROWSER_OPTIONS
from playwright.sync_api import sync_playwright

from tests.providers import local_browser_helpers
from web_router import WebRouter

saved_profiles = local_browser_helpers.saved_profiles
pytestmark = [pytest.mark.browser, local_browser_helpers.needs_browser]
HTML = """<main data-connector-account="fixture-account" data-linked="true">
<section data-group-id="fixture-group"><textarea data-compose></textarea><button data-send>fixture</button></section>
<section data-group-id="other"></section></main>
<script>window.sent=0;document.querySelector('button').onclick=()=>window.sent++;</script>"""
INITIAL_CHANGES = (
    "field.remove()",
    "target.append(field.cloneNode())",
    "button.remove()",
    "target.append(button.cloneNode())",
)
INPUT_CHANGES = (
    "target.remove()",
    "document.body.append(target)",
    "target.append(field.cloneNode())",
    "target.append(button.cloneNode())",
    "target.append(target.cloneNode(true))",
    "other.append(target)",
    "other.append(field)",
    "other.append(button)",
    "field.remove()",
    "button.remove()",
    "root.dataset.connectorAccount='other'",
    "root.dataset.linked='false'",
)
SETUP = """const root=document.querySelector('main');const target=document.querySelector('section');
const other=document.querySelector('[data-group-id=other]');const field=document.querySelector('textarea');
const button=document.querySelector('button');"""


def test_send_refuses_ambiguous_controls_and_changed_identity(saved_profiles: Path) -> None:
    with (
        WebRouter(use_environment=False) as router,
        router.open_browser(
            "local",
            profile="fixture-dom",
            persist_profile=True,
            provider_options=FIXTURE_BROWSER_OPTIONS,
        ) as browser,
        sync_playwright() as driver,
    ):
        controlled = driver.chromium.connect_over_cdp(browser.cdp_url)
        page = controlled.contexts[0].new_page()
        for change in INITIAL_CHANGES:
            page.set_content(HTML)
            page.evaluate("() => {" + SETUP + change + "}")
            assert_refused(page)
        for change in INPUT_CHANGES:
            page.set_content(HTML)
            page.evaluate("() => {" + SETUP + "field.oninput=()=>{" + change + "};}")
            assert_refused(page)


def assert_refused(page) -> None:
    response = page.evaluate(
        ACTION,
        {
            "url": page.url,
            "account": "fixture-account",
            "group": "fixture-group",
            "action": "group_send",
            "text": "fixture text",
            "count": 20,
            "size": 500,
        },
    )
    assert response == {"status": "identity_mismatch"}
    assert page.evaluate("window.sent") == 0
