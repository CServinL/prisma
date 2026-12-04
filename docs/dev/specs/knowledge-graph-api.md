# Knowledge-graph views and diagnostics

- **Status:** implemented
- **Verified against code:** `main` at `d16891d`; read `server/graph_routes.py`, `server/admin_routes.py` and the
  docstrings and limits of `services/kg_queries.py`; the Cypher of each query was not re-derived. Checked against
  `tests/unit/server/test_graph_routes.py`, `test_admin_routes.py` and `tests/unit/services/test_kg_queries.py`.

## Goal

Show what the knowledge graph has learned from the vault, in views a person or another program can use: the most
connected concepts, links no single paper makes, questions worth asking, who wrote what, and what is disconnected.
A second, diagnostic set of routes inspects and repairs the index.

## Requirements

**Views** (`/graph/*`, public)

- **R1.** `GET /graph/expand_node?id=&limit=` returns an entity's direct neighbours and the relationships to them, up
  to `limit` in each direction (default 100, at most 500). `id` is required and at most 512 characters.
- **R2.** `GET /graph/god_nodes?limit=` returns the most connected entities by number of relationships in either
  direction (default 15, at most 100), each with the documents that asserted its relationships and up to three
  sample relation names.
- **R3.** `GET /graph/surprising_connections?limit=` returns links between two entities that no single document
  states and whose concepts never appear together in one document. Concepts are matched by normalized label, not by
  entity id, and entities with five or more connections are not used as the bridge. Default 15, at most 100.
- **R4.** `GET /graph/suggest_questions?limit=` returns follow-up questions of the form "what connects X and Y?",
  each tied to one document, from a varied sample of relationships, ranked by confidence and the endpoints' degree,
  one per normalized label pair. Default 15, at most 100.
- **R5.** `GET /graph/authors?limit=` returns the distinct entity authors with the number of source files naming
  each (default 100, at most 500).
- **R6.** `GET /graph/vault_health?limit=` returns the entities that have no relationship in either direction, with
  the true total in `orphan_count` and at most `limit` of them (default and maximum 500).
- **R7.** `GET /graph/timeline?q=&limit=` returns the entities matching `q`, one entry per document the entity
  appears in, ordered by the document's publication year with undated entries last (default 50, at most 200). `q` is
  required and at most 512 characters.
- **R8.** A limit outside its range, a missing required parameter or an over-long text is 422. Every view leaves out
  entities of trust tier `chat`, so chat transcripts never appear as knowledge.
- **R9.** The ranked views (R2 to R6) are served from caches rebuilt after each change to the graph; they do not
  query the database on each request. Until the first index finishes they are empty.

**Diagnostics** (`/admin/kg/*`)

- **R10.** `POST /admin/kg/taint` marks the index stale; `POST /admin/kg/drop` drops the whole graph and its
  tracking and starts a full re-index.
- **R11.** `GET /admin/kg/dead-letters` lists the chunks whose extraction failed, without discarding them, and
  `DELETE /admin/kg/dead-letters` discards them and returns how many.
- **R12.** `GET /admin/kg/entities?path=` returns the raw entities and relationships extracted from one file,
  including a file of trust tier `chat`. `path` is required.
- **R13.** `GET /admin/kg/search?q=&top_k=` is a keyword match over entities only: words of more than two
  characters, no model and no vector index. It is the way to tell a bad extraction from a bad ranking.
- **R14.** The same operations exist on the knowledge-graph process itself, without the `/admin/kg` prefix; see
  [Knowledge-graph indexer](knowledge-graph-indexer.md).

## Non-goals

Editing entities or relationships, answering free-text questions (that is [Search](search.md) and
[Chat](chat.md)), and per-user views.

## Interfaces

- Routes: the seven `/graph/*` routes and the six `/admin/kg/*` routes above. The chat tools `EXPAND_NODE`,
  `GOD_NODES`, `SURPRISING_CONNECTIONS` and `SUGGEST_QUESTIONS` call the same queries.
- Code: `services/kg_queries.py` (the queries and their limits), `KnowledgeGraphClient`.

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_expand_node_forwards_id`, `test_expand_node_requires_id`, `test_free_text_params_are_length_bounded` |
| R2 | `test_god_nodes_passes_limit`, `test_god_nodes_rejects_out_of_range_limit` |
| R3 | `test_surprising_connections_passes_limit`, `_rejects_out_of_range_limit`; the bridging rule is covered in `test_kg_queries.py` |
| R4 | `test_suggest_questions_passes_limit`, `_rejects_out_of_range_limit` |
| R5 | `test_authors_default_limit` |
| R6 | `test_vault_health` |
| R7 | `test_timeline_forwards_query`, `test_timeline_requires_nonempty_q`, `test_timeline_rejects_out_of_range_limit` |
| R8 | the 422 cases above; the chat-tier exclusion is covered by `test_compute_top_entities_excludes_chat_trust_tier_on_either_endpoint` and the `kg_queries` tests |
| R9 | `test_top_entities_returns_cached_slice_without_querying_kuzu`, `test_god_nodes_authors_vault_health_are_cache_only_reads` |
| R10 | `test_taint_marks_index_stale`, `test_drop_drops_index` |
| R11 | `test_list_dead_letters`, `test_clear_dead_letters_returns_removed_count` |
| R12 | `test_entities_for_file`, `test_entities_requires_path_param` |
| R13 | `test_search_passes_query_and_top_k`, `test_search_requires_nonempty_q` |
| R14 | **untested** here; the process's own routes are covered by `test_kg_app_bounds.py` for their bounds only |

## Known gaps

- Two files with the same name in different folders collapse into one entity row, so a concept that appears only as a
  bare mention in one of them can be lost from the timeline.
- Edited files keep entities from their old text, so these views can show entities a note no longer mentions; see
  [suspected bugs](../suspected-bugs.md#edited-files-keep-the-entities-extracted-from-their-old-text).

## Related

[Knowledge-graph indexer](knowledge-graph-indexer.md), [Search](search.md), [Chat](chat.md),
[Graph node](../concepts/graph-node.md).
