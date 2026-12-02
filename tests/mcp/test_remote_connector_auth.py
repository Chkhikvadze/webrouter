"""The connector authenticates before MCP and never accepts a grant for another identity."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import httpx
import pytest
from examples.remote_profile_connector.auth import IntrospectionVerifier
from examples.remote_profile_connector.config import Settings
from examples.remote_profile_connector.server import build_app
from mcp.shared.exceptions import MCPError

from tests.mcp.remote_connector_helpers import claims, issuer, mock_introspection, session, settings


@pytest.mark.parametrize(
    "changes",
    [
        {"active": False},
        {"sub": "other"},
        {"iss": "https://other.example"},
        {"aud": "https://other.example/mcp"},
        {"exp": 0},
        {"exp": True},
        {"exp": float("inf")},
        {"scope": None},
        {"client_id": ""},
    ],
)
async def test_bad_grants_fail_closed(monkeypatch: pytest.MonkeyPatch, changes: dict[str, Any]) -> None:
    config = settings()
    issuer(monkeypatch, config, claims(config, **changes))
    assert await IntrospectionVerifier(config).verify_token("x") is None


async def test_ping_is_authenticated_and_revocation_applies_next_request(monkeypatch: pytest.MonkeyPatch) -> None:
    config = settings()
    grant = claims(config)
    sent = issuer(monkeypatch, config, grant)
    app = build_app(config)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url=config.resource) as client:
        response = await client.post(config.resource, json={})
        assert response.status_code == 401
        assert "resource_metadata" in response.headers["www-authenticate"]
        assert not sent
        metadata = await client.get("http://127.0.0.1:8766/.well-known/oauth-protected-resource/mcp")
        assert metadata.json()["resource"] == config.resource
    async with session(config) as connected:
        assert [tool.name for tool in (await connected.list_tools()).tools] == ["connector_ping"]
        assert (await connected.call_tool("connector_ping", {})).structured_content == {"status": "ok"}
        grant["active"] = False
        with pytest.raises(MCPError):
            await connected.call_tool("connector_ping", {})
    assert sent
    assert all(request.headers["authorization"].startswith("Basic ") for request in sent)


@pytest.mark.parametrize(
    "change",
    [
        {"resource": "http://public.example/mcp"},
        {"resource": "https://host.example/mcp?token=x"},
        {"issuer": "https://user:secret@issuer.example"},
        {"introspection": "https://other.example/introspect"},
        {"client_secret": " "},
        {"chat_url": "https://chat.example"},
        {"profile": "../other"},
    ],
)
def test_operator_configuration_refuses_unsafe_or_partial_bindings(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        replace(settings(), **change)


def test_production_requires_https_and_configuration_repr_hides_values() -> None:
    with pytest.raises(ValueError):
        replace(settings(), fixture=False)
    config = Settings(
        resource="https://connector.example/mcp",
        issuer="https://auth.example",
        introspection="https://auth.example/introspect",
        client_id="client",
        client_secret="z7",
        subject="user",
    )
    assert "client" not in repr(config)
    assert config.client_secret not in repr(config)


@pytest.mark.parametrize("failure", ["redirect", "tls", "large"])
async def test_introspection_failure_does_not_forward_credentials(
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    config = settings()
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if failure == "tls":
            raise httpx.ConnectError("synthetic certificate verification failure", request=request)
        if failure == "large":
            import json

            return httpx.Response(200, content=json.dumps({**claims(config), "padding": "a" * 16385}))
        return httpx.Response(302, headers={"Location": "https://other.example/introspect"})

    mock_introspection(monkeypatch, respond)
    assert await IntrospectionVerifier(config).verify_token("x") is None
    assert len(requests) == 1
    assert str(requests[0].url) == config.introspection


@pytest.mark.parametrize("profile", ["../other", "a/b", "UPPER", "a" * 65])
def test_invalid_profile_names_with_complete_binding(profile: str) -> None:
    with pytest.raises(ValueError):
        settings(chat_url="http://127.0.0.1:8767/chat", account="fixture", group="fixture", profile=profile)


async def test_discovery_advertises_bound_scopes_but_transport_needs_only_use(monkeypatch: pytest.MonkeyPatch) -> None:
    config = settings(
        chat_url="http://127.0.0.1:8767/chat",
        account="fixture",
        group="fixture",
        profile="fixture",
        send_enabled=True,
    )
    issuer(monkeypatch, config, claims(config, scope="connector:use"))
    app = build_app(config)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app)) as client:
        metadata = await client.get("http://127.0.0.1:8766/.well-known/oauth-protected-resource/mcp")
        assert metadata.json()["scopes_supported"] == ["connector:use", "chat:read", "chat:send"]
    async with session(config) as connected:
        assert not (await connected.call_tool("connector_ping", {})).is_error
        assert (await connected.call_tool("group_read", {})).structured_content["status"] == "denied"


@pytest.mark.parametrize("resource", ["https://connector.example:443/mcp", "https://CONNECTOR.example/mcp"])
async def test_resource_host_normalization_still_allows_authenticated_ping(
    monkeypatch: pytest.MonkeyPatch,
    resource: str,
) -> None:
    config = settings(resource=resource)
    assert config.resource == "https://connector.example/mcp"
    issuer(monkeypatch, config, claims(config))
    async with session(config) as connected:
        assert not (await connected.call_tool("connector_ping", {})).is_error
