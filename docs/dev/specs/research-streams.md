# Research streams

- **Status:** implemented
- **Verified against code:** `main` at `0447989`; read `stream_runner.py`, `streams_routes.py`,
  `search_agent.py` and `analysis_agent.py`, and checked against the tests listed below

## Goal

Keep a Zotero collection stocked with papers relevant to a standing query, without the user
repeating the search. Papers accumulate; a stream never removes what an earlier run accepted.

## Requirements

**The stream**

- **R1.** A stream is a vault node stored as `streams/<slug>.yaml` with `title`, `query`, `status`
  (`active`, `paused`, `archived`), `refresh_frequency` (`daily`, `weekly`, `monthly`, `manual`),
  `collection_key`, `total_papers`, `last_updated`, `next_update`, and optionally `description` and
  `tags`. See [Stream](../concepts/stream.md).
- **R2.** Creating a stream writes its file and does nothing else. It does not contact Zotero; the
  collection is created by the first run.
- **R3.** A stream's slug is derived from its title and is unique among streams.
- **R4.** `PATCH` changes `title`, `query`, `description`, `status`, `refresh_frequency` and `tags`;
  `DELETE` removes the stream's file and leaves its Zotero collection untouched. An unknown slug
  is a 404.

**Scheduling**

- **R5.** About 30 seconds after the server starts, and then every 5 minutes, the scheduler runs
  every stream whose status is `active`, whose frequency is not `manual`, and whose `next_update`
  is empty or not in the future. Streams run one after another, and a failure in one does not stop
  the others.
- **R6.** `POST /streams/{slug}/run` runs one stream. Unless `force=true`, a stream whose
  `next_update` is in the future is skipped and the result says it is not due.

**A run**

- **R7.** Each source in `search.sources` is checked first. A source that fails is skipped and
  listed in `sources_skipped`. If none is available the run stops with the error
  `all sources failed preflight`.
- **R8.** The internet sources are searched with the stream's query and `search.default_limit`.
  Results are validated and those under `search.min_confidence_score` are dropped. Across sources,
  a paper is kept once when it shares an `arxiv_id`, a DOI, a normalized title, or at least five
  title word-stems with one already kept.
- **R9.** When Zotero is available the run ensures a collection named after the stream exists and
  stores its key in `collection_key`.
- **R10.** The Zotero library is searched with the query and the same limit. Items not already in
  the collection are filtered and judged for relevance (R12, R13); relevant ones are added to the
  collection.
- **R11.** Each internet result is compared with the collection using the five-level duplicate
  cascade, and one already in the collection is skipped. A paper already in the library is reused; any
  other is saved to the library with no tags. Saving happens before the relevance check, so a
  relevant-looking paper stays bookmarked even when this stream rejects it.
- **R12.** Before any LLM call, a candidate is dropped unless its title shares at least two
  significant word-stems with the query. The filter is off when the query has fewer than two.
- **R13.** The remaining candidates are judged in batches by the LLM against the query. Relevant
  ones are added to the stream's collection; irrelevant ones stay in the library but not in the
  collection. If the LLM fails for a batch, that batch is accepted.
- **R14.** A relevance verdict is per stream: a paper in another stream's collection is still a
  candidate for this one. A new stream therefore treats library items found by older streams as
  ordinary candidates, judges each against its own query, and the same item may sit in several
  collections.
- **R15.** A run never removes an item from a collection.
- **R16.** After a run, `total_papers` grows by the number saved, `last_updated` is now, and
  `next_update` is now plus 1, 7 or 30 days, or empty for `manual`.
- **R17.** The result reports `papers_found` (internet and library results), `papers_saved`,
  `papers_skipped_llm`, `sources_used`, `sources_skipped` and `errors`.

**Without Zotero**

- **R18.** When Zotero is not available no collection is created and nothing is saved. The result
  carries the error "papers found but not saved", and writes are not queued for later.

## Non-goals

- Tagging saved papers. Streams save without tags; the tagging model in
  [SmartTag](../concepts/smart-tag.md) is not built.
- Writing to the vault. Sources enter the vault only by deliberate import
  (`POST /zotero/import/{key}`).
- Per-paper summaries during a run. Those belong to the literature review.

## Interfaces

| Interface | |
|---|---|
| `POST /streams`, `GET /streams`, `GET /streams/{slug}`, `GET /streams/{slug}/view`, `PATCH /streams/{slug}`, `DELETE /streams/{slug}`, `POST /streams/{slug}/run?force=` | the API |
| `streams/<slug>.yaml` | storage |
| `search.sources`, `search.default_limit`, `search.min_confidence_score`, `analysis.nltk_dedup_sensitivity` | configuration |
| WebSocket progress and `vault_change` messages | UI updates |

## Acceptance

| Requirement | Test |
|---|---|
| R2, R4 | `tests/unit/server/test_streams_routes.py` — create, list, get, patch, delete, not found |
| R3 | none found |
| R5 | `tests/unit/services/test_stream_scheduler_and_run.py` — skips paused, archived, manual and not-yet-due; runs overdue and never-run; mixed; continues after an error |
| R6 | `test_not_due_skips_without_force`, `test_force_bypasses_not_due` |
| R7 | `test_all_sources_fail_preflight`, `test_reports_skipped_sources` |
| R8 | `tests/unit/agents/test_search_agent.py::test_deduplicate_papers`; confidence: `tests-sets/e2e/test_stream_flow.py` |
| R9, R10 | `test_library_search_source_saves_relevant_existing_item` |
| R11 | `test_dedup_skips_paper_already_in_collection`, `test_saves_relevant_new_paper_via_zotero_online` |
| R12 | `test_stream_scheduler_and_run.py` |
| R13 | `test_llm_relevance_check_rejects_paper`; failing LLM accepts the batch: none found |
| R16, R17 | `test_updates_stream_metadata_after_run` |
| R18 | `test_zotero_offline_finds_but_does_not_save` |

## Known gaps

- A run during a Zotero outage still advances `next_update`, so a weekly stream waits another week
  with nothing saved. See [suspected bugs](../suspected-bugs.md).
- The offline write queue is never filled, so R18's "not queued" is the actual behavior and not a
  choice recorded anywhere else. See [suspected bugs](../suspected-bugs.md).

## Related

[Stream](../concepts/stream.md), [ZoteroCollection](../concepts/zotero-collection.md),
[ZoteroItem](../concepts/zotero-item.md); ontology axioms 2, 4, 12, 13, 14 and 15;
[ADR-007](../adr/ADR-007-research-streams-architecture.md). The user-facing description is
[Research streams](../../wiki/using/streams.md).
