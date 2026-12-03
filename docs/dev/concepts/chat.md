# Chat

## What it is

A **Chat** is a saved LLM session grounded in vault nodes. You bring Sources and Notes as
context; the model reasons over them, optionally pulling in more of the vault at answer time
via tool calls. The model's tools search your vault; the `zotero_search` tool also queries your Zotero
library through its Web API when Zotero is available, and nothing else is fetched from the internet at chat time.

Chats are saved as pure-JSON `.sess` files in `vault/chats/` (ADR-019) — one of two vault node
types that aren't `.md` (streams are YAML), since only the Excerpt (see below) is genuinely prose; everything else a
chat persists is structured, typed data. Pinned turns from a chat are distilled into a single
[Note](note.md) (the chat's **Excerpt**, see below) rather than promoted piecemeal.

How a chat behaves — tool use, claims, attachments, context management, the system prompt,
model selection, rendering and persistence — is specified in [Chat](../specs/chat.md).

## Fields

| Field | Type | Description |
|---|---|---|
| `slug` | str | URL-safe identifier |
| `title` | str | Display name |
| `messages` | list[`TurnNode`] | The main line of the [session graph](../specs/chat-session-graph.md) — full turn history, list order = `NEXT` |
| `context_slugs` | list[str] | Vault node slugs used as context for this session |
| `model` | str | The model this chat is *currently* configured to use — overwritten on every turn, not a historical record (see `TurnNode.model` below for that) |
| `pinned_turns` | list[int] | Indices into `messages` currently pinned into the Excerpt |
| `excerpt_slug` | str \| null | Slug of this chat's single Excerpt note, once one exists |
| `schema_version` | int | Version of the persisted format; an older file is migrated when it is loaded ([ADR-019](../adr/ADR-019-persisted-format-governance-and-migrations.md)) |
| `system_prompts` | list[str] | Deduplicated pool of every distinct system prompt used across the chat's turns; assistant turns point into it with `system_prompt_index` |
| `excerpt_regenerating` | bool | API-response-only — true while a background job regenerates the Excerpt after a pin or unpin; the UI keeps showing the previous Excerpt meanwhile |
| `excerpt_summary_html` | str \| null | Rendered HTML of the Summary part of the Excerpt note; null when there is no Excerpt or it has no Summary |
| `context_tokens_used` / `context_tokens_max` | int | API-response-only (never persisted) — how full the session's configured history budget is, see [Context management](../specs/chat.md#context-management) |

### TurnNode fields

The main-line node type of the [session graph](../specs/chat-session-graph.md) — everything else a turn
produces (tool calls, claims, past regeneration attempts, session-graph recalls) branches off it
rather than sharing its position in `messages`. See that page for the full node/edge taxonomy;
this table is just the fields directly on `TurnNode` itself.

| Field | Type | Description |
|---|---|---|
| `id` | str | Stable node id (uuid4) — how branches and `RecallRef`s address a specific turn regardless of its position in `messages` |
| `role` | `ChatRole` | `user` \| `assistant` |
| `content` | `RichContent` | `{format, value, rendered_html}` — the text layer (ADR-019's two-layer model). `format` supports `md`/`html`/`svg`/`latex`; only `md` is actually rendered today. `rendered_html` is API-response-only (sanitized HTML of `value`, computed fresh on every read, never persisted) — the UI deliberately does not use it for chat turns (see [Rendering](../specs/chat.md#rendering)), it exists for future format support and any other consumer |
| `timestamp` | datetime | |
| `tool_calls` | list[`ToolCallNode`] | Which tools (see [Tool use](../specs/chat.md#tool-use)) this turn invoked, with what args, and — unlike the pre-ADR-019 model — the persisted `result` too, so a later turn's `RECALL` can find it |
| `thoughts` | list[`ThinkingNode`] | Reasoning steps, populated by the `THINK:` marker tool when the active model's `has_native_reasoning` is `false`. `revises`/`branches_from` (referencing another thought's id) are still schema only — nothing generates those, see [Chat session graph](../specs/chat-session-graph.md#status) |
| `claims` | list[[Claim](claim.md)] (`CitedClaimNode` \| `InferenceNode`) | Per-claim attribution — what kind of sourcing backs each claim, and which document(s) |
| `model` | str \| null | The model that actually generated *this* message. `null` for user messages. Distinct from `Chat.model` (the chat's current setting): this is what generated this specific historical reply, so it stays correct even after the chat's active model changes |
| `alternates` | list[`TurnNode`] | Prior attempts at this same turn, preserved (not discarded) when regenerated via `POST /chats/{slug}/turns/{index}/regenerate` — each alternate keeps its own `model`, so different models' answers to the same prompt stay comparable |
| `recalls` | list[`RecallRef`] | Pointers to session-graph nodes this turn's `RECALL` calls pulled in beyond the default rolling history — a reference, never a duplicate of the recalled content, see [Chat session graph](../specs/chat-session-graph.md) |
| `media` | list[`MediaNode`] | v3 — media the *assistant* generated this turn (`PRODUCES` edge). Schema only, no generator exists for any kind yet — see [Chat session graph](../specs/chat-session-graph.md#media-nodes) |
| `attachments` | list[`MediaNode`] | v3 — media the *human* attached as input this turn (`ATTACHES` edge). See [Attachments](../specs/chat.md#attachments) |
| `system_prompt_index` | int \| null | Index into `Chat.system_prompts` of the system prompt this turn was generated with, so an unchanged prompt is stored once per chat and not once per turn |
| `system_prompt_text` | str \| null | Transient carrier for that prompt's text, set when a reply is generated and never persisted; the resolved answer lives in `system_prompt_index` |
| `attached_slugs` | list[str] | v3 — vault `Note`/`Source`/`Chat` slugs the human referenced as input this turn (conceptually `REFERENCES`, not a graph edge — see [Chat session graph](../specs/chat-session-graph.md#attachments-human-turn-input)) |

## Relations

- Uses [Source](source.md)s and [Note](note.md)s as context (via `context_slugs`), and can pull
  in more at answer time via `SEARCH_VAULT`/`GRAPH_CONTEXT`/`RECALL`.
- Its Excerpt is a [Note](note.md), linked via `excerpt_slug`.
- **Not** indexed as a [GraphNode](graph-node.md) — the knowledge-graph indexer only walks `.md`
  files, so a `.sess` chat is invisible to it by construction (deliberate, ADR-019: KG coverage
  of chat-derived content goes through the Excerpt `Note` only, which *is* `.md` and *is*
  indexed).
- Each assistant `TurnNode` carries [Claim](claim.md)s referencing the `Note`/`Source` slugs its
  claims are attributed to.
- `messages` is the main line (`NEXT`) of the [Chat session graph](../specs/chat-session-graph.md) — see
  that page for how tool calls, reasoning, claims, regeneration attempts, and recalls branch off
  each `TurnNode`.

## Relevant axioms

> Chats are grounded. A chat uses only vault nodes as context. See [Axiom 5](../ontology.md); the `zotero_search`
> tool also searches Zotero ([suspected bugs](../suspected-bugs.md)).
>
> Claims are footnoted — distinct from grounding, this is about whether each individual claim
> in the output is marked as sourced or as the model's own inference. See
> [Axiom 16](../ontology.md) and [Claim](claim.md).

## Not yet implemented

- **Media rendering** — `svg`/`latex`/`drawio` (both `media` and `attachments`) render as an
  unstyled code block; no diagram/formula rendering pipeline exists. No generator exists either
  (nothing turns a request into a `media` entry today).
- **Vision/multimodal input** — a `jpg` attachment is stored and displayable in the UI, but the
  model itself can't see it; `ChatLLM.complete()` has no multimodal path.
- **Sticky per-chat model override** — see [Model selection](../specs/chat.md#model-selection); today only a one-off
  regenerate override exists, not a way to change which model a chat defaults to going forward.
