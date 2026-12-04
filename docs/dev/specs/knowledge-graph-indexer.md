# Knowledge-graph indexer

- **Status:** implemented
- **Verified against code:** `main` at `d16891d`; read `services/knowledge_graph_service.py` (indexing, state and
  tracking; the query and cache methods only in outline) and `server/kg_app.py`, ran one probe for R7, and checked
  against `tests/unit/services/test_knowledge_graph_service.py`

## Goal

Turn the vault's text into a graph of entities and relationships, kept current as notes change, so search can rank
by structure and the chat can be primed with what the vault is about. The graph is derived: the Markdown files are
the source of truth, and the whole graph can be dropped and rebuilt.

## Requirements

**What is indexed**

- **R1.** The indexer runs in its own process (`kg`, port 8768), the only process that opens the Kùzu database. It
  indexes the files whose extension is in `kg.index_extensions` (default `.md`), skipping hidden and build
  directories. Files in `chats/` are indexed with trust tier `chat`; see R14.
- **R2.** A file's trust tier comes from its front-matter `type`: `source`, `note` or `chat`; a `stream` is
  `note`, and a file that cannot be read or has an unknown type is `note`.

**Extraction**

- **R3.** A file is split into sections of at most `kg.token_budget` tokens (default 1000, a token being four
  characters), so no file is too large to index. Before splitting, escape sequences such as `\x41` and `A` are
  stripped, and paragraphs that are flattened number tables, reference lists or feature catalogs are removed.
- **R4.** Each section is sent to the configured model wrapped as untrusted content, asking for at most
  `kg.max_entities` (default 15) entities and `kg.max_relationships` (default 20) relationships, with a validated
  structured reply that is retried on a malformed answer. Up to `kg.extraction_concurrency` (default 3) sections run
  at once; each needs a compute lease.
- **R5.** Entities are upserted by id with their source file, location, trust tier and author; relationships by
  `(relation, source file)` with confidence, a confidence score (default 0.5) and a weight (default 1.0). A score or
  weight of exactly `0.0` is kept.
- **R6.** When one section fails (lease denied, connection error, truncated output, retries exhausted), no further
  section of that file is started, and the file is queued to be retried at the next cycle.
- **R7.** A file counts as indexed only when every section succeeded; the tracking record then stores its content
  hash and the model that produced it. A section that legitimately finds nothing counts as success. A file whose hash
  is unchanged is not extracted again.
- **R8.** Re-extracting a changed file adds the entities and relationships of the new text. It does not remove those
  of the old text; see Known gaps.

**Keeping current**

- **R9.** 20 seconds after start the whole vault is scanned; then every 60 seconds the files the filesystem watcher
  flagged are processed. A deleted file's entities and tracking record are removed. A renamed file's rows are
  relabeled to the new path without a model call, unless the old path was never indexed, in which case the new file
  is extracted normally.
- **R10.** A failed cycle does not stop the loop and loses nothing: its batch is queued again.
- **R11.** `mark_stale` marks the index stale ahead of the watcher, but only for a path the indexer would index, and
  never while it is indexing. A cycle that finds nothing to change still clears `stale`.
- **R12.** `taint_file` removes one file's tracking record and queues it, so it is extracted again on the next cycle.
  `drop_index` stops dispatching new work, waits for calls in flight, clears the graph and the tracking records and
  caches, and starts a fresh full index.
- **R13.** Chunks that could not be extracted are kept as dead letters on disk and counted; they can be listed and
  cleared.

**Reading**

- **R14.** Search, ranking, timelines and the derived lists (top entities, surprising connections, authors, vault
  health, suggested questions) exclude entities of trust tier `chat`, so chat transcripts never serve as a source of
  fact. The derived lists are caches, rebuilt after each change that altered the graph and read without a database
  query.
- **R15.** `GET /status` reports `state` (`stale`, `indexing`, `idle`), `last_indexed`, `last_error`, the current
  activity and file, section progress, `sync_total` and `sync_done` for a full scan, average section duration,
  retries and size, and the chunks dropped.

## Non-goals

Extracting from images or PDFs directly (a PDF is indexed through its Markdown companion), editing the graph by
hand, and sharing the database between processes.

## Interfaces

- Process: `kg` on port 8768; the API reaches it through `KnowledgeGraphClient`.
- Routes (kg process): `/health`, `/status`, `/mark_stale`, `/drop_index`, `/taint_file`, `/list_dead_letters`,
  `/clear_dead_letters`, `/entities_for_file`, `/search`, `/ranked_nodes`, `/query`, `/top_entities`, `/expand_node`,
  `/god_nodes`, `/surprising_connections`, `/authors`, `/suggest_questions`, `/graph_relevance`, `/vault_health`,
  `/timeline`, `/ollama_ready`.
- Configuration: `[kg]` (`max_output_fraction`, `max_entities`, `max_relationships`, `index_extensions`,
  `extraction_concurrency`, `token_budget`), the extraction model settings.
- Storage: Kùzu tables `Entity`, `RelatesTo`, `IndexedFile`; see [data models](../data-models.md).

## Acceptance

| Requirement | Test in `test_knowledge_graph_service.py` |
|---|---|
| R1 | `test_is_relevant_path_matches_watcher_exclusions`; running in a separate process is **untested** |
| R2 | `test_trust_tier_for_maps_node_type`, `test_trust_tier_defaults_to_note_when_unreadable` |
| R3 | `test_sanitize_escape_sequences_*`, `test_strip_*_paragraphs_*`, `test_extract_file_strips_*_before_chunking`, `test_extract_file_sanitizes_escape_sequences_before_calling_model` |
| R4 | `test_extraction_system_prompt_*`, `test_service_uses_configured_caps_in_its_system_prompt`; the untrusted wrapper and the concurrency limit are **untested** here |
| R5 | `test_extract_file_upserts_nodes`, `test_extract_file_upserts_edges`, `test_upsert_preserves_a_genuine_zero_*`, `test_upsert_still_defaults_*` |
| R6 | `test_extract_file_stops_remaining_sections_after_one_chunk_fails`, `test_extract_file_survives_extraction_call_raising` |
| R7 | `test_extract_file_skips_unchanged_content`, `test_extract_file_does_not_advance_manifest_when_lease_denied`, `test_extract_file_retries_after_connection_error_on_next_call`, `test_extract_file_advances_manifest_when_section_legitimately_finds_nothing` |
| R8 | `test_extract_file_reextracts_on_content_change` shows re-extraction only; that old entities survive is **untested** |
| R9 | `test_delete_file_removes_nodes`, `test_rename_file_*`, `test_process_pending_refreshes_caches_on_deletion_only_batch` |
| R10 | `test_loop_survives_a_failing_drain_cycle`, `test_drain_once_requeues_the_batch_when_processing_fails` |
| R11 | `test_mark_stale_*`, `test_process_pending_clears_stale_even_with_no_real_change` |
| R12 | `test_drop_index_clears_*`; `taint_file` is **untested** here |
| R13 | **untested** in this file |
| R14 | `test_search_excludes_chat_trust_tier`, `test_compute_top_entities_excludes_chat_trust_tier_on_either_endpoint`, `test_top_entities_returns_cached_slice_without_querying_kuzu`, `test_god_nodes_authors_vault_health_are_cache_only_reads` |
| R15 | `test_status_starts_stale`, `test_full_index_sets_idle_and_last_indexed`, `test_full_index_resets_sync_progress_when_done`, `test_extract_file_sets_activity_during_extraction` |

## Known gaps

- Entities and relationships of an earlier version of a file are never removed when it is edited; see
  [suspected bugs](../suspected-bugs.md#edited-files-keep-the-entities-extracted-from-their-old-text).
- The process listens on every interface; see
  [suspected bugs](../suspected-bugs.md#the-knowledge-graph-process-is-reachable-on-every-interface-and-has-no-access-control).

## Related

[Search](search.md), [Graph node](../concepts/graph-node.md), [ADR-013](../adr/ADR-013-native-knowledge-graph.md),
[ADR-016](../adr/ADR-016-chunking-and-structured-extraction-tooling.md).
