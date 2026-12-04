# Rendering, citations and untrusted content

- **Status:** implemented
- **Verified against code:** `main` at `d16891d`; read `services/renderer.py`, `html_sanitize.py`,
  `asset_rewrite.py`, `injection_defense.py`, `citation_format.py`, `chat_render.py` and `GET /notes/apa`, and
  checked against the files `test_renderer.py`, `test_html_sanitize.py`, `test_asset_rewrite.py`,
  `test_injection_defense.py`, `test_citation_format.py` and `test_chat_render.py` in `tests/unit/services/`. The Markdown-to-HTML conversion itself is
  done by the external `docu-craft` library and was not read here.

## Goal

Show Markdown notes with their links, quotes and citations resolved, without ever letting text from a paper, a web
page or a model run script in the reader's browser or give instructions to the model that reads it.

## Requirements

**Rendering**

- **R1.** `render(markdown, vault)` returns `(html, broken_links, broken_citations)`. It first resolves the vault's
  own notation, then converts Markdown to HTML with the `docu-craft` theme named `prisma`, keeps the body, and
  sanitizes it.
- **R2.** `[[name]]` or `[[name#section]]` becomes a link `#note:<slug>` when the node exists, and a
  `broken-wikilink` marker, with the name added to `broken_links`, when it does not. A name may be a vault
  address (see [Vault and nodes](vault-and-nodes.md) for compound slugs).
- **R3.** `![[name]]` or `![[name#section]]` is replaced by the target's body, or by the body of the section whose
  heading matches (case-insensitive), inside a `div.transclusion` carrying the slug. A missing target becomes a
  `broken-transclusion` marker and is added to `broken_links`. Transclusions inside transclusions are resolved to a
  depth of five and left as they are beyond that.
- **R4.** `[[@citekey]]` becomes a link `#source:<slug>` to the node whose front-matter `citekey` matches, and a
  `broken-citation` marker, listed in `broken_citations`, when none does.

**Sanitizing**

- **R5.** All rendered HTML passes an allow-list sanitizer. It allows the tags `p br hr h1–h6 strong em b i u s del
  ins blockquote ul ol li code pre span div table thead tbody tr th td a img`; on `a` the attributes `href`, `title`
  and `data-citekey`; on `img` `src`, `alt` and `title`; `data-slug` on `div`; `data-footnote-index` on `span`; and
  `id` and `class` everywhere. Links may use `http`, `https` or `mailto`, and every link gets
  `rel="noopener noreferrer"`. Scripts, event-handler attributes and `javascript:` links are removed and the link
  text is kept.
- **R6.** A chat message is rendered the same way after each `[^N]` has been replaced by a
  `span.footnote-marker` with `data-footnote-index="N"`.

**Assets**

- **R7.** Relative asset references in HTML served from the vault are rewritten to absolute
  `/vault/assets/...` URLs next to the file, and left alone when already absolute, `data:`, `mailto:`, `tel:`,
  `javascript:`, protocol-relative, root-relative or a fragment. Three modes exist: Markdown output (only `src` of
  an asset file), an HTML fragment (`src` and `href`), and a whole document (also `action`, `poster`, `data`,
  `srcset`, CSS `url()`, quoted asset names in scripts, and a fix for `xlink:href="data:..."`).

**Untrusted content**

- **R8.** Text that comes from outside the user's own typing (documents, tool results, graph text) is wrapped as
  `<untrusted_source path="..." sha256="...">…</untrusted_source>` before a model sees it. Inside, a forged closing
  or opening `untrusted_source` tag, chat-template tokens (`<|im_start|>`, `<|system|>`, `<<SYS>>`, `[INST]` and
  similar) and a bare `### system` or `### instruction` heading line get a zero-width space after their first
  character, so they no longer parse as markup.

**Citations**

- **R9.** `format_apa(source)` writes a source in APA 7th-edition form: authors as `Surname, I.` joined with `&`
  before the last, the year or `n.d.`, the title, then by item type: journal-like types (`journalArticle`,
  `conferencePaper`, `magazineArticle`, `newspaperArticle`) the journal, volume, issue and pages; book-like types
  (`book`, `bookSection`, `thesis`, `report`) the publisher; then `https://doi.org/<doi>`, or the URL when there is
  no DOI. A source with no authors starts with its title. Missing fields are left out, not an error. A single-word
  author is written as is, and the rule for 21 or more authors is not implemented.
- **R10.** `missing_fields_for_apa(source)` lists what a complete citation of that item type still needs: authors
  and title always; the journal for journal-like types; the publisher for book-like types; the URL for a web page.
- **R11.** `GET /notes/apa?slugs=a,b` returns `{slug: citation}` for the slugs that are sources. A slug that is
  missing, or is a note or chat, is left out of the answer without an error.
- **R12.** `find_source_by_apa(text, sources)` returns the sources whose first author's surname and year match the
  text's leading surname and `(Year)` (or `(n.d.)`), best title overlap first; nothing when the text does not
  parse. `validate_apa_format(text)` accepts text that begins with a lead-in and `(Year).` or `(n.d.).`, a
  structural check only.

## Non-goals

Other citation styles, a visual theme editor, executing embedded scripts in notes, and treating sanitization as a
substitute for escaping where the UI shows model text (see [Chat](chat.md), R22).

## Interfaces

- Python: `renderer.render`, `html_sanitize.sanitize_html`, `asset_rewrite.rewrite_html`, `asset_prefix`,
  `injection_defense.wrap_untrusted`, `neutralise_injection_sentinels`, `citation_format.*`,
  `chat_render.render_chat_message`.
- Routes: `POST /render` (renders Markdown from the request), `GET /notes/{slug}`, `GET /notes/{slug}/view`,
  `GET /notes/apa`, `GET /vault/assets/{path}`.

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_render_basic_markdown_to_html`, `test_render_tables_and_fenced_code` |
| R2 | `test_render_resolves_existing_wikilink`, `test_render_reports_broken_wikilink`, `test_render_resolves_a_vault_uri_wikilink`; the section anchor is **untested** |
| R3 | **untested**: no renderer test covers a transclusion |
| R4 | **untested** here |
| R5 | `test_strips_script_tags`, `test_strips_event_handler_attributes`, `test_strips_javascript_href_but_keeps_link_text`, `test_preserves_*` (four), `test_allows_plain_http_links`, `test_render_strips_a_script_tag_embedded_in_note_body`, `test_render_strips_event_handler_attribute_embedded_in_note_body`; the `rel` attribute is **untested** |
| R6 | `test_footnote_marker_becomes_a_span_with_data_index`, `test_multiple_footnote_markers_each_get_their_own_index`, `test_strips_a_script_tag_the_model_echoed_from_tool_results` |
| R7 | `TestAssetPrefix`, `TestRewriteHtmlMarkdownMode`, `TestRewriteHtmlFragmentMode` and `TestRewriteHtmlFullMode` in `test_asset_rewrite.py` |
| R8 | `test_neutralise_defangs_forged_closing_tag`, `test_neutralise_defangs_chat_template_tokens`, `test_wrap_untrusted_includes_path_and_hash` |
| R9 | `test_format_apa_*` (eleven tests) |
| R10 | `test_missing_fields_*` (six tests) |
| R11 | `test_get_apa_citations_omits_missing_slugs`, `test_get_apa_citations_registered_before_slug_route` |
| R12 | `test_find_source_by_apa_*` (five tests), `test_validate_apa_format_*` (four tests) |

## Known gaps

- The theme `prisma` belongs to `docu-craft`; the product's own name is not yet a theme there.
- `POST /render` and the view routes accept whatever Markdown they are given; only the sanitizer stands between a
  note's raw HTML and the page, which is why R5 is an allow-list.

## Related

[Chat](chat.md), [Vault and nodes](vault-and-nodes.md), [Wiki link](../concepts/wiki-link.md),
[Transclusion](../concepts/transclusion.md), [Citation](../concepts/citation.md),
[ADR-017](../adr/ADR-017-claim-attribution-and-footnote-model.md), [ADR-020](../adr/ADR-020-apa-citation-formatting.md).
