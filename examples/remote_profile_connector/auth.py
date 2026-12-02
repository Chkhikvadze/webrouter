"""OAuth resource-server verification against one operator-selected issuer."""

from __future__ import annotations

import json
import math
import time

import httpx
from examples.remote_profile_connector.config import Settings
from examples.remote_profile_connector.constants import REQUEST_BYTES
from mcp.server.auth.provider import AccessToken


class IntrospectionVerifier:
    """Validate every request, including revocation, subject, issuer, audience and expiry."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def verify_token(self, token: str) -> AccessToken | None:
        """No token cache: a revoked grant stops on the next HTTP request."""
        try:
            async with (
                httpx.AsyncClient(timeout=5, follow_redirects=False, trust_env=False) as client,
                client.stream(
                    "POST",
                    self.settings.introspection,
                    data={"token": token},
                    auth=(self.settings.client_id, self.settings.client_secret),
                ) as response,
            ):
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > REQUEST_BYTES:
                        return None
            claims = json.loads(body)
            if not self._valid(claims):
                return None
            return AccessToken(
                token=token,
                client_id=claims["client_id"],
                subject=claims["sub"],
                scopes=claims["scope"].split(),
                expires_at=int(claims["exp"]),
                resource=self.settings.resource,
            )
        except (httpx.HTTPError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
            return None

    def _valid(self, claims: object) -> bool:
        if not isinstance(claims, dict):
            return False
        audience = claims.get("aud")
        expiry = claims.get("exp")
        return (
            claims.get("active") is True
            and claims.get("iss") == self.settings.issuer
            and claims.get("sub") == self.settings.subject
            and (
                audience == self.settings.resource
                or (isinstance(audience, list) and self.settings.resource in audience)
            )
            and type(expiry) in (int, float)
            and math.isfinite(expiry)
            and expiry > time.time()
            and isinstance(claims.get("scope"), str)
            and isinstance(claims.get("client_id"), str)
            and bool(claims["client_id"])
        )
