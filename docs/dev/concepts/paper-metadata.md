# PaperMetadata

## What it is

**PaperMetadata** is the transient, normalised output of `SearchAgent` for a single academic
paper. It is never stored on disk. It exists only between the moment it is found (from any
source) and the moment it is either bookmarked as a [ZoteroItem](zotero-item.md) or discarded.

`BookMetadata` is the equivalent for books (open library, Google Books). Same role, different
fields (ISBN, publisher, edition).

## Sources

`PaperMetadata` comes from the paper sources:

| Source | Notes |
|---|---|
| `arxiv` | Preprints; `arxiv_id` populated |
| `semanticscholar` | `doi` usually populated |
| `pubmed` | Biomedical papers |
| `ieee_xplore` | Needs an API key |

`openlibrary` and `googlebooks` return `BookMetadata` instead.

The Zotero library is not a `SearchAgent` source: asking `SearchAgent` for `zotero` does nothing. The stream
runner searches the library itself and handles the results as [ZoteroItem](zotero-item.md)s, which go through
the same relevance check as papers found on the internet. See [Research streams](../specs/research-streams.md).

## Fields — PaperMetadata

| Field | Type | Description |
|---|---|---|
| `title` | str | Paper title |
| `authors` | list[str] | Author names |
| `abstract` | str | Abstract |
| `source` | str | Source identifier: `arxiv`, `semanticscholar`, `zotero`, etc. |
| `url` | str | Primary URL |
| `pdf_url` | str \| None | Direct PDF URL |
| `published_date` | str \| None | `YYYY-MM-DD` |
| `arxiv_id` | str \| None | arXiv identifier |
| `doi` | str \| None | DOI |
| `journal` | str \| None | Journal or venue |
| `volume` | str \| None | Volume number |
| `issue` | str \| None | Issue number |
| `pages` | str \| None | Page range |
| `connected_papers_url` | str \| None | Connected Papers exploration URL |

## Confidence filtering (pre-bookmark)

Before entering the stream's per-candidate pipeline, `SearchAgent` computes an
`academic_confidence_score` (0.0–1.0) based on title, abstract, venue, and author list.
Items below `min_confidence_score` (default 0.5) are discarded at the source — they never
reach the bookmark or relevance gate.

This filter is heuristic (no LLM). It catches clearly non-academic content (no abstract,
no authors, single-word titles). The LLM relevance gate (Gate 3) handles topic-specific
filtering for items that passed academic quality screening.

## Lifecycle in a stream run

An internet result passes the confidence screening, is de-duplicated against the other results and against the
stream's collection, is bookmarked in Zotero, is judged for relevance, and is added to the collection if
relevant. The exact steps and their failure behavior are in [Research streams](../specs/research-streams.md).

## Relations

- Produced by `SearchAgent.search()` from internet sources or Zotero library.
- Discarded if it fails academic confidence screening.
- Written to Zotero as a [ZoteroItem](zotero-item.md) at Step 2 (before relevance gate).
- Passed to `AnalysisAgent` to produce a [PaperSummary](paper-summary.md) during reviews.
