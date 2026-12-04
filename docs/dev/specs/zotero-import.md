# Zotero access, import and promotion

- **Status:** implemented
- **Verified against code:** `main` at `d16891d`; read `server/zotero_routes.py`, the attachment routes in
  `server/app.py`, and the read methods of `integrations/zotero/client.py`, and checked against
  `tests/unit/server/test_zotero_routes.py` and `tests/unit/server/test_chat_route.py`. No real Zotero library was
  contacted.

## Goal

Let a researcher browse their Zotero library from Prismarium and bring an item into the vault as a source note, and
let them keep a file a chat produced or received as a permanent note.

## Requirements

**Reading Zotero**

- **R1.** Zotero counts as available when an API key and a library are configured, and `GET /zotero/status` reports
  `{mode: "web-api", available, reachable}`; `reachable` is a live check made only when available.
- **R2.** `GET /zotero/collections` returns the library's collections, at most 100 and without trashed ones. A
  failure is 503.
- **R3.** `GET /zotero/items` returns every item of the library, or of `collection`, or the items matching `q`; with
  both, `q` is applied by Zotero within the collection. Each item has the fields `to_dict()` gives, including
  `authors` and `year`. A failure is 503.
- **R4.** `GET /zotero/items/relevance` returns the same items with a `graph_relevance_score` and
  `graph_relevance_matched` entities, highest first. The score is how much the item's title, abstract and tags
  overlap entity labels already in the knowledge graph. Nothing is added to the graph. An empty library makes no
  graph call, and a Zotero failure is 503.
- **R5.** `GET /zotero/stats` returns the item count, counts per item type, the number of items without a DOI,
  without an abstract and without authors, and `quality_score = 100 - (missing / (3 × items)) × 100`; an empty
  library scores 100.
- **R6.** `POST /zotero/sync-pending` writes the queued offline Zotero actions: 0 and nothing to do when the queue
  is empty, 503 when offline, otherwise `{synced, failed, pending_before}`.

**Import**

- **R7.** `POST /zotero/import/{key}` is 404 when Zotero has no such item, and also when the lookup itself fails.
- **R8.** An item already in the vault, recognized by the `zotero_key` in a source's front-matter, is returned as it
  is, with status 201, and nothing is created.
- **R9.** Otherwise the item's PDF is taken from its Zotero child attachment. When there is none, a PDF is tried from
  the item's URL when that is an arXiv abstract page or ends in `.pdf`, and from the DOI when it is an arXiv DOI. A
  download counts only when it starts with `%PDF`.
- **R10.** With a PDF the source's body is the PDF converted to Markdown. Without one it is the abstract, then the
  publication title in bold, the authors, `DOI:` and `URL:` lines, each only when present.
- **R11.** The source is created in `Zotero Imported/` with a citekey made from authors, year and title, the item's
  key, authors, tags, year, DOI, URL, journal, volume, issue, pages, item type and publisher. The knowledge graph is
  marked stale, and the response is the rendered source.

**Promoting a chat attachment**

- **R12.** `POST /chats/{slug}/attachments/upload` accepts a JPEG, PDF, SVG, LaTeX or draw.io file (400 for any
  other, checked by content as well as name; 404 for an unknown chat). A JPEG or PDF is stored under the chat's
  `<slug>-attachments/` folder and returned as an asset; the three text kinds are returned inline. No note is
  created.
- **R13.** `POST /chats/{slug}/attachments/promote` creates a note, titled from the request, the caption, or
  `Attachment (<kind>)`, and stores the attachment as its companion file next to it, copied from the stored asset or
  written from the inline value. For a PDF or HTML companion the note's body is generated from it. The note stays
  `type: note`; it is never made a source. A missing chat or stored file is 404.

## Non-goals

Writing items back to Zotero from this feature (stream runs do that, see [Research streams](research-streams.md)),
importing a whole collection in one call, and syncing Zotero notes or annotations.

## Interfaces

- Routes: `GET /zotero/status`, `/zotero/collections`, `/zotero/items`, `/zotero/items/relevance`, `/zotero/stats`,
  `POST /zotero/sync-pending`, `POST /zotero/import/{key}`, `POST /chats/{slug}/attachments/upload`,
  `POST /chats/{slug}/attachments/promote`.
- Configuration: `[sources.zotero]`, with the key and library identifier read from the environment variables the
  configuration names. See [Zotero](../../wiki/using/zotero.md).

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_zotero_status` |
| R2 | `test_zotero_collections_success`, `test_zotero_collections_failure_returns_503`; the 100 cap and trashed collections are **untested** |
| R3 | `test_zotero_items_passes_query_through_when_scoped_to_collection`, `test_zotero_items_response_includes_authors_and_year` |
| R4 | `test_zotero_items_relevance_*` (five tests) |
| R5 | `test_zotero_stats_empty_library`, `test_zotero_stats_counts_and_quality` |
| R6 | `test_sync_pending_no_actions_queued`, `test_sync_pending_offline_returns_503`, `test_sync_pending_online_flushes_queue` |
| R7 | `test_zotero_import_404_when_item_not_found`; the lookup-failure case is **untested** |
| R8 | `test_zotero_import_returns_existing_source_if_already_imported`, `_existing_source_response_echoes_original_ext`, `_also_echoes_fields` |
| R9 | **untested** (no test supplies a PDF or an arXiv URL) |
| R10 | `test_zotero_import_creates_source_from_abstract_when_no_pdf`; the PDF branch is **untested** |
| R11 | `test_zotero_import_creates_source_from_abstract_when_no_pdf` |
| R12 | `test_upload_attachment_writes_file_and_returns_asset_media_node`, `_svg_file_returns_inline_media_node`, `_drawio_file_returns_inline_media_node`, `_tex_file_falls_back_to_filename`, `_rejects_non_jpg_bytes`, `_404_when_chat_not_found`; a PDF upload is **untested** |
| R13 | `test_promote_asset_media_node_copies_file_and_returns_note_slug`, `test_promote_inline_media_node_writes_companion_text`, `test_promote_pdf_attachment_generates_real_md_body`, `test_promote_attachment_404_when_chat_not_found` |

## Known gaps

- A missing Zotero environment variable is swallowed at startup, and `sources.zotero.enabled` has no effect; see
  [suspected bugs](../suspected-bugs.md#a-missing-zotero-environment-variable-is-swallowed-at-startup).
- Citekeys are not unique on import; see [suspected bugs](../suspected-bugs.md#citekeys-are-not-unique-on-import).
- Neither import nor promotion sends a `vault_change` message, so a connected desktop client learns of the new file
  only at its next manifest exchange; see [suspected bugs](../suspected-bugs.md#import-and-promotion-do-not-notify-connected-clients).

## Related

[Source](../concepts/source.md), [Zotero item](../concepts/zotero-item.md),
[Vault and nodes](vault-and-nodes.md), [Sync](sync.md).
