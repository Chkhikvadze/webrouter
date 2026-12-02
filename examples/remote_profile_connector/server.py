"""A separate authenticated Streamable HTTP MCP app with no browser control surface."""

from __future__ import annotations

from examples.remote_profile_connector.auth import IntrospectionVerifier
from examples.remote_profile_connector.config import Settings, origin
from examples.remote_profile_connector.constants import (
    CONNECTOR_INSTRUCTIONS,
    READ_SCOPE,
    REQUEST_BYTES,
    SEND_SCOPE,
    USE_SCOPE,
)
from examples.remote_profile_connector.tools import ConnectorTools
from mcp.server import Server
from mcp.server.auth.routes import create_protected_resource_routes
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from starlette.applications import Starlette
from starlette.routing import Route


def build_app(settings: Settings) -> Starlette:
    """Build an OAuth resource server. Ping alone is available until the operator binds chat settings."""
    tools = ConnectorTools(settings)

    server: Server[object] = Server(
        "bound-profile-example",
        instructions=CONNECTOR_INSTRUCTIONS,
        on_list_tools=tools.list_tools,
        on_call_tool=tools.call_tool,
    )
    from urllib.parse import urlsplit

    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[urlsplit(settings.resource).netloc, "127.0.0.1:*"],
        allowed_origins=[origin(settings.resource, fixture=settings.fixture)],
    )
    app = server.streamable_http_app(
        auth=AuthSettings(
            issuer_url=settings.issuer,
            resource_server_url=settings.resource,
            required_scopes=[USE_SCOPE],
            validate_token_resource=True,
        ),
        token_verifier=IntrospectionVerifier(settings),
        transport_security=security,
        stateless_http=True,
        json_response=True,
        max_request_body_size=REQUEST_BYTES,
    )
    # SDK auth protects transport with USE_SCOPE; discovery must also advertise optional tool scopes.
    metadata = resource_metadata(settings)
    paths = {route.path for route in metadata}
    app.router.routes[:] = [*metadata, *(route for route in app.routes if getattr(route, "path", None) not in paths)]
    return app


def resource_metadata(settings: Settings) -> list[Route]:
    """Advertise tool scopes without requiring read/send grants for the harmless ping."""
    scopes = [USE_SCOPE]
    if settings.chat_url:
        scopes.append(READ_SCOPE)
        if settings.send_enabled:
            scopes.append(SEND_SCOPE)
    return create_protected_resource_routes(
        resource_url=AnyHttpUrl(settings.resource),
        authorization_servers=[AnyHttpUrl(settings.issuer)],
        scopes_supported=scopes,
    )
