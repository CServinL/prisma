# Status, logs and the home page

- **Status:** implemented
- **Verified against code:** `main` at `d16891d`; read `/status`, `/logs`, `/home`, `/render` and `/chats` in
  `server/app.py`, `server/log_setup.py`, `server/access_log.py`, the supervisor's logging setup and the web
  process's UI-development routes. Ran `GET /logs` once to check the file it reads (see Known gaps). Checked against
  `tests/unit/server/test_ui_watcher_logic.py` and the other server tests that touch these routes.

## Goal

Let the operator see what the server is doing, from a browser or a script, without a shell on the host: whether each
part is healthy, what it logged, and a first page that is useful when the vault is new.

## Requirements

**Status**

- **R1.** `GET /status` returns, in one object: `online`; `config` as `{ok, error}`; `pending_jobs`, the number of
  review and duplicate-detection jobs that are pending or running; `knowledge_graph` (the indexer's status, see
  [Knowledge-graph indexer](knowledge-graph-indexer.md), R15); `chroma` (the semantic index's status); `vault` with
  its root and the number of notes, sources, chats and streams; `zotero`; `llm_backend`; `resources` and
  `processes` from the supervisor; and `chat_config` with the provider, model and pool.
- **R2.** A part that cannot be read does not make `/status` fail: a vault that cannot be listed reports zero counts,
  Zotero that cannot be probed reports nothing, and a supervisor that cannot be reached gives empty `resources` and
  `processes`.
- **R3.** `llm_backend` is `{provider, reachable}` for the `ollama` and `llama_cpp` providers, with `reachable`
  false when the probe raises, and absent for a cloud provider.
- **R4.** `GET /health` answers `{status: "ok", online}` and needs no authentication; the web process has its own
  `/health` that answers `{status: "ok"}`.

**Logs**

- **R5.** The server writes `server.log` (everything the server logs, also to the console) and one file each for
  `access`, `maintenance`, `ollama`, `activity`, `chroma` and the knowledge graph under
  `~/.local/share/prismarium/logs/`, and the supervisor writes `supervisor.log` there. Each rotates at 5 MiB and keeps
  three older files. Each stream also has its own log, `streams/<slug>.log`, rotating at 2 MiB with five older files.
- **R6.** The access log records one line per request: method, path, status and milliseconds.
- **R7.** `GET /logs?concern=&slug=&n=` returns `{path, lines, total}`: the last `n` lines (default 200, 1 to 5000)
  of the log named by `concern` (`server`, `access`, `maintenance`, `ollama`, `activity`, `chroma`, `kg`,
  `supervisor`, or `stream`). An unknown concern is 400; `stream` without a `slug` is 400; a log that does not exist
  yet gives no lines.

**Home and small routes**

- **R8.** `GET /home` renders `notes/home.md` when it exists. Otherwise it renders a welcome page with the number of
  sources, notes and chats and links to up to five recently changed notes and sources, or a prompt to create a note or
  run a stream when there are none.
- **R9.** `POST /render` renders the Markdown in the request as sanitized HTML (see
  [Rendering](rendering-and-safety.md)) and changes nothing. `POST /chats` creates a chat; an empty title becomes
  `Chat — <date and time>`.
- **R10.** When the web process runs with UI development enabled, it rebuilds the UI when files under `ui/src`
  change, and `GET /ui/dev/version` returns `{version, building}` so an open page can reload itself.

## Non-goals

Metrics, alerts, log shipping, and log levels per request.

## Interfaces

- Routes: `GET /status`, `GET /health`, `GET /logs`, `GET /home`, `POST /render`, `POST /chats`,
  `GET /ui/dev/version` (web process).
- Files: the logs named in R5.
- Command: `prismarium status` checks the same things from a terminal; see the [CLI reference](../../wiki/reference/cli.md).

## Acceptance

| Requirement | Test |
|---|---|
| R1 | **untested**: no test calls `GET /status` |
| R2, R3 | **untested** |
| R4 | `test_health_always_reachable_regardless_of_zone` for the API's route |
| R5, R6 | **untested** |
| R7 | **untested** |
| R8 | **untested** |
| R9 | `test_create_chat_falls_back_to_auto_title_for_whitespace_only_title`; `POST /render` is **untested** |
| R10 | `test_src_hash_*`, `test_watcher_increments_version_on_change`, `test_watcher_no_build_when_unchanged`, `test_dev_version_endpoint_initial`, `test_dev_version_endpoint_reflects_state` |

## Known gaps

- `GET /logs` with `concern=stream` builds the file name from `slug` without checking it, so a slug containing `../`
  reads any file whose name ends in `.log` on the host; see
  [suspected bugs](../suspected-bugs.md#get-logs-reads-any-log-file-through-the-stream-slug).
- `config.ok` in `/status` is almost always true: loading an invalid configuration file falls back to the defaults
  without raising; see [suspected bugs](../suspected-bugs.md#an-invalid-config-file-silently-resets-every-setting).

## Related

[Process supervision and reload](supervision-and-reload.md), [Access control](access-control.md),
[Compute pools](compute-pools.md).
