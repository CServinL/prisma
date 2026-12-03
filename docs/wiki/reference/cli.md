# CLI Reference

The CLI is deliberately minimal — it only covers what can't be an HTTP call
(starting the server, checking readiness before/without one running, and
bootstrapping auth). Everything else — literature review, research streams,
Zotero library management — is API-only. See "Everything else is the API" below for
the exact routes.

All commands follow the pattern: `prismarium [COMMAND] [SUBCOMMAND] [OPTIONS]`

---

## `prismarium serve`

Start Prismarium: a supervisor process managing the API, Web, ChromaDB, and
knowledge graph server processes independently (see ADR-012). A crash in
any one of them no longer takes down the others.

```bash
prismarium serve [OPTIONS]
```

| Option | Default | Description |
|--------|---------|-------------|
| `--host` | `127.0.0.1` | Bind address |
| `--port` | 8765 | API port |
| `--web-port` | 8766 | Web (UI) port |
| `--chroma-port` | 8767 | ChromaDB server port |
| `--kg-port` | 8768 | Knowledge graph server port |
| `--supervisor-port` | 8760 | Supervisor control port (loopback only) |
| `--reload` | false | Auto-reload the API on code changes (dev only) |

---

## `prismarium status`

Check system status and readiness — the one diagnostic that has to run
outside the API, since it checks whether the config file, dependencies, and
network are even in a state where `prismarium serve` would succeed.

```bash
prismarium status [--verbose]
```

Checks: internet connectivity, config loaded, pending write queue, Zotero
Web API credentials + reachability, dependencies, Ollama/LLM reachable.

---

## `prismarium reload-config`

Diffs the config currently loaded by the server against what's now on disk,
and reloads only the subsystems whose section actually changed — vault,
Zotero, retrieval/Chroma, chat — plus the supervisor's `compute_pools`
(always, since that reload is already cheap/idempotent). No restart, no
lost in-flight leases or connections for anything that didn't change.

```bash
prismarium reload-config [--port PORT]
```

Backed by `POST /reload` (see `prismarium/services/config_reload.py` for which
sections are tracked and why — most config is read fresh per request
already and needs no reload at all). Prints which sections changed and
which subsystems got reloaded.

---

## `prismarium auth`

### `prismarium auth hash-password`

Prompts for a password (hidden, confirmed twice) and prints its bcrypt
hash. Paste the output into `~/.config/prismarium/config.toml` under
`server.auth.password_hash`, and set `server.auth.mode = "password"` (ADR-011).
This can't be an API call — the server has no password configured yet when
you run it, and you wouldn't want to send a plaintext password over the
network just to get its hash locally.

```bash
prismarium auth hash-password
```

---

## `prismarium schema export`

Regenerates `schemas/*.schema.json` (committed JSON Schema for every
persisted `VersionedModel` — `Chat`, `Note`, `Source`, etc.) from the
current Pydantic models (ADR-019). Run and commit the result whenever a
persisted model's shape changes; `tests/unit/storage/test_schema_export.py`
fails the build otherwise (drift check against the committed files).

```bash
prismarium schema export
```

---

## One-time migrations

Both dry-run by default (report only, write nothing) — pass `--apply` to
actually write.

### `prismarium migrate-chats-to-sess`

Converts `vault/chats/*.md` (markdown transcript + embedded `prismarium:meta`
JSON comment, the pre-ADR-019 format) to pure-JSON `.sess` files. In
practice this rarely needs running by hand — `Chat`'s `VersionedModel`
migration chain upgrades an old file lazily on load — but this command lets
you upgrade an entire vault up front instead.

```bash
prismarium migrate-chats-to-sess [--vault PATH] [--apply] [--remove-md]
```

`--remove-md` (only with `--apply`) deletes the source `.md` once its
`.sess` is written successfully; kept by default.

### `prismarium backfill-source-metadata`

Re-fetches `journal`/`volume`/`issue`/`pages`/`publisher`/`item_type` from
Zotero for Sources imported before those fields existed on `Source`
(ADR-020's APA citation formatting), using each Source's already-stored
`zotero_key`.

```bash
prismarium backfill-source-metadata [--vault PATH] [--apply]
```

---

## Everything else is the API

Research streams, literature review, and Zotero library management have no CLI
commands. Use the API directly (curl, the UI, or your own script):

| Task | API route |
|---|---|
| Generate a literature review | `POST /review` (poll `GET /review/{job_id}`) |
| Create a stream | `POST /streams` |
| List streams | `GET /streams` |
| Show a stream | `GET /streams/{slug}` |
| Run a stream now | `POST /streams/{slug}/run?force=true` |
| Zotero connection status | `GET /zotero/status` |
| Find duplicates in the Zotero library, and delete the extra copies unless `dry_run=true` | `POST /maintenance/deduplicate` (poll `GET /maintenance/deduplicate/{job_id}`) |
| Zotero library statistics | `GET /zotero/stats` |
| Replay the local pending-write queue (nothing fills it today) | `POST /zotero/sync-pending` |

---

## Environment Variables

| Variable | Description |
|----------|-------------|
| `PRISMARIUM_CONFIG` | Path to the config file; takes priority over the default locations |
| `PRISMARIUM_CORS_EXTRA_ORIGINS` | Comma-separated extra origins (`scheme://host:port`) the API accepts, for deployments where the web UI is served from a different host or port than the API |

API keys are not read from fixed variable names: the config names the variable to read
(`api_key_env`, `library_id_env`), so any name works.

---

## Exit Codes

`prismarium status` exits `0` when every check passes and `1` otherwise. Other commands exit `0`
on success and `1` on an error they report, such as an unreachable API or an empty password.
Invalid usage (unknown option or command) exits `2`, as for any Click-based CLI.
