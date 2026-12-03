# Stream

## What it is

A **Stream** is a named, persistent search subscription. You define a topic and a query once;
the stream remembers it and re-runs automatically on a schedule, accumulating papers over time.

Each run adds new items to a [ZoteroCollection](zotero-collection.md) — it never removes
what was found in prior runs. The stream is the only entity in Prismarium that drives automatic
discovery.

Streams are stored as `.yaml` files in `vault/streams/`. They are vault nodes (`NodeType.stream`)
but are deliberately not `.md` files — the knowledge graph indexer indexes only markdown, and stream metadata
should not pollute the knowledge graph.

How a stream is created, scheduled and run, and what happens to each paper it finds, is
specified in [Research streams](../specs/research-streams.md).

## Fields

| Field | Type | Description |
|---|---|---|
| `slug` | str | URL-safe identifier, derived from title at creation |
| `title` | str | Human name |
| `query` | str | Search string sent to all search sources on each run |
| `description` | str \| None | Optional longer description |
| `status` | `StreamStatus` | `active` \| `paused` \| `archived` |
| `refresh_frequency` | `RefreshFrequency` | `daily` \| `weekly` \| `monthly` \| `manual` |
| `collection_key` | str \| None | Zotero collection key (set on first run) |
| `total_papers` | int | Cumulative count of items accepted into the collection |
| `last_updated` | datetime \| None | Timestamp of last completed run |
| `next_update` | datetime \| None | Scheduled timestamp for next automatic run |
| `body` | str | Always empty: a stream's data lives in its YAML file, not in a Markdown body |

## Status values

| Status | Meaning |
|---|---|
| `active` | Scheduler will run this stream when due |
| `paused` | Skipped by scheduler; can be resumed |
| `archived` | Permanently inactive; kept for history |

## Relations

- Owns a [ZoteroCollection](zotero-collection.md) (one per stream, created on first run).
- Uses `query` to drive `SearchAgent` across internet and library sources.
- Accepted [ZoteroItem](zotero-item.md)s live in its collection.
- Does **not** create [Source](source.md) nodes — that is a deliberate user action.

## Relevant axioms

> Streams expand, never contract. See [Axiom 2](../ontology.md).
> Stream runs write to Zotero, not to the vault. See [Axiom 4](../ontology.md).
> Bookmark-first. See [Axiom 12](../ontology.md).
> Relevance is per-stream. See [Axiom 13](../ontology.md).
> Library search is a first-class source. See [Axiom 14](../ontology.md).
