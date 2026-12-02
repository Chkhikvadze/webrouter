"""A separate authenticated Streamable HTTP MCP app with no browser control surface."""

from __future__ import annotations

import json
from typing import Any

import anyio
from examples.remote_profile_connector.browser import BoundBrowser
from examples.remote_profile_connector.config import Settings
from examples.remote_profile_connector.constants import (
    EMPTY_INPUT,
    MAX_TEXT,
    MSG_ARGUMENTS,
    MSG_DENIED,
    MSG_UNAVAILABLE,
    READ_SCOPE,
    SEND_INPUT,
    SEND_SCOPE,
    USE_SCOPE,
)
from mcp.server import ServerRequestContext
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp_types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
    ToolAnnotations,
)

from web_router.constants_mcp_instructions import MCP_UNTRUSTED_MARK


class ConnectorTools:
    """A fixed tool set with per-request authorization and no browser parameters."""

    def __init__(self, settings: Settings) -> None:
        self.browser = BoundBrowser(settings)
        self.specs = {"connector_ping": EMPTY_INPUT}
        if settings.chat_url:
            self.specs.update(group_check=EMPTY_INPUT, group_read=EMPTY_INPUT)
            if settings.send_enabled:
                self.specs["group_send"] = SEND_INPUT

    async def list_tools(
        self, context: ServerRequestContext[object], params: PaginatedRequestParams | None
    ) -> ListToolsResult:
        return ListToolsResult(
            tools=[
                Tool(
                    name=name,
                    input_schema=schema,
                    annotations=ToolAnnotations(
                        read_only_hint=name != "group_send", destructive_hint=name == "group_send"
                    ),
                )
                for name, schema in self.specs.items()
            ]
        )

    async def call_tool(self, context: ServerRequestContext[object], params: CallToolRequestParams) -> CallToolResult:
        name, args = params.name, params.arguments or {}
        token = get_access_token()
        if token is None or USE_SCOPE not in token.scopes:
            return result({"status": "denied", "message": MSG_DENIED}, error=True)
        if name not in self.specs or (name != "group_send" and args):
            return result({"status": "invalid_arguments", "message": MSG_ARGUMENTS}, error=True)
        if name == "connector_ping":
            return result({"status": "ok"})
        if READ_SCOPE not in token.scopes or (name == "group_send" and SEND_SCOPE not in token.scopes):
            return result({"status": "denied", "message": MSG_DENIED}, error=True)
        text = args.get("text", "")
        if name == "group_send" and (
            set(args) != {"text"} or not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT
        ):
            return result({"status": "invalid_arguments", "message": MSG_ARGUMENTS}, error=True)
        try:
            payload = await anyio.to_thread.run_sync(self.browser.call, name, text)
        except Exception:
            payload = {"status": "unavailable", "message": MSG_UNAVAILABLE}
        return result(payload, error=payload.get("status") not in ("ok", "submitted"))


def result(payload: dict[str, Any], *, error: bool = False) -> CallToolResult:
    """Return bounded application data without browser handles or raw exceptions."""
    if "messages" in payload:
        payload = {**MCP_UNTRUSTED_MARK, **payload}
    return CallToolResult(
        content=[TextContent(text=json.dumps(payload))],
        structured_content=payload,
        is_error=error,
    )
