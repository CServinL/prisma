# Chat

- **Status:** implemented
- **Verified against code:** `main` at `d16891d`; read `agents/chat_agent.py`, `agents/session_orchestrator.py`,
  the tool definitions in `services/chat_tools.py`, `services/chat_prompts.py`, `services/chat_render.py`, the chat
  routes in `server/app.py`, and `ClaimNode` in `storage/models/vault_models.py`; checked against
  `tests/unit/agents/test_chat_agent.py`, `tests/unit/server/test_chat_route.py` and the chat service tests. The
  browser UI was read only for the points named in R22 and R23. The session graph is in
  [Chat session graph](chat-session-graph.md).

## Goal

Let the researcher talk to a language model that can look things up in their own vault, and make it clear, for each
statement in an answer, where it came from: a source in the vault, a synthesis of several, or the model's own
reasoning.

## Requirements

**A turn**

- **R1.** `POST /chat` with `{chat_slug, message, attachments?, attached_slugs?}` is 404 for an unknown chat. It
  runs the chat agent on the chat's history and the new message, appends the user turn and the assistant turn to the
  chat, records the agent's current model on the chat, and returns the reply, its tool calls, claims, recalls,
  thoughts and the reply rendered as HTML.
- **R2.** The chat's Excerpt note, when it has one and the note still exists, is given to the agent as context. A
  missing Excerpt note is logged and skipped.
- **R3.** An answer that could not be produced is still saved as the assistant turn, with an apologetic message:
  one when the model cannot be reached (naming the reason when known), one when the context is too large (R15), and
  one when four tool calls did not lead to an answer.

**Tools**

- **R4.** The model calls a tool by writing a marker line (`MARKER: argument`); this is pattern-based, not the
  backend's function calling. Only the first marker in a reply is acted on, and a turn allows at most four tool
  round trips.
- **R5.** The tools are `SEARCH_VAULT` (semantic search of the vault), `GRAPH_CONTEXT` (the knowledge graph around a
  question), `EXPAND_NODE`, `GOD_NODES`, `SURPRISING_CONNECTIONS` and `SUGGEST_QUESTIONS` (the graph's derived
  views), `READ_SOURCE` (a bounded read of one document), `RECALL` (this chat's own session graph, and a limited
  number of recent other chats), and `THINK` (a recorded thought that is not a tool call). `ZOTERO_SEARCH` is offered
  only when a Zotero library is configured.
- **R6.** A tool's text is returned to the model as a `Tool result:` message, `(no results found)` when empty, and
  the tool call and its result are stored on the turn. Content a tool returns from the vault, the graph or Zotero is
  wrapped as untrusted content before it reaches the model.
- **R7.** `SEARCH_VAULT`, `GRAPH_CONTEXT`, `EXPAND_NODE`, `GOD_NODES`, `SURPRISING_CONNECTIONS`,
  `SUGGEST_QUESTIONS`, `READ_SOURCE` and `ZOTERO_SEARCH` count as grounding tools; `RECALL` and `THINK` do not. A turn
  whose grounding tools were called and all came back empty is a turn with nothing to cite.

**Claims**

- **R8.** An assistant reply marks its claims with `[^N]` and ends with a `FOOTNOTES_JSON` line the model writes. The
  line is removed from the text. Each entry has a `relation` (`citation` for a verbatim quote, `paraphrase`,
  `attribution`, `relational` for a synthesis of two or more documents, or `ai-inference`), `sources`, and optionally
  `qualifier`, `warrant` and `rebuts`. An entry that does not validate is dropped; the others are kept. The claim's
  text is taken from the sentence before its marker.
- **R9.** A claim with a relation other than `ai-inference` is a cited claim and must have sources. An
  `ai-inference` is an inference claim, has no sources, and cannot carry a warrant's backing.
- **R10.** A claim that cites a slug that is not in the vault, or whose warrant backing names one, is dropped; so is
  a claim that rebuts a claim already dropped. A `rebuts` index that matches no claim, or only a duplicate index,
  drops that claim too.
- **R11.** When a turn had nothing to cite (R7) and the reply has text, its claims are replaced by one inference
  claim covering the reply, keeping at most one qualifier and a warrant without backing.
- **R12.** Each remaining cited claim with sources and text is checked by a second model call that answers whether
  the sources support the claim. The result is stored as `faithfulness_checked`: true, false, or null when the claim
  could not be checked (the call failed or no source text could be read). A claim with two or more sources becomes
  `relational` without the call; for one source the call also corrects the relation to `citation`, `paraphrase` or
  `attribution`.

**Context**

- **R13.** The history sent to the model is the most recent turns whose estimated size (four characters per token)
  fits the history budget, which defaults to half of the model's context window. Older turns stay in the chat and
  remain reachable through `RECALL`.
- **R14.** The system prompt is the fixed base prompt, the user's own prompt from
  `~/.config/prismarium/chat_user_prompt.md` when it has text, a tool section, a claim-marker section, a sentence
  naming the vault's main topics when the graph has at least five entities, and the Excerpt.
- **R15.** Before each model call in a turn, when the estimated size of everything to send exceeds the model's
  context window, the turn ends with a message saying the history and Excerpt do not fit, and the model is not
  called.
- **R16.** Pinning a turn (`POST /chats/{slug}/turns/{index}/pin`) records it and, in the background, rewrites the
  chat's Excerpt note from the pinned turns. The Excerpt is verbatim only when the model's context window is at least
  200,000 tokens and the pinned text is at most 15 % of it; otherwise it is a model-written summary using
  `~/.config/prismarium/excerpt_summary_prompt.md` or the built-in prompt. A bad index is 400.
- **R17.** `DELETE /chats/{slug}/messages/{index}` removes one turn; a bad index is 400.

**Models**

- **R18.** The model used is the one the server is configured with. `GET /models` lists the models the backend
  offers (Ollama's tag list, or the OpenAI-style model list for `llama_cpp`), and only the current model for other
  providers or when the backend does not answer.
- **R19.** `POST /chats/{slug}/turns/{index}/regenerate` answers again to the user turn before an assistant turn,
  optionally with another model for that turn only. The replaced answer is kept in the turn's `alternates`. It is
  400 for a bad index, for a turn that is not an assistant's, or for one with no user turn before it. The chat's own
  model is not changed.

**Rendering and storage**

- **R20.** A chat is stored as `vault/chats/<slug>.sess`, JSON governed by a schema version. Only the Excerpt is a
  Markdown note.
- **R21.** Every read of a chat returns each assistant message's content also as sanitized HTML (`rendered_html`),
  with each `[^N]` marker turned into a `<span class="footnote-marker" data-footnote-index="N">`.
- **R22.** The chat view shows a message as escaped text in which only the `[^N]` markers become clickable; it does
  not insert the model's text as HTML.
- **R23.** The Excerpt's summary, a note body the model wrote, is shown as sanitized HTML.

## Non-goals

Native function calling, streaming replies, sending images to the model (the transport is text-only), rendering SVG,
LaTeX or draw.io attachments as diagrams (they show as code), and a model choice stored per chat.

## Interfaces

- Routes: `POST /chat`, `POST /chats`, `GET /chats/{slug}`, `POST /chats/{slug}/turns/{index}/pin`,
  `POST /chats/{slug}/turns/{index}/regenerate`, `DELETE /chats/{slug}/messages/{index}`, `GET /models`,
  `GET` and `PUT /chat/user-prompt`, `POST /reload/chat`, and the attachment routes in
  [Zotero access, import and promotion](zotero-import.md).
- Configuration: `[chat]` (`provider`, `model`, `base_url`, `api_key_env`, `pool`, `context_window`) and the files
  named in R14 and R16.
- Concepts: [Chat](../concepts/chat.md), [Claim](../concepts/claim.md), [Citation](../concepts/citation.md).

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_chat_route_returns_claims_from_assistant_message`, `test_chat_route_claims_default_to_empty_list`, `test_chat_route_returns_recalls_from_assistant_message`, `test_chat_route_passes_chat_slug_to_respond`, `test_chat_route_passes_attachments_and_attached_slugs_to_user_turn`, `test_chat_route_404_when_chat_not_found` |
| R2 | **untested** |
| R3 | `test_respond_includes_blocked_reason_when_provided`, `test_respond_returns_overflow_message_without_calling_llm_when_assembly_exceeds_context_window`, `test_respond_preserves_thoughts_when_max_tool_iterations_exhausted` |
| R4 | `test_respond_calls_tool_then_returns_final_answer`; that only the first marker counts is **untested** |
| R5 | `test_system_prompt_tool_section_hides_zotero_search_by_default`, `_shows_zotero_search_when_available`, `test_respond_records_a_think_step_without_a_tool_calls_entry`, the `test_toolbox_*` tests in `test_chat_tools.py` |
| R6 | `test_respond_calls_tool_then_returns_final_answer`, `test_toolbox_search_vault_returns_wrapped_text_and_raw`, `test_toolbox_graph_context_returns_wrapped_text`, `test_recall_wraps_result_as_untrusted_content`, `test_toolbox_read_source_returns_wrapped_excerpt` |
| R7 | `test_turn_had_no_grounding_true_when_grounding_tool_returned_nothing`, `_false_when_no_grounding_tool_was_called`, `test_kg_graph_tools_are_grounding` |
| R8 | `test_extract_claims_parses_a_well_formed_report`, `_strips_the_line_even_when_list_is_empty`, `_returns_no_claims_for_empty_reply`, `_skips_only_the_malformed_entry`, `_populates_claim_text_from_preceding_sentence`, `_parses_a_qualifier`, `_parses_a_warrant` |
| R9 | `test_extract_claims_*` and the model validation tests in `test_vault_models_chat.py` |
| R10 | `test_respond_drops_claim_citing_an_unresolvable_slug`, `_drops_claim_with_an_unresolvable_warrant_backing_slug`, `_drops_a_claim_rebutting_another_dropped_for_bad_sources`, `test_extract_claims_drops_claim_whose_rebuts_index_has_no_match`, `_drops_a_claim_that_rebuts_an_already_dropped_claim`, `_drops_a_claim_rebutting_a_duplicate_index` |
| R11 | `test_respond_overrides_self_report_when_grounding_tool_returns_nothing`, `_no_grounding_override_drops_warrant_backing_when_collapsing_a_cited_claim`, `_does_not_override_when_grounding_tool_returns_content` |
| R12 | `test_respond_faithfulness_checked_true_when_verifier_says_yes`, `_false_when_verifier_says_no`, `_none_when_verifier_unreachable`, `test_respond_leaves_relation_unchanged_when_verifier_reply_has_no_relation_token`; the forced `relational` is **untested** |
| R13 | `test_respond_keeps_all_history_within_budget`, `test_respond_includes_prior_history_in_messages`, `test_max_history_tokens_explicit_value_is_not_overridden`; the default of half the window is **untested** |
| R14 | `test_chat_prompts.py`, `test_respond_sends_vault_overview_in_the_system_prompt_when_provided`, `test_respond_with_no_excerpt_notes_has_no_established_block` |
| R15 | `test_respond_returns_overflow_message_without_calling_llm_when_assembly_exceeds_context_window` |
| R16 | `test_excerpt_mode_always_compressed_on_a_small_context_window_regardless_of_size`, `test_excerpt_mode_verbatim_on_a_large_context_window_with_small_pinned_set`; the pin route and the summary prompt files are **untested** here |
| R17 | **untested** here |
| R18 | `test_list_models_returns_ollama_tags`, `_returns_llama_swap_openai_models`, `_degrades_to_current_only_when_ollama_unreachable`, `_degrades_to_current_only_when_llama_swap_unreachable` |
| R19 | **untested** |
| R20 | `test_chat_session_persistence.py`, `test_vault_chat.py` |
| R21 | `test_chat_route_returns_sanitized_html_with_footnote_marker_span`, `test_get_chat_route_populates_html_on_historical_assistant_messages`, `test_chat_render.py` |
| R22, R23 | **untested**: the UI has no tests |

## Known gaps

- Two tool descriptions disagree with what the tools do; see
  [suspected bugs](../suspected-bugs.md#two-chat-tool-descriptions-disagree-with-what-the-tools-do).
- The chat's model is set from the server's configuration on every turn; there is no per-chat setting.
- An answer that failed (R3) is stored in the chat like any other turn, and is sent back to the model as history on
  the next turn.
- The `anthropic` provider is accepted by the configuration and not implemented; see
  [suspected bugs](../suspected-bugs.md#chatprovider--anthropic-is-accepted-but-not-implemented).

## Related

[Chat session graph](chat-session-graph.md), [Claim](../concepts/claim.md), [Chat](../concepts/chat.md),
[ADR-014](../adr/ADR-014-chat-llm-backend-interface.md), [ADR-015](../adr/ADR-015-chat-excerpt-context-model.md),
[ADR-017](../adr/ADR-017-claim-attribution-and-footnote-model.md), [ADR-019](../adr/ADR-019-persisted-format-governance-and-migrations.md),
[ADR-020](../adr/ADR-020-apa-citation-formatting.md).
