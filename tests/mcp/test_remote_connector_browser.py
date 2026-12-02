"""Public SDK + real Chromium + stock remote MCP through a restarted connector process, fixture only."""

from __future__ import annotations

from pathlib import Path

import pytest
from examples.remote_profile_connector.constants import FIXTURE_BROWSER_OPTIONS
from playwright.sync_api import sync_playwright

from tests.mcp import remote_connector_site
from tests.mcp.remote_connector_process import connector
from tests.mcp.remote_connector_site import FixtureSite
from tests.providers import local_browser_helpers
from web_router import AsyncWebRouter, WebRouter

connector_site = remote_connector_site.connector_site
saved_profiles = local_browser_helpers.saved_profiles
pytestmark = [pytest.mark.browser, local_browser_helpers.needs_browser]


def seed_profile(url: str) -> None:
    """Initialize harmless cookies and IndexedDB using the public SDK in a separate run."""
    with (
        WebRouter(use_environment=False) as router,
        router.open_browser(
            "local",
            profile="fixture",
            persist_profile=True,
            provider_options=FIXTURE_BROWSER_OPTIONS,
        ) as browser,
        sync_playwright() as driver,
    ):
        controlled = driver.chromium.connect_over_cdp(browser.cdp_url)
        page = controlled.contexts[0].new_page()
        page.goto(url)
        page.evaluate("seed()")


async def test_remote_connector_restart_isolation_identity_revocation_and_send(
    saved_profiles: Path,
    connector_site: FixtureSite,
) -> None:
    import anyio

    site = connector_site
    home = saved_profiles.parent
    async with connector(home, site) as session:
        assert (await session.call_tool("connector_ping", {})).structured_content == {"status": "ok"}
        assert (await session.call_tool("group_check", {})).structured_content == {"status": "relink_required"}
    await anyio.to_thread.run_sync(seed_profile, f"http://127.0.0.1:{site.server_port}/chat")
    site.mode = "delayed"
    async with connector(home, site) as session:
        assert (await session.call_tool("group_check", {})).structured_content == {"status": "ok", "found": True}
        site.mode = ""
        assert (await session.call_tool("group_read", {})).structured_content == {
            "origin": "web page",
            "status": "ok",
            "messages": ["synthetic hello"],
        }
        assert (await session.call_tool("group_send", {"text": "synthetic send"})).is_error
    async with connector(home, site, send=True) as session:
        assert (await session.call_tool("group_send", {"text": "synthetic send"})).structured_content == {
            "status": "submitted"
        }
        assert "synthetic send" in (await session.call_tool("group_read", {})).structured_content["messages"]
        site.wrong_account = True
        assert (await session.call_tool("group_send", {"text": "must not send"})).structured_content == {
            "status": "identity_mismatch"
        }
        site.wrong_account = False
        site.revoked = True
        assert (await session.call_tool("group_read", {})).structured_content == {"status": "relink_required"}
        site.revoked = False
    async with connector(home, site, profile="other") as session:
        assert (await session.call_tool("group_check", {})).structured_content == {"status": "relink_required"}
    assert not (saved_profiles / "fixture" / ".in-use").exists()


async def test_ambiguous_identity_and_competing_writer_fail_closed(
    saved_profiles: Path,
    connector_site: FixtureSite,
) -> None:
    import anyio
    from examples.remote_profile_connector.constants import MSG_BUSY

    site = connector_site
    await anyio.to_thread.run_sync(seed_profile, f"http://127.0.0.1:{site.server_port}/chat")
    async with connector(saved_profiles.parent, site, send=True) as session:
        async with AsyncWebRouter(use_environment=False) as router:
            held = await router.open_browser(
                "local",
                profile="fixture",
                persist_profile=True,
                provider_options=FIXTURE_BROWSER_OPTIONS,
            )
            async with held:
                assert (await session.call_tool("group_check", {})).structured_content == {
                    "status": "busy",
                    "message": MSG_BUSY,
                }
        for mode in ("missing_group", "duplicate_group", "duplicate_account", "redirect"):
            site.mode = mode
            assert (await session.call_tool("group_read", {})).structured_content == {"status": "identity_mismatch"}
            assert (await session.call_tool("group_send", {"text": "must not send"})).structured_content == {
                "status": "identity_mismatch"
            }, mode
        site.mode = "long_history"
        messages = (await session.call_tool("group_read", {})).structured_content["messages"]
        assert len(messages) == 20
        assert all(len(message) == 500 for message in messages)
        assert messages[0].startswith("5:") and messages[-1].startswith("24:")
        site.mode = "nested_group"
        assert "unbound fixture text" not in (await session.call_tool("group_read", {})).structured_content["messages"]
        site.mode = "mutate_group"
        assert (await session.call_tool("group_send", {"text": "must not send"})).structured_content == {
            "status": "identity_mismatch"
        }
        site.mode = ""
        assert "must not send" not in (await session.call_tool("group_read", {})).structured_content["messages"]
