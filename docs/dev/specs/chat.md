# Chat

- **Status:** implemented, with the exceptions listed under each section
- **Verified against code:** not verified. These sections moved here from `concepts/chat.md`
  unchanged and have not yet been checked against the code; check the code before relying on a
  detail.

What a chat is, and its fields, are in the [Chat concept](../concepts/chat.md); the structure of a
chat's own graph is in [Chat session graph](chat-session-graph.md).

## Tool use

The assistant can call tools mid-turn by writing a recognized marker line (pattern-based, not
native function-calling — see [ADR-014](../adr/ADR-014-chat-llm-backend-interface.md)'s
appendix for why):

- **`SEARCH_VAULT`** — semantic search over the vault's ChromaDB embedding index. The default
  first step for almost any question about your notes/papers.
- **`GRAPH_CONTEXT`** — traverses the Knowledge Graph (entities and relationships extracted
  across the whole vault) to answer questions about how things connect, or when a vault search
  alone would likely come back scattered/incomplete.
- **`RECALL`** — searches this chat's own [session graph](../specs/chat-session-graph.md), including
  turns the rolling history window has already dropped. Not a vault search — this is the
  session's own memory, not the vault's.

Tool results are wrapped as untrusted content before entering the model's context (same
mechanism ingested documents use, see `prismarium/services/injection_defense.py`) and shown in the
UI as a `used <tool>: <query>` line above the reply.

## Claims

Every substantive claim in an assistant reply is marked with where it came from — this is
Axiom 16 (see [Claim](../concepts/claim.md), [ADR-017](../adr/ADR-017-claim-attribution-and-footnote-model.md),
[ADR-019](../adr/ADR-019-persisted-format-governance-and-migrations.md)):

- `CitedClaimNode`, `relation == citation` / `attribution` — traces to exactly one vault document
  (verbatim vs. paraphrased).
- `CitedClaimNode`, `relation == relational` — synthesizes across two or more documents (what a
  `GRAPH_CONTEXT` result usually produces).
- `InferenceNode` — the model's own reasoning, no vault source, structurally distinct from
  `CitedClaimNode` rather than a same-shape variant of it (see [Claim](../concepts/claim.md#build-status)).

Every `CitedClaimNode` can also carry `faithfulness_checked` (`true` / `false` / `null` for "not
checked") — an automatic LLM-judge call, run on every turn for every sourced claim, that checks
whether it actually represents what the cited source says. `null` means nothing disqualified the
check outright (e.g. an unresolvable source slug or a failed judge call), not that the check
passed.

In the UI, the inline `[^N]` marker is clickable (jumps to its claim's list entry) and colored by
relation/kind; the claim list at the bottom shows the relation/kind badge, the faithfulness badge
(when checked, `CitedClaimNode` only), a clickable link to each cited source, and — below that,
ADR-020 — the source's formatted APA citation, fetched on demand via `GET /notes/apa?slugs=...`
(`services/citation_format.py`'s `format_apa()`, resolved fresh on every request, not cached) and
cached client-side per slug so re-rendering the same chat doesn't re-fetch.

Since v3, a claim can also carry a Toulmin `qualifier`/`warrant`/`rebuts`, self-reported in the
same `FOOTNOTES_JSON` block and validated the same way as `relation`/`sources`. See
[Claim](../concepts/claim.md) and
[Chat session graph](../specs/chat-session-graph.md#argumentation-structure-toulmin).

## Attachments

Since v3, a human turn can bring in more than plain text: an image or PDF (uploaded), an inline
SVG/LaTeX/draw.io snippet (pasted), or a reference to an existing vault node (`attached_slugs`) —
via the compose box's attachment toolbar. Two distinct paths, not one:

- **Ephemeral (default)** — `POST /chats/{slug}/attachments/upload` (jpg/pdf) or a client-built
  inline snippet lands in that turn's own `attachments`, scoped to this chat's session graph only
  (memory tier L1 when sent, L2 once the turn rolls off the active history window — see
  [Chat session graph](../specs/chat-session-graph.md#memory-tiers-l1--l2--l3)). Never indexed, never
  searchable outside this one chat.
- **Promoted (deliberate)** — `POST /chats/{slug}/attachments/promote` turns any attachment (or a
  freshly-uploaded one) into a real vault [Note](../concepts/note.md) with a companion file, referenced from
  then on via `attached_slugs` instead — indexed, searchable, outlives this chat entirely (memory
  tier L3). A promoted `.pdf` gets real extracted body text (`docu_craft`'s PDF→MD conversion,
  the same conversion `POST /zotero/import` uses, generalized in v3 to not require Zotero), not
  just an empty body.

Honesty about what's not built yet: `svg`/`latex`/`drawio` attachments render as an unstyled code
block, not as an actual diagram/formula — no rendering pipeline exists for any of the three. A
`jpg` attachment can't actually be *seen* by the model at all — `ChatLLM.complete()` is text-only,
no multimodal/vision path exists in the transport layer. See
[Chat session graph](../specs/chat-session-graph.md#attachments-human-turn-input) for the full mechanics.

## Context management

Two independent budgets apply to what the model actually sees on a given turn:

- **Session history budget** (`ChatAgent.max_history_tokens`, shown as the UI's context label,
  e.g. `1.2k / 16k`) — a soft cap on how much *raw prior history* gets included; older turns
  roll off first. This is deliberately not the same number as the backend's real context
  window (see [ADR-015](../adr/ADR-015-chat-excerpt-context-model.md)'s "Resolved"
  section) — it answers "how full is this session's configured budget," not "how much of the
  model's total window is in use."
- **Excerpt** — pinned turns (`pinned_turns`) are distilled into a single durable note
  (`excerpt_slug`), always included in full regardless of the rolling history budget above.
  Compressed (LLM-summarized) or verbatim depending on the backend's real context window
  (ADR-015's mode switch) — today's local models stay compressed.

Because the Excerpt is never subject to the rolling trim, a chat with enough pinned turns (or
simply enough raw history + tool-result traffic) can still exceed the backend's *actual*
context window even while the session budget label looks fine. When that would happen, the
chat fails fast with an explicit message instead of a confusing generic "couldn't reach the
model" error:

> This chat's history and Excerpt exceed `<model>`'s context window (~N tokens estimated vs.
> an M-token limit) — I can't continue. Remove some pinned turns to free up context from
> Excerpt buildup, or switch this chat to a model with a bigger context window.

This check runs before every completion call in a turn (not just the first), so a tool result
that pushes an otherwise-fitting turn over the edge is caught too.

## System prompt

Chat's system prompt is two layers (`chat_prompts.py`), kept deliberately separate so a user
customization can never shadow a future improvement to the base prompt:

- `CHAT_SYSTEM_PROMPT` — fixed in code, not persisted to disk, always reflects the current
  release. The old design wrote this to `~/.config/prismarium/chat_system_prompt.md` the first
  time it materialized and read only that file forever after; a deployment that had already
  materialized the file before some later prompt improvement would never see it, silently.
- The user prompt — `~/.config/prismarium/chat_user_prompt.md`, blank by default, editable from
  the Settings page's "Chat instructions" panel (`GET`/`PUT /chat/user-prompt`). A place for
  standing preferences ("keep answers under 200 words"), not one-off requests, which belong in
  the chat itself. Layered on top of `CHAT_SYSTEM_PROMPT` by `build_system_prompt()`.

The tool-calling and claim-marker instructions are separate, always-appended sections
generated from code (not part of either prompt layer), since they're tied to the exact marker
syntax the parser expects.

## Model selection

`Chat.model` is the chat's *currently configured* model — but it's not sticky in the way that
phrase implies: every turn's `POST /chat` call overwrites it with whatever the server's single
globally-configured `ChatAgent` is currently running (`_vault.append_messages(..., model=
_chat_agent.model)`). There's no per-chat default-model override today; changing which model a
chat *keeps* using means changing the server-side config, not a per-chat UI setting.

What does exist, since v3: `GET /models` lists what's actually available (Ollama's `/api/tags`
for `ollama`/`llama_cpp`, degrading to just the current model for other providers or if discovery
fails) — populating a per-turn model picker next to **Regenerate**. Picking a model there is a
genuine one-off override (`RegenerateTurnRequest.model` → `_build_chat_agent_for_model()`,
predates v3 — only the discovery UI was missing), preserved as that turn's `alternates` entry, and
never touches `Chat.model` itself (see `regenerate_turn`'s own docstring: "a real model switch is
a separate, deliberate action").

## Rendering

Model-generated text is treated as untrusted (same posture as tool results, see
`prismarium/services/injection_defense.py`) — the UI deliberately renders a turn's `content.value`
as escaped plain text with just its `[^N]` claim markers turned into clickable elements
(`renderContentSegments()` in `+page.svelte`), never `{@html}`. `content.rendered_html` (sanitized
markdown → HTML, via `services/chat_render.py` + the `nh3`-based sanitizer in
`services/renderer.py`) is still computed and returned by the API on every read, for future
format support and any other consumer — it's just not what the chat UI displays today. This is a
deliberate, final choice, not a stopgap waiting to be wired up.

## Persistence

A `Chat` is stored as pure JSON at `vault/chats/<slug>.sess` (ADR-019) — every field on this
page's tables above, `schema_version`-governed (`schema_gov.VersionedModel`). Not markdown, not
frontmatter, no embedded-comment convention: only the Excerpt (below) is genuinely prose, so only
the Excerpt stays a `.md` file. `VaultService`'s chat methods (`get_chat`/`create_chat`/
`save_chat`/`append_messages`/`set_pinned_turns`/`save_excerpt`) all read/write this JSON
directly. A legacy `.md`-with-`<!-- prismarium:meta {...} -->`-comment reader survives, read-only, in
`vault.py`, solely so `prismarium migrate-chats-to-sess` can convert chats saved before this cutover.
