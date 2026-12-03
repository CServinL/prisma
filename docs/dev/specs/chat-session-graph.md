# Chat session graph

- **Status:** implemented; see [Status](#status) below for what shipped and what is schema only
- **Verified against code:** partly. The node and edge tables were compared with
  `prismarium/agents/session_graph.py` and the models (see [Verification notes](#verification-notes)). Every other
  section moved here from `concepts/` unchanged and has not been checked; treat it as the design, and check the
  code before relying on a detail.

## What it is

How a [Chat](../concepts/chat.md) represents its own internal structure — not another vault node type, the
actual shape of what's inside `Chat.messages` since ADR-019's 2026-08-05 v2 schema. Before this,
a `Chat` was a flat `messages: list[ChatMessage]`, each carrying a flat `tool_calls` *summary*
(name + args, no result) and, since turn regeneration, an `alternates` list. Two things were
missing: intermediate tool-call results and reasoning steps were never persisted at all (they
existed only transiently inside `ChatAgent.respond()`'s tool loop, for the one completion call
that produced them), and there was no general way to ask "what produced this turn" beyond the
one special-cased `alternates` field.

The session graph reframes a chat as a **main line of `User <-> AI` turns, with everything else
— tool calls, reasoning steps, past regeneration attempts — as branches off that line**, not
competing with it for position in a flat list. This is what makes selective context loading
possible: the [`SessionOrchestrator`](#sessionorchestrator) walks the main line for free and only
follows a branch edge when a turn actually needs it, instead of "everything within a token
budget, oldest-first" (the pre-ADR-019 fixed formula) or "everything pre-compressed into one
Summary" (the [Excerpt](../concepts/chat.md), [ADR-015](../adr/ADR-015-chat-excerpt-context-model.md)).

Not a rename of the [knowledge graph](../concepts/graph-node.md) — that graph connects vault-wide *content*
(entities/relationships extracted from Notes/Sources across the whole vault, queried via
`GRAPH_CONTEXT`). This graph is scoped to *one chat session's own internal flow* — one graph per
`.sess` file — but `RECALL` (below) is not: since 2026-08-05 it also searches a bounded set of
*other* chats' graphs, each rebuilt the same way, at a discounted weight (see
[`RECALL`'s resolved behavior](#recalls-resolved-behavior)). A chat's `CITES` edges point *into*
the knowledge graph's vault nodes, but the session graph(s) and the knowledge graph remain
otherwise independent structures serving different questions — cross-chat `RECALL` still never
touches Kùzu, it's several of *this* graph shape, not a step toward the vault-wide one.

## Mental model (quick definitions)

Worth stating plainly, because all three are easy to get wrong by analogy to how chat UIs usually
look:

- **A turn is one message, not a pair.** `TurnNode` carries a single `role` (`user` *or*
  `assistant`). There is no node type for "a prompt and its reply together." What *feels* like a
  pair is just two adjacent `TurnNode`s connected by `NEXT` (list order — not even a real edge
  object) — a construction convention of `ChatAgent.respond()` (append a user `TurnNode`, then an
  assistant one), not a modeled relationship.
- **Regenerating with another model doesn't create a new turn.** It stays in the *same* slot:
  the superseded attempt moves to `TurnNode.alternates` (`REGENERATES` edge, containment) and the
  new attempt becomes that slot's current content. The main line never grows from regenerating —
  only that one turn's own history does. Each alternate is a full `TurnNode`, own `model` field
  included, so different models' answers to the same prompt stay directly comparable.
- **There are no spin-off threads.** A chat has exactly one main line (`NEXT`,
  `TurnNode → TurnNode`). Tool calls, reasoning, claims, recalls, and regeneration attempts are
  never new nodes *on* that line — they're branches hanging off one `TurnNode`, and they never
  rejoin it. "Everything an orchestrator might selectively pull in" is reached only by following
  a branch edge from a specific turn, on demand — not by there being a second timeline running
  alongside the first. If you're picturing a loop that peels off and comes back, that's actually
  the *tool-calling loop* inside `ChatAgent.respond()` (`MAX_TOOL_ITERATIONS`) — real iteration,
  but it happens entirely *while building one assistant `TurnNode`*, before that turn is ever
  appended to the main line. Its output becomes that turn's `tool_calls` list, not new turns.

## Node types

Every node type below has a stable `id: str` (uuid4, assigned at creation, immutable) — positional
addressing (list index) would reintroduce the exact fragility `pinned_turns` already has to work
around whenever a turn's position shifts.

| Node | Carries | Replaces | Status |
|---|---|---|---|
| `TurnNode` | `id`, `role`, `content: RichContent`, `timestamp`, `model`, plus the branch lists below, plus `media`, `attachments`, `attached_slugs` | the pre-ADR-019 `ChatMessage` — `tool_calls`/`footnotes`/`alternates` moved from flat fields to typed branches | Shipped |
| `ToolCallNode` | `id`, `tool`, `args`, `result`, `status` | the pre-ADR-019 `ToolCallRecord` — now with a persisted `result`, which the old flat summary discarded | Shipped |
| `ThinkingNode` | `id`, `thought`, `thought_number`, `revises`, `branches_from` | new — see "Thinking blocks" below. `revises`/`branches_from` schema only, see [Status](#status) | Shipped |
| `CitedClaimNode` | `id`, `index`, `claim_text`, `sources`, `relation` (`citation`\|`attribution`\|`relational`), `faithfulness_checked`, `qualifier`, `warrant`, `rebuts` | the three sourced relations of the pre-ADR-019 [Footnote](../concepts/claim.md) — see below | Shipped |
| `InferenceNode` | `id`, `index`, `claim_text`, `qualifier`, `warrant`, `rebuts` | the pre-ADR-019 `ai-inference` relation — see below | Shipped |
| `WarrantNode` | `id`, `text`, `backing` | new — see [Argumentation structure](#argumentation-structure-toulmin) | Shipped |
| `InlineMediaNode` | `id`, `kind` (`svg`\|`latex`\|`drawio`), `value`, `caption` | new — see [Media nodes](#media-nodes) and [Attachments](#attachments-human-turn-input) (both directions) | Shipped (`ATTACHES`/human-input direction only — see [Media nodes](#media-nodes) for the still-missing `PRODUCES` generator) |
| `AssetMediaNode` | `id`, `kind` (`jpg`\|`pdf`), `asset_path`, `caption` | new — split from `InlineMediaNode`, not a shared shape (see [Media nodes](#media-nodes)) | Shipped (same caveat as `InlineMediaNode`) |

`MediaNode` (used elsewhere in this doc) is `Annotated[InlineMediaNode | AssetMediaNode,
Field(discriminator="kind")]` — a type alias for the discriminated union, not its own class, same
pattern `ClaimNode` already is for `CitedClaimNode | InferenceNode`.

**`Footnote`/`FootnoteRelation` was replaced, not kept as flat attached data.**
`citation`/`attribution`/`relational` share real structure — each always has `sources`,
`claim_text`, and a meaningful `faithfulness_checked` — while what used to be the `ai-inference`
relation structurally never has `sources` and has nothing for `faithfulness_checked` to check at
all. One class trying to represent both was exactly the "union of two different shapes" problem
this codebase's other typed-modeling work (`RichContent`, the `Chat`/`ChatMessage` split) already
argues against. Splitting into `CitedClaimNode`/`InferenceNode` also folded the
inferred-vs-citation visual distinction (previously its own open item) into this work for free —
the UI distinction is a consequence of rendering two different node types, not a separate styling
decision layered on top of one uniform shape. See [Claim](../concepts/claim.md) for the full field reference.

## Edge types

| Edge | From → To | Meaning | Replaces | Status |
|---|---|---|---|---|
| `NEXT` | `TurnNode → TurnNode` | Main line: the user↔AI sequence | plain list order (unchanged — still implicit, no edge objects persisted) | Shipped |
| `INVOKES` | `TurnNode → ToolCallNode` | This turn triggered this tool call (a `RECALL` call is also an `INVOKES` edge) | the pre-ADR-019 `tool_calls` summary | Shipped |
| `REASONS` | `TurnNode → ThinkingNode` | This turn's reasoning steps | — new, see [Status](#status) | Shipped (unused) |
| `REVISES` | `ThinkingNode → ThinkingNode` | A later thought revises an earlier one | — new, see [Status](#status) | Shipped (unused) |
| `BRANCHES_FROM` | `ThinkingNode → ThinkingNode` | A thought forks an alternative reasoning path | — new, see [Status](#status) | Shipped (unused) |
| `REGENERATES` | `TurnNode → TurnNode` | This attempt superseded that one | the pre-ADR-019 `alternates` (containment, not a change in shape) | Shipped |
| `ASSERTS` | `TurnNode → CitedClaimNode \| InferenceNode` | This turn makes this claim | — | Shipped |
| `CITES` | `CitedClaimNode → Note \| Source \| Chat` | This claim's sourcing (into the knowledge graph's vault nodes, see above) — **not** from `TurnNode` directly, since an `InferenceNode` structurally has nothing to cite | the pre-ADR-019 `Footnote.sources` | Shipped |
| `PINNED_IN` | `TurnNode → Note` (the Excerpt) | This turn is source material for the Excerpt | `pinned_turns`/`excerpt_slug` (unchanged in shape) | Shipped |
| `RECALLS` | `TurnNode → any node` | This turn's `RECALL` pulled in this node beyond the default rolling history — persisted as `TurnNode.recalls: list[RecallRef]` (`{node_id, node_kind, chat_slug}`), a pointer only, never a duplicate of the recalled content | new, see [`RECALL`'s resolved behavior](#recalls-resolved-behavior) below | Shipped |
| `WARRANTS` | `CitedClaimNode \| InferenceNode → WarrantNode` | This claim's warrant — why its grounds support it | — new, see [Argumentation structure](#argumentation-structure-toulmin) | Shipped |
| `REBUTS` | `CitedClaimNode \| InferenceNode → CitedClaimNode \| InferenceNode` | This claim states an exception to, or contradicts, that one | — new, see [Argumentation structure](#argumentation-structure-toulmin) | Shipped |
| `PRODUCES` | `TurnNode → MediaNode` | This turn generated this media artifact | — new, see [Media nodes](#media-nodes) | Shipped (schema only — no generator produces `media` yet) |
| `ATTACHES` | `TurnNode → MediaNode` | This turn's input included this media artifact | — new, see [Attachments](#attachments-human-turn-input) | Shipped |
| `REFERENCES` | `TurnNode → Note \| Source \| Chat` | This turn's input pointed at this existing vault node | — new, see [Attachments](#attachments-human-turn-input) | Field shipped (`attached_slugs`); **not** a real graph edge, deliberately — see Attachments |

The key design call: `ToolCallNode`, `ThinkingNode`, `CitedClaimNode`, `InferenceNode`,
`WarrantNode`, and `MediaNode` are never on the main line — `NEXT` only ever connects `TurnNode`s.
"Just the conversation" is a trivial `NEXT` walk; everything an orchestrator might selectively
pull in is reached only by following a branch edge, on demand.

## Thinking blocks (sequentialthinking)

Motivated by [MCP's `sequentialthinking` reference server](https://github.com/modelcontextprotocol/servers/tree/main/src/sequentialthinking):
studied for its field shape, not adopted as an MCP integration (Prismarium has no MCP client — its
tool loop is pattern-based markers, per [ADR-014](../adr/ADR-014-chat-llm-backend-interface.md)'s
appendix). Its tool does no inference itself — a calling model drives it by invoking it
repeatedly, self-reporting one reasoning step per call; per its own docs, it "requires only
standard tool-calling capabilities... any LLM supporting basic function calls can use it."
`ThinkingNode`/`REVISES`/`BRANCHES_FROM` above are that shape, generalized onto this graph.

This matters most specifically for local, hardware-constrained deployments (today's
`qwen2.5-3b`/`qwen2.5:7b-32k`): a `THINK:`-style marker tool is a way to get reasoning-*shaped*
behavior out of a small model's existing compute budget, not a nice-to-have for a cloud-backed
deployment that could just use a native reasoning model directly. When to advertise the tool in
the system prompt: the natural gate is a model-category flag (`has_native_reasoning`, see
[ADR-019](../adr/ADR-019-persisted-format-governance-and-migrations.md) §3a, itself
deferred), not a separate mechanism.

## Argumentation structure (Toulmin)

**Schema shipped in `CHAT_SCHEMA_VERSION = 3`; populated from the model's own `FOOTNOTES_JSON`
self-report as of 2026-09-10** (`prismarium/agents/chat_agent.py`'s `_RawFootnote`/`_claim_from_raw`/
`_resolve_rebuts` — same typed-block-plus-deterministic-validation path `sources`/`relation`
already use, not prompt-behaviour coaching). Formal academic
writing is this chat harness's primary use case, and `CitedClaimNode`/`InferenceNode` alone only
cover two of the six elements of the [Toulmin model of
argumentation](https://en.wikipedia.org/wiki/Stephen_Toulmin#The_Toulmin_model_of_argumentation)
(the standard structure behind formal scientific/academic argument):

| Toulmin element | What it is | Mapping |
|---|---|---|
| Claim | The assertion being made | `CitedClaimNode`/`InferenceNode` (shipped) |
| Grounds (data) | The raw evidence behind the claim | already `CitedClaimNode.sources` — no new shape needed |
| Warrant | The logical bridge explaining *why* the grounds support *this* claim — often left implicit in informal writing, required to be explicit in formal academic writing | `WarrantNode` (implemented, v3) |
| Backing | Support for the warrant itself, if it's challenged | `WarrantNode.backing: list[str]` — structurally identical to `sources` (a list of vault-node references), so it's a field, not a new node type |
| Qualifier | Epistemic strength of the claim ("necessarily", "probably", "in certain conditions") — also covers "this is a hypothesis" (`tentative`) | `Qualifier` enum field on `CitedClaimNode`/`InferenceNode` — not a node |
| Rebuttal | Conditions under which the claim doesn't hold, or a direct counter-claim (also covers "limitation": an author's own rebuttal of their own claim) | `REBUTS` edge, `ClaimNode → ClaimNode` — reuses the existing claim types rather than inventing a `RebuttalNode` with the same shape |

Schema, as implemented:

```python
class Qualifier(str, Enum):
    certain = "certain"
    probable = "probable"
    possible = "possible"
    tentative = "tentative"    # covers "this is a hypothesis, not yet established"

class WarrantNode(BaseModel):
    id: str = Field(default_factory=_new_id)
    text: str                                        # the reasoning connecting grounds -> claim
    backing: list[str] = Field(default_factory=list)  # same shape as CitedClaimNode.sources

# added to CitedClaimNode and InferenceNode:
    qualifier: Qualifier | None = None
    warrant: WarrantNode | None = None   # containment, like alternates -- at most one
    rebuts: str | None = None            # another ClaimNode's id this one contradicts/excepts
```

`session_graph.py`'s `build_session_graph()` adds `WARRANTS` (claim → its `warrant`, when set)
and `REBUTS` (claim → `claim.rebuts`'s id, when set) to the per-session NetworkX graph — same
place `REVISES`/`BRANCHES_FROM` are added for `ThinkingNode`.

Migration v2→v3 (`_migrate_chat_v2_to_v3`) is a no-op identity function — every v3 field is new
and optional with a default, so there's nothing to restructure, only a version-number step
`VersionedModel` requires one callable per version for.

**Population and validation** (mirrors [Claim](../concepts/claim.md)'s `sources`/`relation` handling):
`FOOTNOTES_JSON` entries may optionally carry `qualifier`, `warrant`
(`{"text": ..., "backing": [...]}`), and `rebuts` (an integer — the *index* of another `[^N]`
footnote in the **same answer**, the only handle the model's self-report has; it never sees
stable node ids; `rebuts`, and the entry's own `index`, are both `StrictInt` with `index` also
`gt=0` — lax `int` would silently coerce `true`->`1` and `1.0`->`1`, and `0`/negative values are
strictly-typed but still not a real 1-based `[^N]` marker; `index` is the primary key everything
else in this pipeline keys off ([^N] matching, duplicate-index detection, `rebuts` resolution), so
the coercion there is the more consequential half of this fix).
`_RawFootnote` validates the shape of all three on parse — an unknown `qualifier` value, a
`warrant` with no `text`, or an `ai-inference` entry with non-empty `warrant.backing` (an
`InferenceNode` has no document behind it, so citing one is a self-contradiction) fails that
entry, same as an unknown `relation`. A duplicate `index`
across two entries in one self-report is dropped entirely, both copies — `by_index` (and the UI's
`id="chat-turn-N-claim-{index}"` DOM anchor) can't tell them apart, so every claim sharing that
index is untrustworthy, not just whichever `rebuts` targets it.
`_resolve_rebuts` then resolves a valid `rebuts` index to the target claim's real `id` (what the
schema/`REBUTS` edge above actually store); an index with no matching claim in the turn, or equal
to the claim's own index, drops the whole claim. `warrant.backing` is validated exactly like
`sources` (`ChatAgent._warrant_resolves`, alongside `_sources_resolve`) — an unresolvable backing
slug also drops the claim. Cross-turn `rebuts` is out of scope: the model's self-report has no way
to reference a claim from an earlier turn.

Dropping a claim can dangle *another* claim's already-resolved `rebuts` — claim B can resolve its
`rebuts` to claim A's real `id` while A is still a valid same-turn index, only for A to then get
dropped itself (its own invalid `rebuts`, or later, an unresolvable `sources`/`warrant.backing`
slug B has no bearing on). Left alone, B would survive with a `rebuts` id pointing at a claim no
longer in the turn — `session_graph.py`'s `REBUTS` edge would silently create a phantom, data-less
node for it (NetworkX auto-creates any edge endpoint that isn't already a node). `_prune_dangling_
rebuts` fixed-point-prunes this: any claim whose `rebuts` id doesn't match a currently-surviving
claim is dropped, repeated until a full pass removes nothing (handling a rebuttal chain, not just
one hop). Called from both `_resolve_rebuts` and the end of `ChatAgent.respond()`'s filter, since
each drops claims for reasons the other has no visibility into.

**Open question, not yet resolved:** can `WarrantNode.backing` / `CitedClaimNode.sources` include
a `MediaNode.id` (e.g. "this claim is backed by this diagram"), not just vault slugs? `sources` is
currently documented as vault-wide (Note/Source/Chat), while a `MediaNode` is session-local —
extending citability to session-local nodes is a contract change, not just an added field, and
was deliberately left unresolved rather than guessed at — `sources`/`backing` stay vault-slug-only
for now.

## Media nodes

**Shipped (schema + the human-input/`ATTACHES` direction) — no generator exists for the
assistant-output/`PRODUCES` direction (`TurnNode.media`), for any of the four kinds.** Distinct
from `RichContent.format` (`prismarium/schema_gov/content.py`), which already has dormant `svg`/
`latex` support — but that tags the format of an *entire turn's content*. `MediaNode` is for a
normal markdown turn that also *produces* an attached artifact (a diagram, a figure, a formula) —
same "branch off the turn" pattern as `ToolCallNode`/`ClaimNode`, not a competing mechanism.

Split into two node types, not one class with two always-partly-empty fields, and not one class
per format either — svg/latex/drawio are structurally identical (small text, stored inline);
jpg/pdf are the genuinely different shape (binary, stored as a file). Same reasoning
`CitedClaimNode`/`InferenceNode` were split on:

```python
class MediaKind(str, Enum):
    svg = "svg"
    latex = "latex"
    drawio = "drawio"
    jpg = "jpg"
    pdf = "pdf"

class InlineMediaNode(BaseModel):
    id: str = Field(default_factory=_new_id)
    kind: Literal[MediaKind.svg, MediaKind.latex, MediaKind.drawio]
    value: str                      # inline XML/text source
    caption: str | None = None

class AssetMediaNode(BaseModel):
    id: str = Field(default_factory=_new_id)
    kind: Literal[MediaKind.jpg, MediaKind.pdf]
    asset_path: str                 # vault-relative path, served via vault/assets/
                                     # (asset_rewrite.py), never base64-inlined into the .sess
                                     # file -- inlining a binary would reopen exactly the
                                     # file-growth problem RECALL's reference-not-copy design
                                     # already exists to avoid
    caption: str | None = None

# type alias used throughout this doc and the code -- not a class of its own,
# same pattern as ClaimNode:
MediaNode = Annotated[InlineMediaNode | AssetMediaNode, Field(discriminator="kind")]
```

`pdf` was added after this section was first written — not part of the original Toulmin/media
design pass, but folded in once [attachment promotion](#attachments-human-turn-input) needed a
fifth kind that isn't svg/latex/drawio/jpg. It's an `AssetMediaNode` like `jpg`, not `InlineMediaNode`
(same binary-vs-text split reasoning), and it's the one kind with a real, working conversion path
(PDF→MD, see [Status](#status)) — everything else on this page stays schema-only.

`TurnNode.media: list[MediaNode] = []`, edge `PRODUCES` (`TurnNode → MediaNode`).

**Scope honesty, same caveat `ThinkingNode` already carries — still true for the *assistant output*
side specifically.** Nothing in the codebase generates SVG, LaTeX, draw.io XML, or images/PDFs as
`media` today — no `GENERATE_DIAGRAM:`-style tool exists, and `PRODUCES` has no real producer.
What this unlocks is *where* such a tool's output would live in the graph, the day one is built,
without another schema bump. The *human input* side (`attachments`) is a different story — see
below, it's fully wired end to end for jpg/pdf.

See the [open question above](#argumentation-structure-toulmin) — the same citability question
(can a claim's `sources` point at a `MediaNode.id`?) applies here too, and stays unresolved the
same way.

## Attachments (human turn input)

**Shipped**, including the upload/promote endpoints below.
`MediaNode`/`PRODUCES` above is content the *assistant* generates. This is the input-side mirror:
a human turn can bring in an image, a diagram, a LaTeX snippet, or a reference to an existing
vault node, extending plain text with attached data rather than making the model re-derive or
re-search for it.

No new node types — this reuses both shapes already on the table, only adding the fields that say
"this came in as this turn's input":

```python
# added to TurnNode:
    attachments: list[MediaNode] = Field(default_factory=list)  # image/diagram/latex the
                                                                  # human attached this turn
    attached_slugs: list[str] = Field(default_factory=list)     # vault Note/Source/Chat slugs
                                                                  # the human referenced this turn
```

- **`attachments`** is exactly `MediaNode` (`InlineMediaNode | AssetMediaNode`) — the *only* thing
  that differs from an assistant-produced one is which edge points at it (`ATTACHES` vs.
  `PRODUCES`, both added by `build_session_graph()`). Same two node types, direction carried by
  the edge, not a third/fourth type with the same fields.
- **`attached_slugs`** reuses `CitedClaimNode.sources`'s shape (`list[str]` of vault slugs) at the
  turn level instead of the claim level — the human is pointing at an existing Note/Source/Chat,
  not attaching new content. Conceptually a `REFERENCES` edge, but deliberately **not** added to
  the NetworkX session graph — same reasoning `CITES`/`sources` are never graph edges either: it
  points outside the session's own structure, into the vault, so it's resolved as plain reference
  data at content-assembly time, not part of this graph.
- Convention by role (expected on human turns), not a hard schema constraint — same looseness this
  codebase already accepts elsewhere (e.g. "Sources are read-only" is enforced by nothing either).

**Two real endpoints, not just schema — fully implemented, both directions of the flow:**

- `POST /chats/{slug}/attachments/upload` — multipart, all five kinds. `jpg`/`pdf` sniffed by
  magic bytes; `svg`/`drawio` by real XML content (`<svg`/`<mxfile`); `latex` (no reliable content
  marker of its own — a bare formula snippet has no `\documentclass`) falls back to the filename
  extension. `jpg`/`pdf` write an *ephemeral* file under `<chats_dir>/<slug>-attachments/` and
  return an `AssetMediaNode`; `svg`/`latex`/`drawio` are small text, decoded and returned directly
  as an `InlineMediaNode`, no file written. Either way the client includes the response in its
  next `POST /chat` call. `svg`/`latex`/`drawio` can also skip this endpoint entirely and be built
  client-side (pasted source) instead of uploaded as a file — added 2026-08-18 alongside real file
  upload, after cservinl pointed out nobody hand-writes SVG/LaTeX/drawio source; pasting was
  originally the *only* path for these three, which was the actual gap.
- `POST /chats/{slug}/attachments/promote` — the L1/L2 → L3 step described below. Takes any
  attachment (an already-uploaded `AssetMediaNode`, or a client-built `InlineMediaNode`) and
  writes it as a real vault [Note](../concepts/note.md) with a companion file
  (`VaultService.create_note()` + a `<slug>.<ext>` companion, `COMPANION_EXTS` extended with
  `.jpg`/`.jpeg`/`.tex`/`.drawio` for this). Stays plain `type: note` — not auto-promoted to
  `type: source`, since that needs bibliographic fields this endpoint has no way to know; the
  existing manual type-badge toggle still applies afterward if wanted. Marks the knowledge graph
  stale (`_indexer.mark_stale()`), same as `zotero_import()`.

**Interaction with [memory tiers](#memory-tiers-l1--l2--l3) — this is where L1/L2/L3 stops being
just naming and becomes an actual user-facing choice.** An attachment sent via `POST /chat` is the
user deliberately bringing something into *this* turn, so by construction it belongs in L1 for
that turn — inlined into that turn's message content the same way `RECALL`'s dereferenced hits
are. Once that turn eventually rolls off `bounded_history()`'s window, the attachment rolls off
with it into L2, reachable afterward only via `RECALL`, scoped to this one chat (or a capped set
of recent others). **Promoting** is the deliberate move to L3: a real vault Note, indexed by
`SEARCH_VAULT`/`GRAPH_CONTEXT`, reachable from *any* chat, outliving this one entirely — the same
distinction the mechanism was named for.

**Real, undisguised gaps, precisely scoped:**

- `svg`/`latex`/`drawio` (all three, in `media` and `attachments` alike): stored and shown as an
  unstyled code block, never actually rendered as a diagram/formula. No pipeline exists.
- `jpg`: stored, servable (`GET /vault/assets/{path}`, `.jpg` was already in `_ALLOWED_ASSET_EXTS`
  before this pass), and shown in the UI as a real `<img>` — but the *model* still can't see it.
  `ChatLLM.complete()` (`prismarium/services/chat_llm.py:152`) takes `messages: list[dict]` of plain
  `{"role", "content": str}` — no multimodal/vision path exists anywhere in the transport layer.
  This is unchanged by attachment promotion; promoting a jpg makes it a searchable vault Note, not
  a visible one.
- `pdf` is the one case that's *not* fully gapped: once promoted, `ensure_md_format()` runs real
  PDF→MD text extraction (`pdf_bytes_to_md()`, the same conversion `POST /zotero/import` uses,
  generalized in this pass to not require Zotero — see [Status](#status)) — so a promoted PDF's
  *extracted text* genuinely can reach the model later, via `SEARCH_VAULT` or a future turn's
  `attached_slugs`. What's still missing is the raw PDF file itself being visible to the model
  (same transport gap as jpg) — only its converted text is.

## Memory tiers (L1 / L2 / L3)

**Not a schema change — this section documents existing, shipped behavior under names it didn't
have before.** Three tiers, by how far a piece of information is from "actively in the next
completion call":

| Tier | What it is | Mechanism (already shipped) |
|---|---|---|
| **L1** | Active — sent to the model this turn | `SessionOrchestrator.full_system_prompt()` (system prompt + tool section + Excerpt, **never** trimmed) + `bounded_history()` (main line turns that fit `max_history_tokens`) + the current turn + tool-result text injected mid-loop (`chat_agent.py`'s `messages.append({"role": "user", "content": f"Tool result:..."})`, transient — never persisted as such) |
| **L2** | In *this chat's* own session graph, not sent by default | `TurnNode`s `bounded_history()` dropped, plus non-active branches (`tool_calls`/`thoughts`/`claims`/`alternates` of turns not currently in play) — reachable only via same-chat `RECALL`, which returns a `RecallRef` with `chat_slug=None` |
| **L3** | Vault-wide, and other chats' own session graphs | Vault: `SEARCH_VAULT` (ChromaDB) / `GRAPH_CONTEXT` (Kùzu knowledge graph) — recorded generically as a `ToolCallNode`. Other chats: cross-chat `RECALL` (`_recent_other_chats()`, capped at `_RECALL_CROSS_CHAT_LIMIT=8`, weighted ×`_RECALL_CROSS_CHAT_DISCOUNT=0.7`) — same `RECALL` tool, but the resulting `RecallRef.chat_slug` carries the *source* chat's slug (non-`None`) |

The L1/L2 boundary is exactly what `bounded_history()`'s token trim already draws. The L2/L3
boundary (same-chat vs. cross-chat) is exactly what `RecallRef.chat_slug` (`None` vs. set) already
encodes — both boundaries were already load-bearing in the code, just unnamed as a tier system
until now.

One existing feature is best understood as "promote L2/L3 content to permanent L1": pinning a
turn (`pinned_turns`) folds it into the Excerpt, which — unlike ordinary history — is exempt from
`bounded_history()`'s trim entirely. Pinning isn't a new mechanism; it's the tier system's existing
promotion path.

## SessionOrchestrator

The graph only answers "what *could* be loaded." A distinct component, the
**`SessionOrchestrator`**, is responsible for deciding what actually loads *this turn* (this is
the L1 default-assembly step above), replacing `ChatAgent`'s current fixed, uniform policy
(`_full_system_prompt()`/`_bounded_history()`: system prompt + tool section + Excerpt always,
raw history by token budget, oldest first, regardless of relevance) with an actual per-turn
selection decision over the graph. Not necessarily the same component as `ChatAgent` itself,
which today conflates "decide what context to send" with "run the tool-calling loop."

**Resolved (2026-08-05): relevance is decided in two separate places, neither of which is a new
loop.** This is the part worth being precise about, since it's easy to misread as "RECALL runs
its own search loop":

1. **Deciding *whether* anything's missing is the model's job, not the orchestrator's — expressed
   through the existing tool loop, not a new one.** The orchestrator's own default assembly is
   deliberately *not* relevance-aware: a cheap, no-LLM-call, purely algorithmic pass (existing
   precedent — `ChatAgent.excerpt_mode()`, `_bounded_history()`'s token trim are both deterministic
   thresholds already). Main-line `NEXT` walk bounded by the token budget, Excerpt always included,
   plus the *current* turn's own hot branches — that's it, no scoring, no ranking. It can't do
   better than that algorithmically: a similarity threshold over the whole graph, computed
   speculatively every turn whether needed or not, is an approximation, not understanding, and
   would cost an embedding pass on every turn even when nothing old is relevant. So the judgment
   of "am I missing something from earlier" (i.e. "should I go get L2/L3") is left entirely to the
   model, expressed the same way `SEARCH_VAULT`/`GRAPH_CONTEXT` already are: `RECALL:` is just a
   fourth marker tool in `chat_tools.py`'s `TOOLS` registry, invoked inside `ChatAgent`'s
   *existing* `MAX_TOOL_ITERATIONS` tool-calling loop. No RECALL-specific loop gets opened — it's
   one more option in the loop that's already there.
2. **Deciding *what's relevant*, once the model actually calls `RECALL`, is a single ranked pass —
   not iterative either.** One query embedding (`ChromaIndexer.embed_query()`), one cosine scan
   over the session graph's node texts, one greedy pack against the remaining token budget
   (`_pack_within_budget()`) — see "`RECALL`'s resolved behavior" below for the mechanics. There's
   no refinement loop inside a single `RECALL` call; if the first pass doesn't surface what the
   model needed, the model just calls `RECALL` again (bounded by `MAX_TOOL_ITERATIONS`, same as
   any other tool call repeating), it isn't the *ranking* itself iterating.

This is what makes it genuinely circular rather than a pipeline stage: the orchestrator feeds the
model context, the model's output (a tool call, a claim, a `RECALL` query) feeds new nodes back
into the graph, which the *next* turn's default assembly can itself walk over — but "circular"
describes the turn-over-turn relationship between orchestrator and model, not a search loop
inside `RECALL` itself.

### `RECALL`'s resolved behavior

- **Scope: the whole session graph, not just branches.** `_bounded_history()` already drops
  entire `TurnNode`s once the token budget is exceeded, oldest-first — a long conversation loses
  main-line turns today, not just tool results. `RECALL` searches everything (rolled-off
  `TurnNode`s included — i.e. all of L2), which is the actual fix for "old turn referenced, already
  dropped" — not a narrower tool-result-only feature.
- **Engine: NetworkX for structure, an in-memory cosine scan for search — deliberately not Kùzu,
  and deliberately not a second Chroma collection either.** A session's own graph is small (dozens
  to a few hundred nodes even for a long chat); a full graph database or vector-index engine is
  the wrong tool at that scale. Considered and rejected: an in-memory-per-session Kùzu instance
  (`kuzu.Database(":memory:")` is real, verified against the installed `kuzu==0.11.3` API) —
  rejected because it's still a full DB engine for something this small, and its default
  `buffer_pool_size` (~80% of system RAM) is sized for one shared vault-wide instance, not N
  per-session ones. Also considered and rejected: a second, session-scoped ChromaDB collection —
  `ChromaIndexer` has exactly one hardcoded `"vault"` collection with no filter/multi-collection
  precedent, and chromadb's own indexing machinery is unneeded overhead for a few hundred vectors.
  What's actually built: `networkx.MultiDiGraph` (directed, multi-edge — a `TurnNode` can have
  several distinct edge types) built fresh from the `.sess` file's nodes/edges per active session,
  in-memory only, discarded when idle — no persistence, no staleness-vs-`.sess` drift to manage,
  essentially free to rebuild at this scale (`SessionOrchestrator.graph_for()`). `networkx` was
  already an installed *transitive* dependency (via `docu-craft`/`sysatlas`, not `kuzu`) — now
  declared directly in `pyproject.toml`. For the semantic-match half, `RECALL` reuses
  `ChromaIndexer.embed_texts()`/`embed_query()` (the same Ollama/OpenAI-compatible embedding call
  the vault index already uses — chromadb does no embedding of its own) to compute vectors, then
  does a plain numpy cosine scan over the session graph's own nodes — no chromadb collection or
  index involved at all. **Kùzu stays exactly what it already is — the vault-wide knowledge
  graph, untouched. ChromaDB stays exactly what it already is too — only its embedding-computation
  method is reused, its vault collection is never touched by `RECALL`.**
- **Trust carries forward, doesn't reset.** A recalled node was already wrapped as untrusted when
  first retrieved (`injection_defense.py`) — recalling it later must preserve that wrapping, not
  silently upgrade it to "trusted" just because it's now framed as "from the session" rather than
  "from the world."
- **Storage vs. context are different shapes.** The persisted `.sess` file stores `RECALL`'s
  result as a *reference* edge (`recalls: <node_id>`), not a duplicate of the text — otherwise
  every recall compounds the exact file-growth problem this redesign exists to fix. The
  dereferenced, fully-inlined text only exists in that turn's in-memory completion-call assembly,
  same as today's tool results are never persisted verbatim either.
- **Bounded the same way as everything else — no separate recall-depth limit, because there's
  nothing to bound inside a single call.** Each `RECALL` invocation does exactly one embed-rank-pack
  pass (see [SessionOrchestrator](#sessionorchestrator) above); a model that needs more just calls
  `RECALL` again, which is bounded the same way any repeated tool call already is, by the existing
  `MAX_TOOL_ITERATIONS` loop.
- **Not-found degrades, doesn't error** — same posture as `_regenerate_excerpt_now`'s
  `"(nothing pinned yet)"` and `_verify_claim`'s (renamed from `_verify_footnote`) silent skip.
- **Resource-aware via the existing lease mechanism, not a new one.** `resource_lock.lease()`
  already arbitrates shared local-compute contention (why `ChatLLM` takes a `priority` param, why
  `_chat_blocked_reason()` checks KG/Chroma activity) — but it retries internally for up to
  `max_wait=10.0s` by default before yielding `False`, not a fail-fast check. `RECALL`'s embedding
  call requests the same lease with an explicit short override —
  `resource_lock.lease(..., priority="interactive", max_wait=0.5)`, matching `ChatLLM`'s own
  `priority="interactive"` pattern for live chat — and degrades immediately to a cheap
  recency-order fallback on denial, rather than waiting or adding load to an already-stressed
  local machine.
- **Advertised unconditionally (all models)** — unlike `THINK:`, which stays gated by the
  deferred model-category flag (§3a). `RECALL` is core memory/retrieval, not a reasoning-shape
  emulation for weak models.
- **Size-aware.** Queries with an actual remaining-budget parameter
  (`context_window - already-assembled tokens`, the same accounting `respond()`'s existing
  overflow check already does), ranks candidates by relevance, greedily packs until the budget is
  exhausted — proactively self-limiting, not relying on the post-hoc overflow check to fail the
  whole turn the way an unbounded recall could.

## Relations

- Generalizes structure formerly flat inside [Chat](../concepts/chat.md) (`ChatMessage.tool_calls`/
  `alternates`) and replaces the pre-ADR-019 [Footnote](../concepts/claim.md)/`FootnoteRelation`
  (`CitedClaimNode`/`InferenceNode`, see "Node types" above).
- `CITES` edges (from `CitedClaimNode`, not `TurnNode`) point into
  [Note](../concepts/note.md)/[Source](../concepts/source.md)/`Chat` — the same resolution target as the pre-ADR-019
  `Footnote.sources`. `WARRANTS`/`REBUTS`/`PRODUCES`/`ATTACHES` edges (see above) stay entirely
  within the session graph — they don't point into the vault.
- `PINNED_IN` edges point at a chat's Excerpt [Note](../concepts/note.md), same as `pinned_turns`/
  `excerpt_slug` (unchanged in shape by this redesign).
- **Attachment promotion crosses that boundary deliberately** — `POST /chats/{slug}/attachments/
  promote` (see [Attachments](#attachments-human-turn-input)) turns a session-local `MediaNode`
  into a real vault [Note](../concepts/note.md). Not a graph edge either direction: once promoted, the session
  graph's only trace is whatever `attached_slugs` a later turn adds — the session graph and the
  vault stay two separate structures, same posture as `RECALL` never touching Kùzu.
- Distinct from the vault-wide [GraphNode](../concepts/graph-node.md) knowledge graph — see "What it is"
  above. `RECALL`'s NetworkX-backed traversal is deliberately a separate structure from Kùzu's
  vault-wide graph, not an extension of it.

## Status

Shipped 2026-08-05 (ADR-019 v2, `CHAT_SCHEMA_VERSION = 2`, with a v1→v2 migration for chats saved
before this cutover): the v2 node/edge taxonomy above (the v3 rows — Toulmin, media, attachments —
shipped later, see the dated entries below), `SessionOrchestrator` (default assembly + `graph_for()`),
and `RECALL` (`chat_tools.py`'s `TOOLS`
registry) — all backed by tests, including a real (not mocked) short `max_wait` exercise of
`resource_lock.lease()`'s degrade path. The frontend (`+page.svelte`) renders `claims`/`thoughts`/
`recalls` per turn, styled per node kind.

**Cross-session `RECALL` — also shipped 2026-08-05, same day it was raised.** `RECALL` now also
searches a bounded set of *other* chats' session graphs, not just the active one — cservinl's
framing: other chats searched "with a lower grade of attention" than the current one.

- **Scope cap**: only the `_RECALL_CROSS_CHAT_LIMIT` (8) most-recently-modified *other* chats
  (`VaultService.list_chats()`, sorted by `modified_at`) get their graph rebuilt and embedded per
  `RECALL` call — cservinl's justification: recalling every chat in the vault gets more expensive
  without bound as the vault grows, and the most recently active other chats are the ones most
  likely to actually be relevant to what's being discussed right now, so that's the
  well-justified place to cut rather than an arbitrary one. This is what keeps the engine-choice
  argument ("a session's own graph is small enough to rebuild for free, every call") true even
  with cross-chat search on — the cap bounds it back down to single-chat scale × a constant,
  not vault-wide scale.
- **The discount**: cross-chat candidates' cosine scores are multiplied by
  `_RECALL_CROSS_CHAT_DISCOUNT` (0.7) before ranking — an in-chat match wins unless a cross-chat
  one is substantially more relevant.
- **Addressing**: `RecallRef` gained `chat_slug: str | None` (`None` = same chat, otherwise the
  source chat's slug) — `node_id` alone is only unique within one chat's own graph. This is also
  the exact field the [memory tiers](#memory-tiers-l1--l2--l3) section above uses to distinguish
  L2 from L3.
- **Degrade path drops cross-chat entirely, doesn't guess**: when the embedding lease is denied
  or fails, `RECALL` degrades to recency order for the *active* chat only — there's no principled
  way to interleave cross-chat recency against a discount weight without embeddings, so it isn't
  attempted.
- **Active chat excluded** from its own cross-chat search (`_recent_other_chats()`) — its own
  candidates already arrive via `session_graph`, tagged `chat_slug: None`; nothing about this
  path re-adds them a second time, self-tagged.
- **Not free just because it's capped**: `list_chats()` fully parses every `.sess` file in the
  vault just to read `modified_at` off each, before the cap even applies — see the comment on
  `_recent_other_chats()`. Fine at today's vault-chat-count scale; a real per-turn latency
  regression here would call for a lightweight slug+`modified_at`-only listing, not a smaller cap.

**Documented 2026-08-17, no code change**: the [memory tiers](#memory-tiers-l1--l2--l3) section —
purely naming for `bounded_history()` + `RecallRef.chat_slug`'s existing L1/L2/L3 split, and the
[mental model](#mental-model-quick-definitions) section clarifying turn/pair/regeneration/branch
terminology.

**Implemented 2026-08-17 on branch `chat-schema-v3-toulmin-media-attachments`, not yet merged to
`main` (working tree clean, PR not yet opened — blocked on a `gh auth login` re-auth, not on any
remaining code) — `CHAT_SCHEMA_VERSION = 3`, backend, and frontend, all three commits:**

- **Toulmin argumentation extension** — `WarrantNode`, `Qualifier`, `qualifier`/`warrant`/`rebuts`
  fields on `CitedClaimNode`/`InferenceNode`, `WARRANTS`/`REBUTS` graph edges. See
  [Argumentation structure](#argumentation-structure-toulmin). Covered by
  `tests/unit/storage/test_vault_models_chat.py` and `tests/unit/agents/test_session_graph.py`.
  Renders in the UI (qualifier badge, warrant text + backing links, a "rebuts" jump-link) — nothing
  populates the fields yet, so this is currently dead code path in practice, exercised by tests
  only, exactly like `ThinkingNode` below.
- **`InlineMediaNode`/`AssetMediaNode`** (the `MediaNode` union) — kinds `svg`/`latex`/`drawio`
  (inline) and `jpg`/`pdf` (asset-backed), `PRODUCES` edge for assistant-generated media. Still no
  generator exists for *any* kind (`ThinkingNode`-style honesty holds) — but `jpg`/`pdf` do have a
  real producer now, just from the human side: attachment upload (below), not generation.
- **Attachments** — `TurnNode.attachments`/`attached_slugs`, `ATTACHES` graph edge (`REFERENCES`
  is a documented concept, not a graph edge — see [Attachments](#attachments-human-turn-input)).
  Two new endpoints, both tested (`tests/unit/server/test_chat_route.py`):
  - `POST /chats/{slug}/attachments/upload` (multipart, jpg/pdf only, sniffed by magic bytes) —
    writes an *ephemeral* file under `<chats_dir>/<slug>-attachments/`, returns an `AssetMediaNode`
    for the client to include in its next `POST /chat` (`ChatRequest.attachments`/
    `attached_slugs`, also v3). svg/latex/drawio need no upload step — built client-side, sent
    directly, no ephemeral file at all.
  - `POST /chats/{slug}/attachments/promote` — turns any attachment (ephemeral upload or inline)
    into a real vault [Note](../concepts/note.md) with a companion file (`VaultService.create_note()` +
    `COMPANION_EXTS`, gained `.jpg`/`.jpeg`/`.tex`/`.drawio` this pass), referenced going forward
    via `attached_slugs` — the L1/L2 → L3 promotion path the [memory tiers](#memory-tiers-l1--l2--l3)
    section anticipates. A promoted `.pdf` gets a real extracted body (see below), not an empty one.
  - `GET /models` — lists available models (Ollama `/api/tags`, degrading to just the current model
    for other providers or on failure) — not attachment-specific, but shipped alongside this work to
    populate the frontend's per-turn regenerate model picker (`RegenerateTurnRequest.model` already
    accepted any model name; only discovery was missing).
  - Frontend: compose-box attachment toolbar (file picker, inline svg/latex/drawio textarea, vault-
    slug reference input, pending chips), and turn rendering for `media`/`attachments`/
    `attached_slugs` (jpg → `<img>`, pdf → link, svg/latex/drawio → labeled unrendered code block,
    slugs → clickable chips) — via a shared blob-URL cache for the auth-header gap plain `<img src>`
    can't close (same pattern `htmlFrameSrc` already used for HTML notes). `npx svelte-check`
    (0 errors) and `npm run build` clean; **verified live in the desktop app (2026-08-18)**
    — chat, THINK, vault-topic priming, relation classification, and svg/latex/drawio upload
    all exercised against a real vault and a real OpenRouter backend.
  - **Closed along the way, not new schema**: the PDF→MD gap tracked in `TODO.md` since 2026-08-11
    — promoting a PDF attachment made it load-bearing rather than a future nice-to-have.
    `zotero_routes.py`'s `_pdf_bytes_to_md` moved to `vault.py` as `pdf_bytes_to_md()` (no Zotero
    dependency, belongs at the service layer both callers share); `ensure_md_format()` now branches
    on `.pdf` the same way it already branched on `.html`; `generate_md_format()`
    (`POST /notes/{slug}/md`) resolves the real companion via `find_companion()` instead of only
    ever accepting `node.path.suffix == ".html"`. Also found and fixed in the same pass:
    `get_note()` never populated `original_ext` at all (only `get_source()` did) — see
    [Note](../concepts/note.md#fields).
- **Migration**: `_migrate_chat_v2_to_v3` is a no-op identity function (purely additive schema,
  nothing to restructure) — covered by `test_v2_chat_migrates_to_v3_with_empty_defaults`.
- **Committed JSON schemas regenerated**: `schemas/warrant-node.schema.json`,
  `schemas/inline-media-node.schema.json`, `schemas/asset-media-node.schema.json` added;
  `schemas/{chat,turn-node,cited-claim-node,inference-node}.schema.json` updated. Drift test
  (`tests/unit/storage/test_schema_export.py`) green.
- **Still open, deliberately unresolved rather than guessed at**: whether `CitedClaimNode.sources`
  / `WarrantNode.backing` can reference a session-local `MediaNode.id`, not just vault-wide slugs
  — `sources`/`backing` stay vault-slug-only for this pass.
- **Real, undisguised gaps that remain** (not schema issues, transport/pipeline ones): a `jpg`
  attachment can't be *seen* by the model — `ChatLLM.complete()` is text-only, no multimodal path.
  `svg`/`latex`/`drawio` never render as an actual diagram/formula, only as code. Neither has a
  generator either (nothing produces `media`, the assistant-output side, at all).

**Implemented 2026-08-18, same branch — `CHAT_SCHEMA_VERSION = 4`:**

- **`ThinkingNode` population.** `has_native_reasoning: bool` (default `True`) added to
  `ChatConfig`, threaded through the same read-only property chain `context_window` already
  uses (`ChatLLM` → `SessionOrchestrator` → `ChatAgent`) — no new plumbing pattern. A `THINK:`
  marker tool (`chat_tools.py`'s `TOOLS` registry) is advertised in the system prompt only when
  `has_native_reasoning` is `False`; `respond()` diverts a matched `THINK:` line entirely into
  `TurnNode.thoughts` (not also `tool_calls`, unlike `RECALL`'s dual bookkeeping — a THINK step
  has nothing distinct to say in both places). `revises`/`branches_from` are still schema-only —
  nothing generates a `THINK:` line referencing another thought's id yet.
- **`relation` taxonomy split**: `CitedClaimNode.relation`'s old merged `citation` ("direct quote
  or close paraphrase") split into `citation` (verbatim quote) and a new `paraphrase` (close
  restatement). `_migrate_chat_v3_to_v4` is a deliberate no-op — old `"citation"` data is
  genuinely ambiguous and is left as-is under the narrower meaning, not reinterpreted. Frontend
  gained a 5th `.claim-box-*`/`.claim-ref-*`/`.claim-relation-*` color variant (amber) alongside
  the existing four.
- **"Copy vault slug" button** on the vault item viewer toolbar (`navigator.clipboard.writeText`
  — first clipboard usage in this frontend) — pairs with the chat compose box's pre-existing
  `vault slug…` attach input, which already accepted a pasted slug with no validation.

Still genuinely open:

- **`RECALL` relevance-ranking quality** — cosine similarity over `embed_texts()` vectors is the
  current ranking; nothing about the taxonomy or storage model would need to change if the ranking
  approach itself is later revisited, since ranking is purely an in-memory concern at query time.
- **Cross-chat scope beyond "N most recent"** — an explicit per-chat opt-in/link (rather than
  purely recency-driven) was considered and deliberately not built this pass — bigger scope than
  extending `RECALL`, would need its own UI/config, and recency already gives a reasonable default
  without asking the user to curate anything up front.

**Implemented 2026-09-10 — Toulmin `qualifier`/`warrant`/`rebuts` population** (Phase B of the
knowledge-graph-tools grand plan, no schema/migration change — the v3 fields above had shipped
with nothing populating them):

- `_RawFootnote` (`prismarium/agents/chat_agent.py`) validates the three optional keys on parse —
  same terms as `relation`, a malformed value fails that entry rather than silently degrading.
- `_resolve_rebuts` translates the model's same-turn `[^N]` index (the only handle its self-report
  has) into the target claim's real `id`; an index with no matching claim, or equal to the claim's
  own, drops the whole claim. Cross-turn `rebuts` stays out of scope.
- `_prune_dangling_rebuts` fixed-point-drops a claim whose `rebuts` target was itself dropped
  (its own bad `rebuts`, or later an unresolvable `sources`/`warrant.backing` slug) — added after
  a PR #105 Copilot review caught the gap: without it, a surviving claim could keep a `rebuts` id
  pointing at nothing, and `session_graph.py`'s `REBUTS` edge would silently create a phantom node
  for it.
- Two more findings from the same PR #105 review round: `rebuts` is `StrictInt`, not plain `int`
  (lax `int` silently coerced `true`->`1`/`1.0`->`1` into a real `REBUTS` edge from a malformed
  value); and a duplicate `index` across two entries in one self-report now drops both/all of
  them, rather than `by_index` picking one arbitrarily while the UI's DOM anchor picks another.
- Copilot's cross-reference from the `rebuts`-coercion finding pointed at the *entry's own*
  `index` field too, which had the identical plain-`int` gap and is the more consequential of the
  two -- `index` is the primary key `[^N]` matching, duplicate-index detection, and `rebuts`
  resolution all key off. Also switched to `StrictInt`.
- Same finding, one more layer: `StrictInt` alone still let `0`/negative values through
  (strictly-typed, but not a real 1-based marker) — added `gt=0`.
- Separately: `system_prompt_footnote_section()`'s `warrant` description defined it purely as
  "why the sources support this claim," but `InferenceNode` (`ai-inference`, always empty
  `sources`) is schema-supported for `warrant` too — the model had no coherent instruction for
  that case. Reworded to cover both: sourced claims (why the sources support it) and
  `ai-inference` (the reasoning process itself, `backing` left empty).
- `ChatAgent._warrant_resolves` validates `warrant.backing` exactly like `_sources_resolve`
  validates `sources` — an unresolvable slug drops the claim.
- `system_prompt_footnote_section()` declares the three keys and their vocab as an optional
  addition to the existing `FOOTNOTES_JSON` block — no new prose behaviour to teach, just a typed
  slot the model may fill in.
- Frontend's rebuts jump-link (dead code since the schema-only pass — it assumed `claim.rebuts`
  was an index) fixed to resolve the `id` it actually receives back to the target's index.
- Later PR #105 round: `ai-inference` + non-empty `warrant.backing` is a self-contradiction (an
  `InferenceNode` has no document behind it) — rejected at parse time, and also at the
  no-grounding override's second `InferenceNode` construction site, which could otherwise carry a
  collapsed `CitedClaimNode`'s legitimately-backed warrant across the type boundary.
- See [Argumentation structure](#argumentation-structure-toulmin) for the full validation rules.

## Verification notes

Checked against `build_session_graph` in `prismarium/agents/session_graph.py`:

- Eleven of the fifteen edge types in the table are created as graph edges: `NEXT`, `INVOKES`, `REASONS`, `REVISES`,
  `BRANCHES_FROM`, `REGENERATES`, `ASSERTS`, `WARRANTS`, `REBUTS`, `PRODUCES` and `ATTACHES`.
- The other four are not edges in that graph. They are persisted fields that play the same role: `CITES` is
  `CitedClaimNode.sources`, `PINNED_IN` is `Chat.pinned_turns` with `Chat.excerpt_slug`, `RECALLS` is
  `TurnNode.recalls`, and `REFERENCES` is `TurnNode.attached_slugs`. The table marks `CITES`, `PINNED_IN` and
  `RECALLS` "Shipped" as edges; read them as shipped as fields.
- The graph's node kinds are `turn`, `tool_call`, `thought`, `claim`, `warrant` and `media`. `InferenceNode` and
  `CitedClaimNode` are both `claim` nodes, and a rebuttal is the `rebuts` field with a `REBUTS` edge; there is no
  separate rebuttal node.

