# Vault sync

- **Status:** implemented (server side)
- **Verified against code:** `main` at `d16891d`; read `server/sync_routes.py`, `services/sync_orchestrator.py`,
  and the `/ws` endpoint and its message handling in `server/app.py`, and checked against `test_sync_routes.py`,
  `test_sync_orchestrator.py`, `test_sync_ws_messages.py` and `test_vault_sync.py`. The desktop client's side is
  specified in its own repository and was not read here.

## Goal

Let the desktop app keep an editable local copy of the vault that stays in step with the server, without either
side overwriting a change the other made. The server decides what happens to each file.

## Requirements

**Synced files**

- **R1.** The synced set is every `.md` file in the vault plus every `streams/*.yaml`. Nothing else is synced:
  chats (`.sess`), attachments and the index data are not.
- **R2.** A sync path is relative to the vault root. A path that is absolute, contains `..`, lies in a hidden or
  reserved directory, escapes the vault through a symbolic link, or has another extension is refused with 403.

**HTTP**

- **R3.** `GET /sync/manifest` lists `{path, mtime, size}` for the synced set. `GET /sync/file?path=` returns
  `{path, body, mtime}`, 404 when the file does not exist.
- **R4.** `PUT /sync/file` with `{path, body, expected_mtime}` writes the file and returns its new mtime. When the
  file already exists, the write is refused with 409 unless `expected_mtime` equals the file's mtime to within a
  millisecond; the 409 body carries the server's `body` and `mtime`. A path that does not exist yet needs no
  `expected_mtime`. The write goes through a temporary file.
- **R5.** `DELETE /sync/file?path=` removes the file.
- **R6.** After a successful `PUT` or `DELETE` the index is marked stale, the client's baseline is updated (R10),
  and every connected client except the sender receives a `vault_change` message with action `sync_write` or
  `sync_delete`. The sender is identified by the `X-Sync-Client-Id` header.

**WebSocket**

- **R7.** A client that connects to `/ws?client_id=<id>` takes part in sync: the server immediately asks it for its
  manifest with `{"type": "request_manifest"}`. A connection with no `client_id` only receives `vault_change`
  broadcasts and sends nothing the server acts on.
- **R8.** The client answers with `manifest_response` (its files as `{path, hash, mtime}`, entries that fail
  validation ignored) and later reports `file_changed {path, hash, mtime}`, `file_deleted {path}` and
  `file_synced {path, hash, mtime}`. A malformed message is dropped, with a log line for the three live kinds.
- **R9.** For each path the server compares three states by content hash, never by mtime: the server's file, the
  client's file and the baseline, the last state both sides were confirmed to have. It decides:

  | Server | Client | Baseline | Decision |
  |---|---|---|---|
  | same as client | | | nothing |
  | exists, differs | exists | equals server | ask the client to push its version |
  | exists, differs | exists | equals client | push the server's version to the client |
  | exists, differs | exists | neither or none | ask the client to push (the `PUT` then settles it, R4) |
  | exists | missing | equals server | **delete the file on the server** |
  | exists | missing | otherwise | push to the client |
  | missing | exists | equals client | tell the client to delete it |
  | missing | exists | otherwise | ask the client to push |

- **R10.** The baseline is kept per client in server memory. It is set when a path is found identical on both
  sides, when `file_synced` arrives, when a client's `PUT` succeeds, and when a `file_changed` needs no action; it
  is cleared for a path when the file is deleted on either side. It does not survive a server restart, and with no
  baseline the table above never deletes anything on the server.
- **R11.** Decisions are carried out as: ask to push, `{"type": "request_file", "path"}`; push to the client,
  `vault_change` with `sync_write`; tell the client to delete, `vault_change` with `sync_delete`; delete on the
  server, which removes the file, marks the index stale and broadcasts `sync_delete` to the other clients.
- **R12.** A `file_changed` or `file_deleted` for one path is decided with the same table, using only that path. When
  there is nothing to do the server records the baseline and answers `{"type": "ack", "path"}`.

## Non-goals

Merging two edits of one file, syncing chats or attachments, syncing between more than one server, and
authenticating a client separately from the access zone (see [Access control](access-control.md)).

## Interfaces

- HTTP: `GET /sync/manifest`, `GET`, `PUT` and `DELETE /sync/file`; header `X-Sync-Client-Id`.
- WebSocket: `/ws?client_id=`, with the messages named above.
- Related files: `services/sync_orchestrator.py` (the pure decision table), `services/vault.py`
  (`list_md_manifest`, `read_by_path`, `write_by_path`, `delete_by_path`).

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_manifest_lists_written_files`, `test_list_md_manifest_includes_stream_yaml`, `test_yaml_outside_streams_dir_rejected`, `test_non_yaml_inside_streams_dir_rejected`, `test_non_md_extension_rejected` |
| R2 | `test_put_path_traversal_rejected`, `test_path_traversal_rejected`, `test_reserved_dir_rejected`, `test_resolve_within_root_rejects_symlink_escape` |
| R3 | `test_manifest_empty_vault`, `test_get_file_roundtrip`, `test_get_missing_file_404` |
| R4 | `test_put_conflicting_mtime_returns_409_with_server_state`, `test_put_new_but_server_already_has_file_conflicts`, `test_put_matching_expected_mtime_succeeds`, `test_put_one_ulp_off_expected_mtime_still_succeeds`, `test_put_new_file_creates_and_broadcasts` |
| R5 | `test_delete_file_removes_and_broadcasts` |
| R6 | `test_put_echoes_exclude_client_id_from_header`, `test_put_with_client_id_updates_baseline`, `test_put_without_client_id_does_not_touch_baseline`, `test_delete_with_client_id_clears_baseline` |
| R7 | **untested** (the `/ws` handler has no test) |
| R8 | `test_sync_manifest_file_entry_*`, `test_file_changed_msg_*`, `test_file_deleted_msg_*`, `test_file_synced_msg_*` (message shapes only) |
| R9 | `test_diff_manifest_single_path_decision`, `test_multiple_paths_are_each_diffed_independently` |
| R10, R11, R12 | **untested** (the dispatch code in `app.py` is not exercised) |

## Known gaps

- When both sides changed a file and the baseline matches neither, only the mtime check in R4 stands between the
  client's push and the server's edit; there is no merge.
- A file missing on the client is deleted on the server whenever the baseline says both once had it (R9). A client
  that reconnects with the same `client_id` and an emptied local copy, while the server has kept that client's
  baseline in memory, therefore removes those notes from the vault.

## Related

[Vault and nodes](vault-and-nodes.md), [Access control](access-control.md), [ADR-010](../adr/ADR-010-transport-layer-strategy.md).
