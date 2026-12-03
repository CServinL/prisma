# Deployment models and access

The API's authentication middleware classifies non-exempt requests into three zones.
The web and knowledge-graph processes do not install this middleware; password mode does not
protect those listeners, so restrict their network exposure separately.

| Zone | Source address | `mode = "none"` (default) | `mode = "password"` |
|---|---|---|---|
| Local | loopback (`127.0.0.1`, `::1`) | allowed | allowed |
| LAN | private address (`10.x`, `172.16–31.x`, `192.168.x`, `fc00::/7`) | **allowed, no login** | login required |
| WAN | anything else | rejected (403) | rejected (403) |

Three consequences:

- **The default configuration is open to everyone on the private network.** Set
  `mode = "password"` before binding Prismarium to anything other than loopback.
- **Public addresses are never served.** WAN access needs OIDC, which is not implemented
  ([ADR-011](../../dev/adr/ADR-011-authentication-strategy.md)); `mode = "oidc"` is refused when
  the config loads.
- **VPN address ranges count as WAN unless they are private.** For example Tailscale's IPv4
  range (`100.64.0.0/10`) is classified as WAN and rejected; a WireGuard network on `10.x`
  addresses is classified as LAN.

A container network can change the address Prismarium sees. Connections that pass through NAT or a
user-space proxy may arrive from a private gateway address (for example `172.17.0.1`), which is
a LAN address, so even requests from the host itself may not be in the local zone. Test from
each client and check which zone you get.

## Supported setups

### Server on a private network

Prismarium runs on an always-on Linux host with `mode = "password"`; your browsers and desktop
apps connect over the home or office network, or over a VPN that assigns private addresses.
This is the supported deployment.

### Remote host over a VPN or SSH tunnel

Reach a rented host through a VPN with private addressing. An SSH port forward to the host's
loopback arrives as a local-zone connection and is not asked for a password, so the SSH login
is the only protection. The local zone is also open to every user on the server host.

### Developer machine

Server and clients on one machine, all on loopback. For development only: the desktop app keeps
its own copy of the vault, so this gives you two copies.

## Reverse proxy and TLS

A proxy is needed for HTTPS. Browsers disable service workers, and with them the offline PWA, on
any origin other than `localhost` unless it is HTTPS.

`prismarium serve` currently starts Uvicorn with `--forwarded-allow-ips *`. Uvicorn can replace the
client address before authentication runs, so `server.trusted_proxies` does not prevent direct
callers from spoofing a local address and bypassing password checks. Restrict access to a trusted
ingress that sanitizes client-supplied forwarding headers, and block direct access to the listeners.
Do not rely on the zone rules above as a network security boundary without these restrictions.

The proxy must route requests to both the API port (`8765`) and the web port (`8766`), because
they are separate processes.

A tested proxy recipe is not documented yet.

## Configuration

```toml
[server]
trusted_proxies = ["127.0.0.1", "::1"]   # peers allowed to set X-Forwarded-For

[server.auth]
mode = "password"                # "none" | "password"
password_hash = "<hash>"         # from `prismarium auth hash-password`
session_ttl_hours = 720
```

The bind address and ports are options of `prismarium serve` (`--host`, `--port`, `--web-port`), not
of the config file. See the [configuration reference](../reference/configuration.md).
