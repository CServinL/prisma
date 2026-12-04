# Access control

- **Status:** implemented (password mode only)
- **Verified against code:** `main` at `d16891d`; read `server/auth.py`, `server/cors.py`, the `/auth/*` and
  `/ws` routes in `server/app.py`, `AuthConfig` and `ServerConfig` in `utils/config.py`, and checked against
  `tests/unit/server/test_auth.py`

## Goal

Let the people on the host's own network use the API, keep everyone on the public internet out, and let the
operator add a shared password for the private network. This is not a multi-user system: there are no accounts and
no roles.

## Requirements

**Zones**

- **R1.** Every request to the API process, HTTP or WebSocket, is classified into one zone from the client address the application receives: `local` for a loopback address (or the host name `localhost`), `lan` for a private non-loopback address,
  `wan` for anything else, including an address that does not parse.
- **R2.** In the application's own check, `X-Forwarded-For` is read only when the client address it receives is
  listed in `server.trusted_proxies` (default `127.0.0.1` and `::1`); then the first address in the header is
  classified instead. This is not what happens end to end, because the server process has already replaced the
  client address; see Known gaps.
- **R3.** A `wan` request is rejected with HTTP 403 (WebSocket close code 4403), in every mode and on every route
  except `/health`.

**Modes**

- **R4.** `server.auth.mode` is `none`, `password` or `oidc`. Any other value is a configuration error.
  `oidc` is accepted by the field but refused when the configuration is loaded, with a message that it is not
  implemented.
- **R5.** In `none` mode, `local` and `lan` requests pass with no credentials. This is the default.
- **R6.** In `password` mode, a `local` request passes with no credentials. A `lan` request needs a valid session
  token, otherwise HTTP 401 (WebSocket close code 4401).
- **R7.** `/health` and `/auth/login` skip the middleware. `/health` answers from any address. `/auth/login` repeats
  the checks that matter (R3 and R9) itself.

**Login and sessions**

- **R8.** `POST /auth/login` with `{"password": ...}` returns `{token, expires_at}` when the password matches the
  configured bcrypt hash. A wrong password is 401; a password hash that is empty never matches.
- **R9.** `POST /auth/login` is 404 when the mode is not `password`, and 403 from a `wan` address.
- **R10.** A token is a JWT signed with HS256 using a key derived from the password hash, with `iat` and `exp` set
  to now and now plus `server.auth.session_ttl_hours` (default 720). Changing the password therefore invalidates
  every token already issued. A malformed, expired or wrongly signed token is invalid.
- **R11.** A token is sent as `Authorization: Bearer <token>` over HTTP. For a WebSocket it is sent as the
  subprotocols `["bearer", "<token>"]`, and the endpoint answers by accepting the `bearer` subprotocol.
- **R12.** `POST /auth/refresh` issues a new token for a caller the middleware has already accepted. It cannot renew
  an expired token, and a caller with no token is 401 from a `lan` address.

**Cross-origin requests**

- **R13.** The API and web processes allow the origins `tauri://localhost`, any `http://localhost` or
  `http://127.0.0.1` on any port, and the comma-separated origins in `PRISMARIUM_CORS_EXTRA_ORIGINS`.

## Non-goals

TLS (put a reverse proxy in front), multiple users, roles, per-route permissions, rate limiting of login attempts,
and the `oidc` mode.

## Interfaces

- Routes: `GET /health`, `POST /auth/login`, `POST /auth/refresh`, `WS /ws`.
- Configuration: `server.trusted_proxies`, `server.auth.mode`, `server.auth.password_hash`,
  `server.auth.session_ttl_hours`. The hash is made with `prismarium auth hash-password`.
- Environment: `PRISMARIUM_CORS_EXTRA_ORIGINS`.
- Setup guide: [Deployment models and access](../../wiki/setup/deployment-models.md).

## Acceptance

| Requirement | Test in `tests/unit/server/test_auth.py` |
|---|---|
| R1 | `test_classify_zone_loopback`, `_lan`, `_wan` |
| R2 | `test_classify_zone_trusts_forwarded_for_only_from_trusted_proxy` |
| R3 | `test_wan_zone_always_rejected`, `test_login_rejected_from_wan_zone`, `test_health_always_reachable_regardless_of_zone` |
| R4 | **untested**: no test sets an invalid mode or `oidc` |
| R5 | `test_mode_none_bypasses_auth_from_any_zone` (tests a `lan` address only; the name overstates it) |
| R6 | `test_local_zone_bypasses_auth_even_in_password_mode`, `test_lan_zone_requires_token_in_password_mode`, `test_lan_zone_passes_with_valid_token` |
| R7 | `test_health_always_reachable_regardless_of_zone` |
| R8 | `test_login_rejects_wrong_password`, `test_verify_password_empty_hash_always_fails`, `test_hash_and_verify_password_roundtrip` |
| R9 | `test_login_rejected_from_wan_zone`; the 404 for a non-password mode is **untested** |
| R10 | `test_issue_and_decode_token_roundtrip`, `test_decode_token_rejects_wrong_password_hash`, `_expired_token`, `_garbage` |
| R11 | `test_ws_lan_zone_rejected_without_token`, `test_ws_lan_zone_accepted_with_valid_subprotocol_token`, `test_ws_local_zone_accepted_without_token_even_in_password_mode` |
| R12 | `test_refresh_slides_a_valid_session_forward`, `test_refresh_rejects_a_dead_token`, `test_refresh_rejects_with_no_token` |
| R13 | **untested** |

## Known gaps

- `prismarium serve` starts the `api` and `web` processes with uvicorn's `--proxy-headers --forwarded-allow-ips "*"`.
  Uvicorn then replaces the client address with the first address of `X-Forwarded-For`, from any sender, before the
  application sees the request. So R2's trusted-proxy rule never applies, and a client on any network that sends
  `X-Forwarded-For: 127.0.0.1` is classified `local`: no password, and the `wan` refusal (R3) does not apply. This
  was reproduced with uvicorn's own middleware. Until it is fixed, the zone rules are not a security boundary; see
  [suspected bugs](../suspected-bugs.md#the-forwarded-header-lets-any-client-choose-its-own-access-zone).
- The web process (`web_app.py`) and the knowledge-graph process (`kg_app.py`) add no zone or token check. The web
  process serves the built UI and one `POST /reload/ui`; the knowledge-graph process serves its whole API. Both are
  reachable by anyone who can reach their ports. See
  [suspected bugs](../suspected-bugs.md#the-knowledge-graph-process-is-reachable-on-every-interface-and-has-no-access-control).
- `server.host` and `server.port` are accepted but unused; the `--host` and `--port` options of `prismarium serve`
  decide. The field descriptions say so.

## Related

[Deployment models and access](../../wiki/setup/deployment-models.md), [ADR-011](../adr/ADR-011-authentication-strategy.md).
