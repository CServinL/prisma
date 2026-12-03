# GraphNode

## What it is

The knowledge graph is built by `KnowledgeGraphService`, in the `kg` process, from the vault's Markdown files
(`kg.index_extensions`, default `.md`). An LLM extracts **entities** and the **relationships** between them from
each file, one section at a time (`semchunk`, within a token budget), and they are stored in an embedded Kùzu
database.

The ontology's idea of a vault node as a vertex is a design. The code does not model vault nodes as vertices,
and it does not turn `[[links]]`, transclusions or citations into edges: it has no co-authorship, co-citation
or community-detection logic either.

## What is stored

| Kùzu table | Holds |
|---|---|
| `Entity` | One extracted entity: `id`, `label`, `file_type`, `source_file`, `source_location`, `source_url`, `captured_at`, `author`, `contributor`, `trust_tier` |
| `RelatesTo` | A directed relationship from one `Entity` to another: `relation`, `confidence`, `confidence_score`, `weight`, `source_file` |
| `IndexedFile` | A file that has been extracted: `source_file`, `content_hash`, `extracted_by` |

## What uses it

- The chat tools `graph_context`, `expand_node`, `god_nodes` (the most-connected entities),
  `surprising_connections` (two-step links) and `suggest_questions`.
- `GET /search/deep`, which re-ranks semantic results with it.
- `GET /zotero/items/relevance`, which counts how many entity labels appear in an item's title, abstract and tags.
- The status panel (`GET /status`, `knowledge_graph`).

## Relations

- Built from the `.md` files of [Source](source.md)s, [Note](note.md)s and the Excerpt notes of [Chat](chat.md)s;
  chats themselves are stored as `.sess` files and are not indexed.
- Re-indexed whenever `mark_stale()` is called after a vault write.

## Relevant axioms

> The knowledge graph indexer re-indexes on save. See [Axiom 8](../ontology.md).

## Not yet implemented

- Semantic-similarity edges ([ADR-009](../adr/ADR-009-hybrid-retrieval-architecture.md)).
- Graph clusters, and edges derived from links, citations or co-authorship.
- Streams are `.yaml` and are deliberately not indexed.
