# Offline mode and the write queue

- **Status:** partly implemented; the queue is built and tested but nothing fills it
- **Verified against code:** `main` at `d16891d`; read `connectivity.py`, `storage/pending_queue.py`,
  `services/backoff.py`, and every place that reads the online flag, and checked against
  `tests/unit/test_connectivity.py` and `tests/unit/storage/test_pending_queue.py`

## Goal

Know whether the server can reach the internet, refuse work that needs it instead of hanging, and keep Zotero writes
that could not be made so they can be replayed later without creating duplicates.

## Requirements

**Connectivity**

- **R1.** The server counts itself online when it can open a TCP connection to `1.1.1.1:53` within 3 seconds. The
  monitor makes this check once when it starts and again every 30 seconds; it assumes offline until the first check
  succeeds. Importing the module starts nothing; the monitor starts on first use.
- **R2.** A change of state calls every registered callback with the new state; a callback that raises is logged and
  does not stop the others or the monitor.
- **R3.** `GET /health` and `GET /status` report `online`. `prismarium status` reports it. A literature review that
  needs an internet source refuses to start while offline (see [Literature review](literature-review.md), R4), and
  `POST /zotero/sync-pending` is 503 while offline when there is anything queued.

**The queue**

- **R4.** The queue is a JSON file, `./data/pending_writes.json` relative to the server's working directory, holding
  `{version, actions}`. Each action has an id, a type, a timestamp, its data, an optional collection key, an attempt
  count and the last error. A file that cannot be parsed, or has no `actions`, becomes an empty queue.
- **R5.** `enqueue(type, data, collection_key)` appends an action and writes the file at once. The types are
  `save_paper`, `create_collection` and `add_to_collection`.
- **R6.** `flush(client)` tries each action in order. A `save_paper` whose DOI, or whose normalized title, already
  matches an item in Zotero is dropped and counted as done: Zotero wins. Otherwise the action counts one attempt and
  is carried out; success removes it, failure keeps it with the error, and an unknown type fails. An action that has
  already used three attempts is dropped with a warning when the next flush meets it. `flush` returns the number
  that succeeded and the number that failed.
- **R7.** A failed Zotero lookup during that duplicate check does not stop the write.

**Retrying**

- **R8.** `retry_with_backoff(attempt, is_success, max_wait, base_delay, max_delay, jitter)` calls `attempt` at
  least once, then again after delays that start at 0.25 s, double up to 2 s and vary by ±20 %, until it succeeds or
  `max_wait` (default 10 s) has passed, and returns the last result either way. Compute leases use it
  (see [Compute pools](compute-pools.md), R13).

## Non-goals

Queuing anything other than Zotero writes, working offline in the browser (that is the PWA's job), and detecting a
partial outage such as a source that is down while the internet is up.

## Interfaces

- Python: `connectivity.monitor`, `PendingWriteQueue`, `retry_with_backoff`.
- Routes: `GET /health`, `GET /status`, `POST /zotero/sync-pending`.

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_returns_true_when_socket_connects`, `test_returns_false_on_oserror`, `test_initial_state_before_start`, `test_start_probes_and_sets_is_online_true`, `_false`, `test_start_launches_daemon_thread`, `test_start_idempotent`, `test_does_not_start_on_construction`, `test_starts_on_first_attribute_access`; the interval and host are **untested** |
| R2 | `test_callbacks_fired_on_status_change`, `test_callback_exception_does_not_propagate`, `test_on_change_registers_callback` |
| R3 | the route behavior is covered in `test_zotero_routes.py` (`test_sync_pending_offline_returns_503`); `/health` and `/status` reporting `online` is **untested** |
| R4 | `test_corrupt_json_resets_to_empty_queue_instead_of_raising`, `test_json_missing_actions_key_resets_to_empty_queue` |
| R5 | `test_save_paper_dispatched` and its siblings exercise queued actions; the file write on enqueue is **untested** |
| R6 | `test_duplicate_doi_action_dropped_not_written`, `test_new_paper_is_written`, `test_empty_queue_returns_zeros`, `test_save_returns_none_raises_and_retains_action`, `test_create_collection_returns_none_raises_and_retains`, `test_unknown_action_type_is_dropped_as_failure`, `test_exceeded_attempts_dropped`, `test_doi_match_returns_true`, `_title_match_returns_true`, `_case_insensitive` |
| R7 | `test_zotero_error_falls_through_to_write` |
| R8 | **untested**: there is no test file for it; its use in leases is covered in `test_lease_retries_a_denied_acquire_before_giving_up` |

## Known gaps

- Nothing adds an action to the queue and nothing flushes it at startup, so the queue stays empty in practice; see
  [suspected bugs](../suspected-bugs.md#the-offline-write-queue-is-never-filled-and-never-flushed-at-startup).
- The queue file path is relative to the working directory, so it moves with wherever the server was started.

## Related

[Zotero access, import and promotion](zotero-import.md), [Research streams](research-streams.md),
[Literature review](literature-review.md).
