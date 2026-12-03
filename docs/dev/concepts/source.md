# Source

## What it is

A **Source** is external content that has been deliberately imported into the vault.
It is the second-brain layer — it means *I am actively working with this.*

A `Source` normally comes from a `ZoteroItem`; it can also be created by hand (`POST /notes/sources`), in
which case it has no `zotero_key`. The import action copies the item's metadata,
fetches the PDF or HTML if available, and converts it to a `.md` file via docu-craft.
From that point on, the vault owns a local, searchable, linkable copy.

A Source's bibliographic fields can be edited in place (`PATCH /notes/{slug}/source`: title, authors, tags,
year, DOI, kind, journal, volume, issue, pages, publisher, URL and item type). You annotate and synthesise in
[Notes](note.md).

## Files on disk

Every `Source` has exactly one `.md` file; new Sources are created in `vault/Zotero Imported/`. This is what the knowledge graph indexer indexes
and what DSL links (`[[@citekey]]`) point to.

Optionally, a companion file lives alongside it (`<slug>.pdf`, `<slug>.html`, `<slug>.svg`, …).
The companion is the original rich format, served to the UI via `GET /notes/{slug}/original`.

## Fields

| Field | Type | Description |
|---|---|---|
| `slug` | str | URL-safe identifier, stable forever |
| `title` | str | Paper/document title |
| `citekey` | str | Used in `[[@citekey]]` DSL |
| `zotero_key` | str \| None | Back-link to the originating `ZoteroItem` |
| `stream_id` | str \| None | Stream that originally discovered this source (informational) |
| `source_kind` | `SourceKind` | `paper` \| `document` \| `web` \| `media` |
| `origin` | `SourceOrigin` | `zotero` \| `upload` \| `url` |
| `authors` | list[str] | Author names |
| `year` | int \| None | Publication year |
| `doi` | str \| None | DOI |
| `abstract` | str \| None | Abstract |
| `body` | str | Full content of the `.md` file (extracted/converted text) |
| `original_ext` | str \| None | Extension of the companion file (`.pdf`, `.html`, etc.) |
| `journal` | str \| None | Journal or venue |
| `volume` | str \| None | Volume |
| `issue` | str \| None | Issue |
| `pages` | str \| None | Page range |
| `publisher` | str \| None | Publisher |
| `url` | str \| None | Primary URL |
| `item_type` | str \| None | Zotero item type (`journalArticle`, `preprint`, `book`, …) |

`journal` through `item_type` are the bibliographic fields APA citation formatting uses
([ADR-020](../adr/ADR-020-apa-citation-formatting.md)); `prismarium backfill-source-metadata` fills them in for
Sources imported before they existed. Fields shared by every vault node (`node_type`, `tags`, `created_at`,
`modified_at`, `path`) are in [Data models](../data-models.md#common-vault-node-fields).

## How a Source is created

1. User calls `POST /zotero/import/{key}`.
2. Server reads the `ZoteroItem` from the Zotero Web API.
3. PDF is fetched from the Zotero attachment, or else from the item's URL or DOI.
4. docu-craft converts PDF → `.md` body.
5. `Source` is written to `vault/Zotero Imported/<slug>.md` with frontmatter.
6. The knowledge graph is marked stale; next cycle indexes the new source.

## Relations

- Originates from a [ZoteroItem](zotero-item.md) (via import).
- Optionally associated with a [Stream](stream.md) via `stream_id`.
- Referenced by [Note](note.md)s and [Chat](chat.md)s via `[[@citekey]]` [Citations](citation.md).
- Indexed by the knowledge graph indexer as a [GraphNode](graph-node.md).

## Relevant axioms

> Sources are immutable. See [Axiom 1](../ontology.md); the code allows editing their bibliographic fields
> ([suspected bugs](../suspected-bugs.md)).
> Every Source has a `.md`; the companion is optional. See [Axiom 10](../ontology.md).
> Every Source has a `zotero_key`. See [Axiom 11](../ontology.md); a hand-made Source has none
> ([suspected bugs](../suspected-bugs.md)).
