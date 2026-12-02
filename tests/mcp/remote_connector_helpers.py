"""In-process OAuth and MCP clients for the separate connector example."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import httpx
import httpx2
import pytest
from examples.remote_profile_connector import auth
from examples.remote_profile_connector.config import Settings
from examples.remote_profile_connector.server import build_app
from mcp.client.streamable_http import streamable_http_client

from mcp import ClientSession


def settings(**overrides: Any) -> Settings:
    """Synthetic configuration with a loopback-only fixture exception."""
    config = Settings(
        resource="http://127.0.0.1:8766/mcp",
        issuer="http://127.0.0.1:8767",
        introspection="http://127.0.0.1:8767/introspect",
        client_id="fixture-client",
        client_secret="x",
        subject="fixture-subject",
        fixture=True,
    )
    return replace(config, **overrides)


def claims(config: Settings, **overrides: Any) -> dict[str, Any]:
    return {
        "active": True,
        "iss": config.issuer,
        "aud": config.resource,
        "exp": time.time() + 600,
        "sub": config.subject,
        "client_id": config.client_id,
        "scope": "connector:use chat:read chat:send",
        **overrides,
    }


def issuer(monkeypatch: pytest.MonkeyPatch, config: Settings, response: dict[str, Any]) -> list[httpx.Request]:
    requests = []

    def introspect(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert str(request.url) == config.introspection
        return httpx.Response(200, content=json.dumps(response), headers={"Content-Type": "application/json"})

    mock_introspection(monkeypatch, introspect)
    return requests


@asynccontextmanager
async def session(config: Settings, *, token: str = "x") -> AsyncIterator[ClientSession]:
    app = build_app(config)
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            headers={"Authorization": f"Bearer {token}"},
        ) as client,
        streamable_http_client(config.resource, http_client=client) as (read, write),
        ClientSession(read, write) as connected,
    ):
        await connected.initialize()
        yield connected


def mock_introspection(monkeypatch: pytest.MonkeyPatch, respond: Callable[[httpx.Request], httpx.Response]) -> None:
    def client(**kwargs: Any) -> httpx.AsyncClient:
        assert kwargs.get("verify", True) is True
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False
        return httpx.AsyncClient(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(auth, "httpx", SimpleNamespace(AsyncClient=client, HTTPError=httpx.HTTPError))
