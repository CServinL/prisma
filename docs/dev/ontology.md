# Prismarium — Application Ontology

The ontology is the shared language of the system. It defines what exists, what it is called,
how it relates to everything else, and which rules are always true.
It is the contract between the developer, the user, Zotero, and the research domain.

Implementation is incremental — the ontology is not.

Pydantic v2 `BaseModel` is the source of truth for all entities. Documentation describes
invariants; code enforces them.

---

## Mental model

```
                   DISCOVERY LAYER (automatic)
        ┌──────────────────────────────────────────┐
        │  internet sources: arxiv, semanticscholar │
        │  library search: Zotero (shared cache)    │
        └──────────────────┬───────────────────────┘
                           │  PaperMetadata (transient)
                           │  ① bookmark-first: save to library
                           │  ② relevance gate: LLM evaluates vs stream.query
                           ▼
        ┌─────────────────────────────────────────────────┐
        │  Zotero Library (shared across ALL streams)      │
        │                                                   │
        │   ZoteroItem ──── ZoteroCollection (stream A)    │
        │       │       └── ZoteroCollection (stream B)    │
        │       │                                           │
        │  same item, different collections = different    │
        │  perspectives on the same paper                  │
        └───────────────────┬─────────────────────────────┘
                            │  deliberate import: POST /zotero/import/{key}
                            ▼
        ┌─────────────────────────────────────────────────┐
        │  Vault (personal second brain)                   │
        │  Source  Note  Chat                              │
        │                                                   │
        │  WikiLink · Transclusion · Citation              │
        └──────────────────────────────────────────────────┘
```

The key separation:

| Layer | What it holds | Who writes | Who reads |
|---|---|---|---|
| Internet / library | raw academic papers | external APIs | SearchAgent |
| Zotero library | bookmarks of discovered papers | streams (automatic) | user, streams |
| Zotero collection | papers accepted by ONE stream | stream run | user |
| Vault | things you actively work with | user (via import) | Knowledge graph indexer, Chat |

---

## Entities

| Entity | What it is |
|---|---|
| [Stream](concepts/stream.md) | Named, persistent search subscription |
| [SearchCriteria](concepts/search-criteria.md) | Query + source filters for a stream |
| [PaperMetadata](concepts/paper-metadata.md) | Raw search result from any source (transient) |
| [PaperSummary](concepts/paper-summary.md) | LLM-analyzed paper with key findings |
| [SmartTag](concepts/smart-tag.md) | Auto-applied label derived from paper content |
| [ZoteroItem](concepts/zotero-item.md) | Bookmark — "we know this paper exists" |
| [ZoteroCollection](concepts/zotero-collection.md) | Stream acceptance journal — papers a stream's LLM gate approved |
| [Source](concepts/source.md) | External content deliberately imported into the vault |
| [Note](concepts/note.md) | Personal, editable synthesis — the intellectual layer |
| [Chat](concepts/chat.md) | Saved LLM session grounded in vault nodes |
| [LiteratureReviewReport](concepts/literature-review-report.md) | Output of the full review pipeline |
| [WikiLink](concepts/wiki-link.md) | `[[slug]]` DSL — navigate to a vault node |
| [Transclusion](concepts/transclusion.md) | `![[slug]]` DSL — embed node content inline |
| [Citation](concepts/citation.md) | `[[@citekey]]` DSL — reference a Source |
| [Claim](concepts/claim.md) | Per-claim attribution node (`CitedClaimNode`/`InferenceNode`) on a Chat turn — what kind of sourcing backs this claim, and which document(s) |
| [Chat session graph](specs/chat-session-graph.md) | A Chat's own internal flow as nodes/edges (turns, tool calls, claims, thinking steps) rather than a flat message list — distinct from the knowledge graph below |
| [GraphNode](concepts/graph-node.md) | Design: a vault node as a vertex in the knowledge graph. The code builds a graph of LLM-extracted entities instead |
| [Job](concepts/job.md) | Async literature review task (server-side) |

---

## Mechanics

| Mechanic | What it does |
|---|---|
| **Stream run** | `Stream.query` → search sources (internet + Zotero library) → per-candidate pipeline → `ZoteroCollection` updated; see [Research streams](specs/research-streams.md) |
| **Per-candidate pipeline** | ① collection check (already in this stream?) → ② bookmark (add to Zotero library if new) → ③ LLM relevance gate (title + abstract vs stream.query) → ④ add to stream's collection |
| **Library search** | `ZoteroClient.search_items(query)` — queries the Zotero library before (or in parallel with) internet sources; results already have enriched metadata; used as a cheap first pass |
| **Vault import** | `POST /zotero/import/{key}` → `ZoteroItem` + PDF (from Zotero, else fetched from the item's URL or DOI) → `Source` (.md + companion) |
| **Literature review** | topic → `SearchAgent` → `AnalysisAgent` → `ReportAgent` → `LiteratureReviewReport`, written to a file and rendered in the job result (not saved as a `Note`; see Axiom 3) |
| **DSL rendering** | markdown body → resolve `WikiLink` / `Transclusion` / `Citation` → HTML (server-side, before display) |
| **Knowledge graph indexing** | any vault write → `KnowledgeGraphService.mark_stale()` → background re-index of the entity graph (see [GraphNode](concepts/graph-node.md)) |
| **Excerpt** | pinning or unpinning turns in a chat regenerates that chat's single Excerpt `Note` (ADR-015); `POST /chats/{slug}/attachments/promote` turns an attachment into a `Note` |
| **Stream scheduling** | `StreamScheduler` daemon checks every 5 min; runs any `Stream` whose `next_update` is empty or `≤ now`, with `status == active` and `refresh_frequency != manual` |
| **docu-craft conversion** | companion file (PDF, HTML, …) → docu-craft → `.md` body for the knowledge graph indexer + HTML view for UI |
| **Claim rendering** | assistant turn generated → each claim needing attribution gets a sequential `[^N]` marker inline in `TurnNode.content` (clickable, colored by relation/kind) → a claim list is appended at the end of the turn, each entry showing the `CitedClaimNode.relation` (or `InferenceNode`'s kind) + the linked `Note`/`Source`(s) → persisted per turn (`TurnNode.claims`) alongside the transcript so it survives reload |

### Stream run — per-candidate pipeline

The step-by-step pipeline, with its exact gates and failure behavior, is specified in
[Research streams](specs/research-streams.md).

---

## Axioms

Rules that are always true. Not preferences — invariants.

1. **Sources are immutable.** A `Source` is never edited in place. Notes derived from it are.

2. **Streams expand, never contract.** Each run adds items to the `ZoteroCollection`. Nothing is removed from a prior run.

3. **Every `LiteratureReviewReport` becomes a `Note`.** Reviews are not ephemeral — they are saved to the vault and indexed.

4. **Stream runs write to Zotero, not to the vault.** The `ZoteroCollection` is the canonical store for stream papers. Vault `Source` nodes only come from deliberate import (`POST /zotero/import/{key}`). Do not auto-populate the vault from stream runs.

5. **Chats are grounded.** A chat session uses only vault nodes as context — no external retrieval at chat time.

6. **Broken citations surface.** A `[[@citekey]]` with no matching `Source` renders as a visible warning, never silently dropped.

7. **Transclusion depth ≤ 5.** Guards against circular embeds crashing the renderer.

8. **The knowledge graph indexer re-indexes on save.** After any `Note` or `Source` write, `mark_stale()` is called — the graph is always fresh within one cycle.

9. **`slug` is stable.** Once assigned, a node's slug never changes — all DSL links remain valid.

10. **Every `Source` has a `.md`; the companion is optional.** The `.md` is always created (manually or via docu-craft). It is what the knowledge graph indexer indexes and what DSL links point to. The companion (`.pdf`, `.html`, `.svg`, …) is the original rich format for human reading.

11. **Every `Source` has a `zotero_key`.** Sources enter the vault only via Zotero import. The key is the permanent back-link to the `ZoteroItem`.

12. **Bookmark-first.** Any paper discovered via academic search (internet or library) is saved to the Zotero library before relevance evaluation. Discovery via a targeted query is sufficient evidence of academic value. The relevance gate decides which collection the paper joins — not whether it gets bookmarked.

13. **Relevance is per-stream.** A `ZoteroItem` in collection A is not assumed relevant to stream B. Every stream evaluates every candidate independently against its own query, even if the paper is already bookmarked or in another collection. The same paper can and should appear in multiple collections if relevant to multiple perspectives.

14. **Library search is a first-class source.** The Zotero library is a valid search source for stream runs, equivalent to internet sources. It is preferred for re-runs because its results are already enriched (metadata populated, PDFs attached). New streams should search the library first — a relevant paper may already be bookmarked from another stream.

15. **Collection membership is the acceptance record.** A `ZoteroItem` being in a stream's collection is the only record that the stream's LLM gate accepted it. Absence from a collection means either: the stream hasn't run yet, the paper wasn't found, or the LLM rejected it. These three cases are not distinguished — they are all "not accepted by this stream."

16. **Claims are footnoted.** Distinct from Axiom 5 (`grounded` = the *chat's context is scoped to vault nodes*), every claim in an assistant turn that asserts something must carry a [Claim](concepts/claim.md) node marking *what kind* of sourcing backs it — a direct citation, an attributed paraphrase, a cross-document synthesis, or the model's own inference with no vault source at all — and *which* `Note`/`Source` document(s), if any. Mirrors the academic-writing norm the ontology is named for: what is self-made is never left indistinguishable from what belongs to someone else. See ADR-017, ADR-019.

---

## Not yet implemented (in ontology, not in code)

Concepts that belong to the domain and are defined here, but whose code support is partial or missing:

- **SmartTag** — defined in the ontology; not applied during stream runs or import.
- **PaperSummary per stream item** — produced by the literature review; not generated per item during stream runs.
- **Axiom 3** — a `LiteratureReviewReport` is written to a file and rendered in the job result; it is not saved as a vault `Note`.
- **`AnalysisAgent` confidence persistence** — `confidence_score` is computed during search and not saved to `ZoteroItem` or `Source` frontmatter.
- **Async rewrite** — `PrismariumCoordinator` and the agents are synchronous; `ThreadPoolExecutor` offloads blocking I/O.
- **Encryption at rest** — vault files are plaintext; `fscrypt`, `gocryptfs` and `age` are deferred.

Axioms 5, 9 and 11 describe a stricter system than the code: chat can search Zotero (`zotero_search`),
a node can be renamed, which changes its slug, and a `Source` can be created by hand without a `zotero_key`. See
[suspected bugs](suspected-bugs.md#ontology-axioms-the-code-does-not-follow).
