# Research Streams

A research stream is a named, persistent search. You give it a topic and a query once; Prismarium
re-runs it on a schedule, filters what it finds, and adds the relevant papers to a Zotero
collection. Papers accumulate over time, and earlier results are never removed.

A stream run is long-running and slow. It searches several sources, checks each candidate against
your Zotero library, and asks the LLM about relevance.

Streams are managed through the API (there is no CLI command) and through the UI's Streams
panel. The examples use the API port, `8765` by default.

## Create a stream

```bash
curl -X POST http://127.0.0.1:8765/streams \
  -H 'Content-Type: application/json' \
  -d '{
    "title": "Neural Networks",
    "query": "neural networks transformer attention",
    "refresh_frequency": "weekly",
    "description": "Transformer-based architectures for vision and language"
  }'
```

This saves the stream as a file in the vault (`streams/<slug>.yaml`) and nothing else. It does not
contact Zotero: the Zotero collection is created by the stream's first run.

| Field | Meaning |
|---|---|
| `title`, `query` | Required. The query is sent to every search source. |
| `description` | Optional. |
| `refresh_frequency` | `daily`, `weekly` (default), `monthly` or `manual`. |
| `tags` | Optional vault tags on the stream. |
| `status` | `active`, `paused` or `archived`. Set with `PATCH`. |

## What a run does

A run works through these steps in order.

1. **Skip if not due.** Unless forced, a stream whose `next_update` is in the future does nothing.
2. **Check the sources.** Each source in `search.sources` is tested first, and any that fail are
   skipped and reported. If none is available the run stops.
3. **Search** those sources with the stream's query. `search.default_limit` caps the results.
4. **Find or create a Zotero collection by the stream's current title on every run.** Its key
   replaces `collection_key` if different. Renaming a stream can switch collections; the old
   collection and its items remain in Zotero.
5. **Look in your Zotero library first.** Library items that match the query and are not already
   in the collection go through the relevance check below.
6. **Check each internet result against the collection and the library.** Duplicates are
   dropped using the cascade in [Features](features.md#duplicate-detection). A paper that is new
   is saved to your library without tags; one already in your library is reused.
7. **Ask the LLM whether each remaining paper is relevant** to the query, after a quick filter
   that drops papers sharing fewer than two significant word stems with the query (the filter is
   off when the query itself has fewer than two). Relevant papers are added to the stream's
   collection.
8. **Update the stream:** `total_papers`, `last_updated`, and `next_update` (1, 7 or 30 days from
   now, or none for `manual`).

Run one now, ignoring the schedule:

```bash
curl -X POST "http://127.0.0.1:8765/streams/neural-networks/run?force=true"
```

The response reports `papers_found`, `papers_saved`, `papers_skipped_llm` (judged irrelevant),
`sources_used`, `sources_skipped` and `errors`.

## The schedule

About 30 seconds after the server starts, and then every 5 minutes, the scheduler runs every
`active` stream that is not `manual` and has no `next_update` or one in the past. Streams run one
after another. `force=true` is only needed to run a stream out of schedule.

## Without Zotero

A stream needs a reachable Zotero library. If Zotero cannot be reached during a run, no
collection is created and no papers are saved, and the result's `errors` say so, but the run
still moves `next_update` forward. Writes made while Zotero is unreachable are not queued for
later. See [suspected bugs](../../dev/suspected-bugs.md).

## Manage streams

```bash
curl http://127.0.0.1:8765/streams                       # all streams
curl http://127.0.0.1:8765/streams/neural-networks       # one stream
curl -X PATCH http://127.0.0.1:8765/streams/neural-networks \
  -H 'Content-Type: application/json' -d '{"status": "paused"}'
curl -X DELETE http://127.0.0.1:8765/streams/neural-networks
```

`PATCH` accepts `title`, `query`, `description`, `status`, `refresh_frequency` and `tags`.
The scheduler skips `paused` and `archived` streams; both stay in the vault.
