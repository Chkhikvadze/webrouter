"""Fixed browser actions against the example chat DOM contract, never a general browser tool."""

from __future__ import annotations

import threading
from typing import Any

from examples.remote_profile_connector.config import Settings
from examples.remote_profile_connector.constants import (
    FIXTURE_BROWSER_OPTIONS,
    MAX_MESSAGES,
    MAX_TEXT,
    MSG_BUSY,
    MSG_UNAVAILABLE,
)
from playwright.sync_api import sync_playwright

from web_router import WebRouter
from web_router.constants_local import MSG_LOCAL_PROFILE_IN_USE
from web_router.exceptions import ConfigurationError

# This adapter targets the documented fixture contract, not an undocumented live chat application's DOM.
ACTION = """({url, account, group, action, text, count, size}) => {
  const identity = () => {
    if (location.href !== new URL(url).href) return 'identity_mismatch';
    const roots = document.querySelectorAll('[data-connector-account]');
    if (roots.length !== 1) return 'identity_mismatch';
    const root = roots[0];
    if (root.dataset.linked !== 'true') return 'relink_required';
    if (root.dataset.connectorAccount !== account) return 'identity_mismatch';
    return root;
  };
  const root = identity();
  if (typeof root === 'string') return {status: root};
  const boundGroups = () => [...root.querySelectorAll('[data-group-id]')]
    .filter(el => el.dataset.groupId === group);
  const groups = boundGroups();
  if (action === 'group_check') return {status: 'ok', found: groups.length === 1
    && !groups[0].parentElement.closest('[data-group-id]')};
  if (groups.length !== 1) return {status: 'identity_mismatch'};
  const target = groups[0];
  if (target.parentElement.closest('[data-group-id]')) return {status: 'identity_mismatch'};
  if (action === 'group_read') {
    return {status: 'ok', messages: [...target.querySelectorAll('[data-message]')]
      .filter(el => el.closest('[data-group-id]') === target)
      .slice(-count).map(el => (el.textContent || '').slice(0, size))};
  }
  const controls = () => {
    const fields = [...target.querySelectorAll('[data-compose]')]
      .filter(el => el.closest('[data-group-id]') === target);
    const buttons = [...target.querySelectorAll('[data-send]')]
      .filter(el => el.closest('[data-group-id]') === target);
    return fields.length === 1 && buttons.length === 1 ? {field: fields[0], button: buttons[0]} : null;
  };
  const form = controls();
  if (!form) return {status: 'identity_mismatch'};
  form.field.value = text;
  form.field.dispatchEvent(new Event('input', {bubbles: true}));
  const current = controls();
  const currentGroups = boundGroups();
  if (identity() !== root || currentGroups.length !== 1 || currentGroups[0] !== target
      || target.parentElement.closest('[data-group-id]') || !current
      || current.field !== form.field || current.button !== form.button) return {status: 'identity_mismatch'};
  form.button.click();
  return {status: 'submitted'};
}"""


class BoundBrowser:
    """One writer per process; the SDK also locks the profile across processes."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._writer = threading.Lock()

    def call(self, action: str, text: str = "") -> dict[str, Any]:
        """Open and release one SDK session, returning only the adapter's bounded results."""
        if not self._writer.acquire(blocking=False):
            return {"status": "busy", "message": MSG_BUSY}
        try:
            with (
                WebRouter(use_environment=False) as router,
                router.open_browser(
                    "local",
                    profile=self.settings.profile,
                    persist_profile=True,
                    timeout=60,
                    provider_options=FIXTURE_BROWSER_OPTIONS if self.settings.fixture else {},
                ) as browser,
                sync_playwright() as driver,
            ):
                controlled = driver.chromium.connect_over_cdp(browser.cdp_url)
                page = controlled.contexts[0].new_page()
                page.goto(self.settings.chat_url, wait_until="networkidle", timeout=15_000)
                page.wait_for_selector('[data-connector-account][data-ready="true"]', timeout=10_000)
                return page.evaluate(
                    ACTION,
                    {
                        "url": self.settings.chat_url,
                        "account": self.settings.account,
                        "group": self.settings.group,
                        "action": action,
                        "text": text,
                        "count": MAX_MESSAGES,
                        "size": MAX_TEXT,
                    },
                )
        except ConfigurationError as exc:
            if str(exc) == MSG_LOCAL_PROFILE_IN_USE:
                return {"status": "busy", "message": MSG_BUSY}
            return {"status": "unavailable", "message": MSG_UNAVAILABLE}
        except Exception:
            # The SDK, CDP and page errors may contain profile paths or authenticated URLs.
            return {"status": "unavailable", "message": MSG_UNAVAILABLE}
        finally:
            self._writer.release()
