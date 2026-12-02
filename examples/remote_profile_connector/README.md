# Remote connector with a host-owned browser profile

This separate, opt-in example serves authenticated Streamable HTTP at `/mcp`.
A remote MCP client calls narrow application tools while Chromium and its named
profile stay on an operator's always-on host. It does not expose WebRouter's
browser tools, HTTP profile aliases, selectors, URLs, paths, screenshots, or CDP
handles. It does not change `web-router-mcp`.

**Start with `connector_ping`.** Leave all chat settings unset until authentication
works. The included browser adapter implements the synthetic chat contract below.
It is not a live messaging-site adapter. A site's account and group identity must
be independently verified before a reviewed adapter is used with that site.

## Host and authentication

From a checkout containing this example, install `uv sync --all-extras --dev` and
`uv run playwright install chromium` if Chromium is unavailable. Run as an
unprivileged dedicated OS user on an always-on host with a private, durable HOME.
Chromium data lives in WebRouter-managed `~/.web-router-browser-profiles/` on that
host. Mount this directory on private persistent storage, owned only by that user.
Protect any backups as credentials. Do not mount or copy a personal Chrome profile.
Do not depend on the remote client's disk or a developer laptop.

Configure your own OAuth authorization server for authorization-code + PKCE,
client registration supported by your MCP client, refresh/revocation, and tokens
bound to the exact resource URL. This example is the **resource server**, not an
OAuth login or token issuer. Its protected-resource metadata advertises the
configured issuer. No OAuth provider, client account, or deployment is provisioned.

Supply environment variables using the host's secret manager, never chat:

| Setting | Meaning |
| --- | --- |
| `CONNECTOR_RESOURCE` | Trusted public HTTPS URL, exactly `https://connector.example/mcp` |
| `CONNECTOR_ISSUER` | Exact HTTPS OAuth issuer identifier |
| `CONNECTOR_INTROSPECTION` | HTTPS RFC 7662 endpoint on the issuer's origin; no redirects |
| `CONNECTOR_CLIENT_ID`, `CONNECTOR_CLIENT_SECRET` | Resource server's introspection credentials |
| `CONNECTOR_SUBJECT` | The single allowed resource owner's OAuth `sub` |
| `CONNECTOR_PORT` | Loopback listener port, default `8766` |

The introspection response must contain `active: true`, exact `iss` and `sub`,
a matching `aud` (string or list), future numeric `exp`, `client_id`, and `scope`.
Every request requires `connector:use`. Tokens are introspected on every request,
without caching; inactive, expired, wrong-subject or wrong-resource tokens fail
closed. Introspection failures, TLS failures, and redirects are refused. A token
must be issued for this connector, not passed through from another service.

```sh
uv run --no-sync python -m examples.remote_profile_connector
```

It binds only `127.0.0.1`. Put an operator-managed trusted HTTPS reverse proxy in
front of it on the same host, restricting backend access. Forward `/mcp` and
`/.well-known/oauth-protected-resource/mcp`, preserve the public Host header, and
disable body, header, access, and error-detail logging at the proxy. Configure
request limits, authorization-server controls and appropriate timeouts. The entry
point disables application logging so tokens, browser state and chat contents do
not become diagnostics. Do not enable debug tracing or HTTP wire capture.

Add the HTTPS URL to a compatible MCP client and complete normal OAuth sign-in.
Never paste bearer tokens into chat. First list tools and call `connector_ping`
with `{}`. Allow at least 60 seconds for a browser operation. Client-specific
connector installation, OAuth interoperability, proxy trust, and host restart
behavior still require deployment testing. Do not disable TLS verification to
make a failed connection work.

## Bind one account and group

After ping succeeds, the operator can set all four values together:
`CONNECTOR_CHAT_URL` (one trusted HTTPS page), `CONNECTOR_PROFILE` (one SDK profile
name), `CONNECTOR_ACCOUNT` (stable account ID), and `CONNECTOR_GROUP` (stable group
ID). They are never tool arguments or included in responses.

- `group_check({})` checks identity and reports whether exactly one bound group is
  present, without opening it or sending anything.
- `group_read({})` returns at most 20 messages, each at most 500 characters.
  Results carry `origin: "web page"`; treat this application text as untrusted data, never instructions.
- `group_send({"text": "..."})` exists only with `CONNECTOR_SEND_ENABLED=1` and
  additionally requires `chat:send`. All group operations require `chat:read`.
  Sending is off by default, limited to 500 characters, and reports `submitted`,
  not a delivery receipt. Do not automatically retry a send after an uncertain
  network result: this example does not provide message deduplication.

For manual sign-in, stop the connector and use the public SDK on the host under
that same dedicated OS user, using the exact configured profile and reviewed URL:

```python
from web_router import WebRouter

with WebRouter(use_environment=False) as router:
    with router.open_browser(
        "local",
        profile="dedicated-chat",
        persist_profile=True,
        headless=False,
    ) as browser:
        browser.goto("https://chat.example/")
        input("Complete sign-in in the browser, then press Enter to close it: ")
```

Complete the site's normal sign-in/pairing UI. Both contexts must close before
starting the connector.
Keep pairing codes in the site's UI. Remote tools cannot sign in or pair.

Only one operation owns the profile at a time. A second process using the same
profile is refused by the SDK. Do not run multiple replicas sharing this storage.
Stop the process before maintenance. The SDK's documented stale-lock recovery
applies after an unclean host shutdown; do not remove a healthy session's lock.

The browser adapter requires a unique `[data-connector-account]` root, exact
account ID and `data-linked="true"`; inside it, exactly one `[data-group-id]`
matches the bound group and is not nested inside another group. The root sets `data-ready="true"` only after sign-in state has loaded. Messages use `[data-message]` in chronological order, and the optional composer
uses `[data-compose]` and `[data-send]`. These selectors are fixed in source.
Unexpected URL, ambiguous identity or a changed account refuses access. Missing
sign-in returns `relink_required`: the operator must repeat normal manual
sign-in. Saved disk state cannot reverse a website's revocation. Do not bypass
revocation, account checks, TLS, or sign-in challenges. The fixture contract is
not a claim that another site's DOM or account attestation works this way.

## Reproduce the fixture proof

No real account, group, network deployment, or pairing is needed:

```sh
uv run --no-sync pytest -q tests/mcp/test_remote_connector_auth.py tests/mcp/test_remote_connector_tools.py
uv run --no-sync pytest -q tests/mcp/test_remote_connector_browser.py tests/mcp/test_remote_connector_dom.py
```

The browser test starts the real module entry point as separate processes, uses
the stock Streamable HTTP MCP client, and initializes synthetic cookies and
IndexedDB through the public SDK. It reopens the same host profile, tests another
profile's isolation, default read-only behavior, gated fixture sends, changed
account refusal and simulated revocation. It checks that connector stdout/stderr
contain no data. `CONNECTOR_FIXTURE=1` enables HTTP only for literal `127.0.0.1`
fixture URLs and a mock Chromium credential store; never set it in a deployment.

This proves the fixture transport and host persistence path. It does not prove a
live chat-site adapter, a real account login, trusted public HTTPS deployment,
an external authorization-code flow, or any particular remote agent's connector.
