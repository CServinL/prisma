# Search

- **Status:** implemented
- **Verified against code:** `main` at `d16891d`; read `server/search_routes.py`, `services/chroma_service.py`,
  and `ollama_deep_search` in `services/knowledge_graph_client.py`, and checked against
  `tests/unit/server/test_search_routes.py` and `tests/unit/services/test_chroma_service.py`

## Goal

Find the notes and papers in the vault that answer a question: quickly by words, and by meaning when words do not
match. Search reads the vault; it never changes it.

## Requirements

**Keyword search**

- **R1.** `GET /search?q=` requires a non-empty `q`. It returns at most 30 results, each `{slug, title, excerpt,
  score}`, best first. A query with no usable terms returns an empty list.
- **R2.** Only Markdown files in the vault are searched (`.md`; hidden and build directories are skipped). A file
  that cannot be read is skipped.
- **R3.** The query is split on whitespace, lower-cased and stripped of double quotes. A file scores one point per
  term found in its text, four more per term found in its title, three more when every term is found, and half a
  point per word-stem it shares with the query (title plus the first 500 characters of the text). A file scoring zero
  is not returned.
- **R4.** The excerpt is the first line, trimmed to 200 characters, that contains any term, or empty.
- **R5.** The title is the node's title, or the file name when the node cannot be parsed.
- **R6.** The index is rebuilt at search time: a file is re-read only when its modification time changed, and
  deleted files are dropped.

**Deep search**

- **R7.** `GET /search/deep?q=` requires a non-empty `q`. It combines the knowledge graph's ranking with the semantic
  index and returns `{slug, title, excerpt, score, reason}`. No language model is called.
- **R8.** Candidates come from the top 30 knowledge-graph nodes (scores divided by the highest) and from the semantic
  index's top results; a file in both keeps the higher score. The best 15 files are kept, each file once.
- **R9.** Each result's score is raised by 0.05 per word-stem its title or first 500 characters share with the
  query. The title is the node's, falling back to the slug; the excerpt is the first 200 characters of the body.
- **R10.** When that produces nothing, the result falls back to the graph's ranked nodes, padded with keyword
  results at 30 % of their score, cut to 20. When the graph has nothing either, the result is keyword search alone,
  cut to 20.

**Semantic index**

- **R11.** The semantic index holds an embedding per chunk of each Markdown file, except files under `chats/`. A
  chunk is at most about 200 tokens (4 characters each), split at sentence and paragraph boundaries.
- **R12.** Embeddings come from the configured provider: Ollama's `/api/embed`, or an OpenAI-compatible
  `/v1/embeddings` when the provider is `llama_cpp`. A failure returns nothing and skips that file.
- **R13.** 20 seconds after start the whole vault is scanned; afterwards files changed on disk are re-embedded
  within a minute. A file is skipped when its modification time equals the one recorded in the manifest, and a
  deleted file's chunks are removed.
- **R14.** Indexing needs a compute lease from the supervisor. When none is granted the scan or batch is skipped
  and the files are retried on the next cycle; deletions never wait for a lease.
- **R15.** A query is embedded with interactive priority, matched against the chunks, and each file takes its best
  chunk's cosine similarity as its score. Files scoring under 0.5 are dropped, so a topic the vault does not cover
  returns nothing.
- **R16.** When the embedding model in use differs from the one the index was built with, the index is not used:
  queries return nothing and files are not re-embedded.

## Non-goals

Searching attachments (PDF, HTML) directly, phrase or boolean syntax, per-user result filtering, and relevance
feedback.

## Interfaces

- Routes: `GET /search`, `GET /search/deep`. The chat tools `search_vault` and `recall` use the same indexes.
- Configuration: `[retrieval]` (provider, model, host), the compute pools.
- Files: the Chroma store and its manifest; see [suspected bugs](../suspected-bugs.md) for where the manifest lives.

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `TestSearch` in `test_search_routes.py`: empty vault, body match, no-match, non-empty `q`; the 30-result cap is **untested** |
| R2, R4, R5, R6 | **untested** |
| R3 | `test_title_match_scores_higher_than_body_only_match`; the other weights are **untested** |
| R7, R10 | `test_uses_ollama_results_when_available` (the name is out of date: no Ollama call is involved), `test_falls_back_to_graph_ranked_nodes_when_ollama_empty`, `test_falls_back_to_text_search_when_graph_not_built` |
| R8, R9 | **untested** |
| R11 | `test_chunk_markdown_*`, `test_full_index_skips_chats_directory` |
| R12 | `test_embed_texts_*`, `test_upsert_file_skips_on_embedding_failure` |
| R13 | `test_upsert_file_skips_when_mtime_unchanged`, `test_delete_file_removes_from_manifest`, `test_loop_requeues_the_batch_when_a_cycle_raises`, `test_process_incremental_*` |
| R14 | `test_full_index_skips_when_lease_denied`, `test_process_incremental_requeues_files_when_lease_denied`, `test_process_incremental_deletion_unaffected_by_lease_denial` |
| R15 | `test_query_returns_ranked_file_scores`, `test_query_drops_hits_below_relevance_floor`, `test_query_leases_with_interactive_priority`, `test_query_empty_collection_returns_empty` |
| R16 | `test_check_embedding_model_*`, `test_query_returns_empty_without_embedding_when_mismatched`, `test_upsert_file_skips_when_mismatched` |

## Known gaps

- A file that becomes shorter keeps its old trailing chunks in the semantic index; see
  [suspected bugs](../suspected-bugs.md#a-shortened-file-keeps-its-old-chunks-in-the-semantic-index).
- The docstring of `GET /search/deep` said that Ollama reasons over the graph; no model is involved.

## Related

[Knowledge graph indexer](knowledge-graph-indexer.md), [Chat](chat.md), [ADR-009](../adr/ADR-009-hybrid-retrieval-architecture.md).
