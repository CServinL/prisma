# Features

Prisma is a research workspace: a vault of Markdown notes and sources that you can search, chat
with, and grow automatically from Zotero and academic sources. Most of its work runs in the
background and takes a while.

## Vault

The vault is a folder of Markdown files on the server, organized by type:

| Folder | Holds |
|---|---|
| `notes/` | free-form research notes |
| `sources/` | imported papers and references |
| `chats/` | saved conversations |
| `streams/` | [research streams](streams.md) |

Everything goes through the REST API (`GET /notes`, `PUT /notes/{slug}`, …) and the UI. Links
between notes (`[[slug]]`) are resolved when a note is rendered. The search and graph indexes
Prisma builds live in a hidden `.vault-files/` folder inside the vault, outside the vault's own
content. The desktop app keeps a synced copy of the vault; see
[Installation](../setup/installation.md).

## Chat

The chat assistant can search your whole vault — notes, sources and past chats — and call tools
while it answers: `search_vault` (semantic search), `graph_context` (knowledge-graph lookup),
`expand_node`, `god_nodes`, `surprising_connections`, `suggest_questions`, `read_source`,
`zotero_search`, `recall` (earlier turns of the session and of a few recent chats), and `think`
(an explicit reasoning step, offered only to models configured with
`has_native_reasoning = false`).

Each claim in a reply is tagged with what supports it: a specific source in the vault, or an
inference. A chat is stored as a graph of turns, tool calls, claims and regenerated replies, not
a flat transcript; see [the chat session graph](../../dev/specs/chat-session-graph.md).

**Chat instructions.** Settings → Chat instructions is a standing set of your own preferences that
applies to every chat ("keep answers under 200 words"). It starts blank, only you edit it, and it
is stored as `~/.config/prisma/chat_user_prompt.md` (`GET` and `PUT /chat/user-prompt`).

## Search

- **Search** (`GET /search?q=…`) matches your query against every note by keyword. A title match
  scores higher than a body match, a note containing every term gets a bonus, and words that
  share a stem count ("learning" matches "learned"). It returns up to 30 results with an excerpt.
- **Deep search** (`GET /search/deep?q=…`) finds semantically related content without needing
  exact words. It embeds the query, retrieves the closest chunks from the semantic index,
  re-ranks with the knowledge graph, and returns up to 20 results. It is slower.

## Knowledge graph

A background indexer reads the vault's Markdown files (`kg.index_extensions`, default `.md`) one
section at a time, extracts entities and relationships with the `[llm]` backend, and stores them
in an embedded Kùzu database. The graph re-ranks search results and backs the chat's graph
tools. Progress and failures appear in the UI's status panel and in `GET /status` under
`knowledge_graph`.

## Semantic index

A second background indexer embeds the vault's Markdown files in chunks, with the
`[retrieval]` embedding model, into ChromaDB. It keeps per-file modification times so only changed
files are re-embedded, and it records which embedding model built the index: if you later
configure a different model, the mismatch is flagged in `GET /status` under `chroma`.

## Research streams

A stream re-runs a saved search on a schedule and adds the relevant papers to a Zotero collection.
See [Research Streams](streams.md).

## Zotero

Zotero stays your reference library; Prisma adds papers to it and can import items into the
vault as sources. See [Zotero](zotero.md).

## Literature review

`POST /review` runs a one-off review on a topic and returns a job to poll.

```bash
curl -X POST http://127.0.0.1:8765/review \
  -H 'Content-Type: application/json' \
  -d '{"topic": "neural networks", "limit": 20}'
curl http://127.0.0.1:8765/review/<job_id>
```

The request takes `topic`, and optionally `sources`, `limit` and `include_authors` (adds a
per-author section). The job runs these steps:

1. Search the configured sources. This needs an internet connection.
2. Ask the LLM whether each paper is relevant to the topic, and keep the relevant ones.
3. Check your Zotero library for duplicates, when Zotero is available.
4. Analyze each remaining paper: key findings, methodology, contribution, limitations.
5. Generate a Markdown report: summary, per-paper summaries, themes and gaps, recommendations,
   and optionally an author directory.

The job reports `status`, `papers_analyzed`, `authors_found`, `output_file`, `content_html` and
`errors`. Jobs are kept in the server's memory, so a restart forgets them.

Search results are validated before any of this; see [Sources](sources.md).

## Duplicate detection

When a stream ingests a paper, it is compared with the existing collection through a cascade that
stops at the first match:

| Level | Method |
|---|---|
| 1 | Same DOI |
| 2 | Same title, normalized |
| 3 | Zotero's own identifier lookup |
| 4 | Title word-stem overlap above a "certain" threshold |
| 5 | Stem overlap above an "ambiguous" threshold, then the LLM decides whether they are the same paper |

`analysis.nltk_dedup_sensitivity` (`low`, `medium`, `high`) sets the levels 4–5 thresholds; see the
[configuration reference](../reference/configuration.md).

**Library cleanup.** `POST /maintenance/deduplicate` looks for duplicate groups across your whole
Zotero library and, for each group, keeps the best item (preferring one with an abstract, a DOI,
more authors and a newer version). Unless `dry_run=true`, **it deletes the others from Zotero.**

```bash
# Preview only: lists what would be deleted
curl -X POST "http://127.0.0.1:8765/maintenance/deduplicate?dry_run=true&sensitivity=medium"
# Poll: GET /maintenance/deduplicate/<job_id>
```

By default it uses levels 1–3, where level 3 is a publication year within one year plus a
matching author last name and first initial. Pass `max_level=5` to include the stem and LLM
levels. Always pass `sensitivity` explicitly: leaving it out currently fails; see
[suspected bugs](../../dev/suspected-bugs.md).

## When you are offline

Searching sources and Zotero both need the internet. A literature review that asks for internet
sources is refused while offline. A stream run needs a reachable Zotero library; see
[Research Streams](streams.md#without-zotero).
