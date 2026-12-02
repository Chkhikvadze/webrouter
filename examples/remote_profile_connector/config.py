"""Operator-only configuration; none of these values are MCP arguments."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from examples.remote_profile_connector.constants import MSG_CONFIG
from pydantic import AnyHttpUrl


def origin(url: str, *, fixture: bool = False) -> str:
    """Validate an HTTPS address, allowing explicit loopback fixtures only."""
    parsed = urlsplit(url)
    local = fixture and parsed.scheme == "http" and parsed.hostname == "127.0.0.1"
    if not (parsed.scheme == "https" or local) or not parsed.hostname:
        raise ValueError(MSG_CONFIG)
    if (
        parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or "*" in parsed.netloc
    ):
        raise ValueError(MSG_CONFIG)
    _ = parsed.port
    return f"{parsed.scheme}://{parsed.netloc}"


@dataclass(frozen=True, repr=False)
class Settings:
    """A single identity and profile, fixed for the lifetime of the process."""

    resource: str
    issuer: str
    introspection: str
    client_id: str
    client_secret: str
    subject: str
    port: int = 8766
    fixture: bool = False
    chat_url: str = ""
    profile: str = ""
    account: str = ""
    group: str = ""
    send_enabled: bool = False

    def __post_init__(self) -> None:
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError(MSG_CONFIG)
        for url in (self.resource, self.issuer, self.introspection):
            origin(url, fixture=self.fixture)
        object.__setattr__(self, "resource", str(AnyHttpUrl(self.resource)))
        if urlsplit(self.resource).path != "/mcp":
            raise ValueError(MSG_CONFIG)
        if origin(self.issuer, fixture=self.fixture) != origin(self.introspection, fixture=self.fixture):
            raise ValueError(MSG_CONFIG)
        if not all(value.strip() for value in (self.client_id, self.client_secret, self.subject)):
            raise ValueError(MSG_CONFIG)
        bound = (self.chat_url, self.profile, self.account, self.group)
        if any(bound) and not all(bound):
            raise ValueError(MSG_CONFIG)
        if self.chat_url:
            origin(self.chat_url, fixture=self.fixture)
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", self.profile):
                raise ValueError(MSG_CONFIG)
        if self.send_enabled and not self.chat_url:
            raise ValueError(MSG_CONFIG)

    @classmethod
    def from_env(cls) -> Settings:
        """Read only this example's environment; never load .env or browser data."""

        def value(name: str) -> str:
            return os.environ.get(f"CONNECTOR_{name}", "").strip()

        for name in ("FIXTURE", "SEND_ENABLED"):
            if value(name) not in ("", "0", "1"):
                raise ValueError(MSG_CONFIG)
        return cls(
            port=int(value("PORT") or "8766"),
            resource=value("RESOURCE"),
            issuer=value("ISSUER"),
            introspection=value("INTROSPECTION"),
            client_id=value("CLIENT_ID"),
            client_secret=value("CLIENT_SECRET"),
            subject=value("SUBJECT"),
            fixture=value("FIXTURE") == "1",
            chat_url=value("CHAT_URL"),
            profile=value("PROFILE"),
            account=value("ACCOUNT"),
            group=value("GROUP"),
            send_enabled=value("SEND_ENABLED") == "1",
        )
