"""Run the actual example entry point with isolated HOME and capture only synthetic output."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2
from mcp.client.streamable_http import streamable_http_client

from mcp import ClientSession
from tests.mcp.remote_connector_site import FixtureSite


def free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@asynccontextmanager
async def connector(
    home: Path, site: FixtureSite, *, send: bool = False, profile: str = "fixture"
) -> AsyncIterator[ClientSession]:
    env = environment(home, site, send=send, profile=profile)
    port = int(env["CONNECTOR_PORT"])
    process = subprocess.Popen(
        [sys.executable, "-m", "examples.remote_profile_connector"],
        env=env,
        cwd=Path(__file__).resolve().parents[2],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise AssertionError("fixture connector exited before accepting connections")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                    break
            except OSError:
                time.sleep(0.05)
        else:
            raise AssertionError("fixture connector did not start")
        async with (
            httpx2.AsyncClient(headers={"Authorization": "Bearer x"}, trust_env=False, timeout=60) as client,
            streamable_http_client(site.resource, http_client=client) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            yield session
    finally:
        process.terminate()
        try:
            out, err = process.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            out, err = process.communicate(timeout=5)
        assert out == b"" and err == b"", "connector must not log token, profile, session or chat data"


def environment(home: Path, site: FixtureSite, *, send: bool, profile: str) -> dict[str, str]:
    port = free_port()
    issuer = f"http://127.0.0.1:{site.server_port}"
    site.resource = f"http://127.0.0.1:{port}/mcp"
    env = {key: os.environ[key] for key in ("PATH", "CHROME_PATH", "SYSTEMROOT") if key in os.environ}
    env.update(
        {
            "HOME": str(home),
            "USERPROFILE": str(home),
            "CONNECTOR_PORT": str(port),
            "CONNECTOR_FIXTURE": "1",
            "CONNECTOR_RESOURCE": site.resource,
            "CONNECTOR_ISSUER": issuer,
            "CONNECTOR_INTROSPECTION": issuer + "/introspect",
            "CONNECTOR_CLIENT_ID": "fixture",
            "CONNECTOR_CLIENT_SECRET": "x",
            "CONNECTOR_SUBJECT": "fixture-subject",
            "CONNECTOR_CHAT_URL": issuer + "/chat",
            "CONNECTOR_PROFILE": profile,
            "CONNECTOR_ACCOUNT": "fixture-account",
            "CONNECTOR_GROUP": "fixture-group",
            "CONNECTOR_SEND_ENABLED": "1" if send else "0",
        }
    )
    return env
