"""Run the connector on loopback behind an operator's trusted HTTPS proxy."""

from __future__ import annotations

import logging

import uvicorn
from examples.remote_profile_connector.config import Settings
from examples.remote_profile_connector.constants import MSG_CONFIG
from examples.remote_profile_connector.server import build_app


def main() -> None:
    """No request, token, profile or chat logs in this dedicated example process."""
    logging.disable(logging.CRITICAL)
    try:
        settings = Settings.from_env()
        app = build_app(settings)
    except Exception:
        raise SystemExit(MSG_CONFIG) from None
    uvicorn.run(app, host="127.0.0.1", port=settings.port, access_log=False, log_config=None, proxy_headers=False)


if __name__ == "__main__":
    main()
