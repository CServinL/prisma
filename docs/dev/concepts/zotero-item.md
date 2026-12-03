# ZoteroItem

## What it is

A **ZoteroItem** is a bookmark in the Zotero library — the record that a paper exists and
was found by one of Prisma's searches. It means: *we know this paper exists.* It does not
mean you have read it, that it is relevant to any particular stream, or that you are working
with it.

The Zotero library is a **shared cache across all streams**. Any stream can discover a paper
and add it to the library. Subsequent streams can find that same paper via library search
instead of hitting external APIs again — it is already enriched with title, abstract, authors,
and possibly an attached PDF.

The collection_keys field shows which streams have accepted this item. Being in the library
with zero collection memberships means: found and bookmarked, but no stream has accepted it
yet (or the LLM gate rejected it for every stream that evaluated it).

## Fields

| Field | Type | Description |
|---|---|---|
| `key` | str | Globally unique Zotero item key |
| `item_type` | str | Zotero item type (`journalArticle`, `preprint`, `book`, …); API name `itemType` |
| `title` | str \| None | Paper or document title |
| `creators` | list[`ZoteroCreator`] | Authors, editors and other creators |
| `abstract_note` | str \| None | Abstract or note; API name `abstractNote` |
| `publication_title` | str \| None | Journal or venue; API name `publicationTitle` |
| `volume`, `issue`, `pages` | str \| None | Volume, issue and page range |
| `date` | str \| None | Publication date as Zotero stores it |
| `doi` | str \| None | DOI; API name `DOI` |
| `url` | str \| None | Primary URL |
| `tags` | list[`ZoteroTag`] | Zotero tags |
| `collections` | list[str] | Keys of the collections that contain this item; a stream's collection membership is its acceptance record |
| `date_added`, `date_modified` | str \| None | Zotero timestamps; API names `dateAdded`, `dateModified` |
| `version` | int \| None | Item version |
| `library` | str \| None | Library identifier |
| `raw_data` | dict | The original Zotero payload |

Computed properties, not stored: `authors` (list of author names), `first_author`, `year` (taken from
`date`), `citation_key` (for example `Doe2024MachineLearningApplications`) and `is_academic_paper`.

## Relations

- Lives in the Zotero library, shared across all streams.
- Belongs to zero or more [ZoteroCollection](zotero-collection.md)s — one per stream that
  accepted it via its LLM relevance gate.
- Can be promoted to a [Source](source.md) via `POST /zotero/import/{key}`.
  Once promoted, the `Source` has `zotero_key` pointing back to this item.
- Created from [PaperMetadata](paper-metadata.md) during the bookmark step of a stream run,
  before the relevance gate is evaluated.
- Also discovered via library search — a stream may find it here instead of from the internet,
  saving an external API call and deduplication work.

## The bookmark-first principle

A paper is saved to the Zotero library as soon as it is discovered via any academic search
(internet or library). The relevance gate comes after. Bookmarking is unconditional —
it reflects discovery, not acceptance.

```
Search result → add_item to Zotero  →  LLM relevance gate  →  add to collection
                 (always, if new)       (per-stream)            (only if relevant)
```

## The promotion flow

When a user decides to actively work with a paper:

```
ZoteroItem  →  POST /zotero/import/{key}  →  Source (vault)
   (bookmark)       (deliberate action)       (second brain)
```

Import reads the ZoteroItem metadata, fetches the PDF if available, runs docu-craft to
produce a `.md` body, and saves a `Source` with `zotero_key = item.key`.

## Triage by graph relevance (lightweight, 2026-09-12/PR #106)

`GET /zotero/items/relevance` returns the same item set as `GET /zotero/items`, plus a
`graph_relevance_score`/`graph_relevance_matched` pair per item, sorted descending by score. The
score is a pure text-overlap count: how many entity labels already extracted into the knowledge
graph appear (case-insensitive, word-boundary matched — not a bare substring check, which would
match a short label like "AI" inside an unrelated word like "explain") in the item's
title/abstract/tags. This is
deliberately lightweight — it never indexes a `ZoteroItem`'s text into Kùzu, and no per-item
extraction runs; it only checks arbitrary text against labels the KG already has. Nothing about
this feature contradicts [Stream](stream.md)'s "stream metadata should not pollute the knowledge
graph" boundary — a `ZoteroItem` is scored, never written to the graph.

## Relevant axioms

> Bookmark-first. See [Axiom 12](../ontology.md).
> Relevance is per-stream. See [Axiom 13](../ontology.md).
> Library search is a first-class source. See [Axiom 14](../ontology.md).
> Every Source has a `zotero_key`. See [Axiom 11](../ontology.md).
