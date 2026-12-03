"""Unit tests for the chat tool registry (pattern-based tool loop)."""
from unittest.mock import MagicMock

import pytest

from prismarium.services.chat_tools import (
    TOOL_CALL_RE, ChatToolbox, system_prompt_footnote_section, system_prompt_tool_section,
)
from prismarium.services.vault import VaultService
from prismarium.storage.models.kg_models import GraphQueryResult
from prismarium.storage.models.search_models import GraphSearchResult
from prismarium.storage.models.zotero_models import ZoteroCreator, ZoteroItem


def test_system_prompt_tool_section_includes_all_markers():
    text = system_prompt_tool_section()
    assert "SEARCH_VAULT:" in text
    assert "GRAPH_CONTEXT:" in text
    assert "RECALL:" in text


def test_system_prompt_tool_section_hides_think_by_default():
    assert "THINK:" not in system_prompt_tool_section()
    assert "THINK:" not in system_prompt_tool_section(has_native_reasoning=True)


def test_system_prompt_tool_section_shows_think_for_non_reasoning_models():
    text = system_prompt_tool_section(has_native_reasoning=False)
    assert "THINK:" in text
    # The other three tools stay present regardless -- THINK is additive.
    assert "SEARCH_VAULT:" in text
    assert "GRAPH_CONTEXT:" in text
    assert "RECALL:" in text


def test_system_prompt_tool_section_hides_zotero_search_by_default():
    assert "ZOTERO_SEARCH:" not in system_prompt_tool_section()
    assert "ZOTERO_SEARCH:" not in system_prompt_tool_section(zotero_available=False)


def test_system_prompt_tool_section_shows_zotero_search_when_available():
    text = system_prompt_tool_section(zotero_available=True)
    assert "ZOTERO_SEARCH:" in text
    # Additive, same as THINK -- the rest stay present regardless.
    assert "SEARCH_VAULT:" in text
    assert "GRAPH_CONTEXT:" in text
    assert "RECALL:" in text


def test_system_prompt_footnote_section_advertises_the_toulmin_keys():
    text = system_prompt_footnote_section()
    assert "qualifier" in text
    assert "certain" in text and "probable" in text and "possible" in text and "tentative" in text
    assert "warrant" in text and "backing" in text
    assert "rebuts" in text


def test_system_prompt_footnote_section_warrant_covers_ai_inference():
    # WarrantNode is schema-supported on InferenceNode too, but ai-inference
    # entries always have empty sources -- the description must not define
    # warrant purely in terms of "why sources support this claim," or the
    # model has no coherent instruction for the ai-inference case at all
    # (PR #105 Copilot review).
    text = system_prompt_footnote_section()
    warrant_section = text[text.index('"warrant"'):text.index('"rebuts"')]
    assert "ai-inference" in warrant_section


def test_system_prompt_footnote_section_states_the_backing_limit():
    # _RawWarrant.backing has a hard max_length (MAX_WARRANT_BACKING) --
    # exceeding it drops the entire otherwise-valid claim, so the model
    # needs to know the ceiling exists rather than discover it by having a
    # claim silently vanish (PR #105 Copilot review).
    from prismarium.services.chat_tools import MAX_WARRANT_BACKING
    text = system_prompt_footnote_section()
    warrant_section = text[text.index('"warrant"'):text.index('"rebuts"')]
    assert str(MAX_WARRANT_BACKING) in warrant_section


def test_give_up_instruction_routes_through_zotero_search_when_available():
    text = system_prompt_tool_section(zotero_available=True)
    assert (
        "call ZOTERO_SEARCH before giving up -- only once that also "
        "comes back empty or irrelevant should you say so plainly and "
        "stop there"
    ) in text


def test_give_up_instruction_skips_zotero_search_when_unavailable():
    text = system_prompt_tool_section(zotero_available=False)
    assert "ZOTERO_SEARCH before giving up" not in text
    assert "come back empty or irrelevant, say so plainly and stop there" in text


def test_tool_call_re_matches_think_line():
    text = "THINK: weighing whether the source actually supports this"
    matches = TOOL_CALL_RE.findall(text)
    assert matches == [("THINK", "weighing whether the source actually supports this")]


def test_tool_call_re_matches_search_vault_line():
    text = "some preamble\nSEARCH_VAULT: attention mechanisms\nmore text"
    matches = TOOL_CALL_RE.findall(text)
    assert matches == [("SEARCH_VAULT", "attention mechanisms")]


def test_tool_call_re_matches_graph_context_line():
    text = "GRAPH_CONTEXT: sparse autoencoders and interpretability"
    matches = TOOL_CALL_RE.findall(text)
    assert matches == [("GRAPH_CONTEXT", "sparse autoencoders and interpretability")]


def test_tool_call_re_matches_recall_line():
    text = "RECALL: that search result about Kùzu's embedded mode"
    matches = TOOL_CALL_RE.findall(text)
    assert matches == [("RECALL", "that search result about Kùzu's embedded mode")]


def test_tool_call_re_ignores_plain_prose():
    text = "LLM stands for Large Language Model."
    assert TOOL_CALL_RE.findall(text) == []


@pytest.fixture
def vault(tmp_path):
    v = VaultService(vault_root=tmp_path / "vault")
    v.ensure_dirs()
    return v


def test_toolbox_search_vault_returns_wrapped_text_and_raw(vault):
    note = vault.root / "notes" / "attention.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("Attention mechanisms let models weigh input tokens.", encoding="utf-8")

    chroma = MagicMock()
    chroma.embedding_model_mismatch = False
    chroma.query.return_value = [GraphSearchResult(source_file="notes/attention.md", score=0.9)]
    kg = MagicMock()

    toolbox = ChatToolbox(chroma, kg, vault)
    result = toolbox.call("SEARCH_VAULT", "attention")

    assert result.raw == [{"source_file": "notes/attention.md", "score": 0.9,
                            "text": "Attention mechanisms let models weigh input tokens."}]
    # Wrapped under the compound dir--name slug (ADR-017: what a footnote's
    # `sources` expects), not the bare stem or the raw path.
    assert 'path="notes--attention"' in result.text
    assert "Attention mechanisms" in result.text


def test_toolbox_search_vault_excerpt_is_bounded(vault):
    from prismarium.services.chat_tools import _EXCERPT_CHARS
    note = vault.root / "notes" / "big.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("x" * (_EXCERPT_CHARS * 4), encoding="utf-8")
    chroma = MagicMock()
    chroma.embedding_model_mismatch = False
    chroma.query.return_value = [GraphSearchResult(source_file="notes/big.md", score=0.5)]

    result = ChatToolbox(chroma, MagicMock(), vault).call("SEARCH_VAULT", "x")

    assert len(result.raw[0]["text"]) == _EXCERPT_CHARS


def test_toolbox_search_vault_skips_unreadable_files(vault):
    chroma = MagicMock()
    chroma.embedding_model_mismatch = False
    chroma.query.return_value = [GraphSearchResult(source_file="notes/missing.md", score=0.5)]
    kg = MagicMock()

    toolbox = ChatToolbox(chroma, kg, vault)
    result = toolbox.call("SEARCH_VAULT", "anything")

    assert result.text == ""
    assert result.raw[0]["text"] == ""


def test_toolbox_graph_context_returns_wrapped_text(vault):
    chroma = MagicMock()
    kg = MagicMock()
    kg.query.return_value = [GraphQueryResult(text="- notes/a.md (score=0.8)", sources=["a", "b"])]

    toolbox = ChatToolbox(chroma, kg, vault)
    result = toolbox.call("GRAPH_CONTEXT", "how do these relate")

    assert "notes/a.md" in result.text
    assert 'path="knowledge-graph"' in result.text
    # ADR-017: sources listed explicitly so the model has an unambiguous
    # list to copy into FOOTNOTES_JSON, not just slugs buried in prose.
    assert "Sources: a, b" in result.text
    assert result.raw == [{"text": "- notes/a.md (score=0.8)", "sources": ["a", "b"]}]


def test_toolbox_graph_context_omits_sources_header_when_none(vault):
    chroma = MagicMock()
    kg = MagicMock()
    kg.query.return_value = [GraphQueryResult(text="- notes/a.md (score=0.8)")]

    toolbox = ChatToolbox(chroma, kg, vault)
    result = toolbox.call("GRAPH_CONTEXT", "how do these relate")

    assert "Sources:" not in result.text


def test_toolbox_graph_context_empty_when_no_results(vault):
    chroma = MagicMock()
    kg = MagicMock()
    kg.query.return_value = []

    toolbox = ChatToolbox(chroma, kg, vault)
    result = toolbox.call("GRAPH_CONTEXT", "anything")

    assert result.text == ""
    assert result.raw == []


def test_toolbox_call_unknown_marker_raises(vault):
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)
    with pytest.raises(ValueError, match="unknown tool marker"):
        toolbox.call("NOT_A_TOOL", "query")


def test_toolbox_think_returns_ack_with_no_raw(vault):
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)
    result = toolbox.call("THINK", "checking whether the source actually supports this")
    assert result.text
    assert result.raw == []


# ── get_node_text() — ADR-017 faithfulness_checked's source-text resolver ────

def test_get_node_text_returns_note_body(vault):
    note = vault.create_note("Attention", body="Attention mechanisms let models weigh tokens.")
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)

    assert toolbox.get_node_text(note.slug) == "Attention mechanisms let models weigh tokens."


def test_get_node_text_joins_chat_messages(vault):
    from prismarium.schema_gov import RichContent
    from prismarium.storage.models.vault_models import ChatRole, TurnNode

    chat = vault.create_chat(title="Kùzu decision")
    vault.save_chat(chat.slug, [
        TurnNode(role=ChatRole.user, content=RichContent(value="Why Kùzu over Neo4j?")),
        TurnNode(role=ChatRole.assistant, content=RichContent(value="Kùzu is embedded, no JVM needed.")),
    ])
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)

    text = toolbox.get_node_text(chat.slug)

    assert "Why Kùzu over Neo4j?" in text
    assert "Kùzu is embedded, no JVM needed." in text


def test_get_node_text_returns_none_for_missing_slug(vault):
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)

    assert toolbox.get_node_text("does-not-exist") is None


def test_get_node_text_returns_none_for_empty_body(vault):
    note = vault.create_note("Empty", body="")
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)

    assert toolbox.get_node_text(note.slug) is None


# ── slug_resolves() — ADR-020 hard-validation of CitedClaimNode.sources ───────

def test_slug_resolves_true_for_a_real_note(vault):
    note = vault.create_note("Attention", body="text")
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)

    assert toolbox.slug_resolves(note.slug) is True


def test_slug_resolves_false_for_a_missing_slug(vault):
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)

    assert toolbox.slug_resolves("does-not-exist") is False


def test_slug_resolves_true_for_a_real_but_empty_note(vault):
    # Unlike get_node_text() (which treats an empty body as unresolved --
    # correct for "is there text to check faithfulness against"), a real
    # slug with an empty body is still a real slug -- correct for "does
    # this claim cite something that actually exists."
    note = vault.create_note("Empty", body="")
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)

    assert toolbox.slug_resolves(note.slug) is True


# ── RECALL (ADR-019, docs/dev/specs/chat-session-graph.md) ────────────────────

def _graph_with_two_turns(text_a: str, text_b: str):
    from pathlib import Path

    from prismarium.agents.session_orchestrator import SessionOrchestrator
    from prismarium.schema_gov import RichContent
    from prismarium.storage.models.vault_models import Chat, ChatRole, TurnNode

    chat = Chat(slug="s", title="S", path=Path("/tmp/s.sess"), messages=[
        TurnNode(role=ChatRole.user, content=RichContent(value=text_a)),
        TurnNode(role=ChatRole.assistant, content=RichContent(value=text_b)),
    ])
    graph = SessionOrchestrator(system_prompt="sys", max_history_tokens=16000).graph_for(chat.messages)
    return graph, chat


def test_recall_returns_placeholder_when_graph_is_none(vault):
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)

    result = toolbox.call("RECALL", "anything", session_graph=None, remaining_budget=4000)

    assert result.text == "(nothing to recall yet)"
    assert result.raw == []


def test_recall_returns_placeholder_when_graph_is_empty(vault):
    import networkx as nx

    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)

    result = toolbox.call("RECALL", "anything", session_graph=nx.MultiDiGraph(), remaining_budget=4000)

    assert result.text == "(nothing to recall yet)"


def test_recall_ranks_candidates_by_embedding_similarity(vault):
    graph, _ = _graph_with_two_turns("apple pie recipe", "banana bread recipe")
    chroma = MagicMock()
    # order: [query, candidate_a (apple), candidate_b (banana)] -- apple matches the query
    chroma.embed_texts.return_value = [[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]]
    toolbox = ChatToolbox(chroma, MagicMock(), vault)

    result = toolbox.call("RECALL", "apple recipe", session_graph=graph, remaining_budget=4000)

    assert result.text.index("apple pie recipe") < result.text.index("banana bread recipe")


def test_recall_calls_embed_with_interactive_priority_and_short_max_wait(vault):
    graph, _ = _graph_with_two_turns("a", "b")
    chroma = MagicMock()
    chroma.embed_texts.return_value = [[1.0], [1.0], [1.0]]
    toolbox = ChatToolbox(chroma, MagicMock(), vault)

    toolbox.call("RECALL", "q", session_graph=graph, remaining_budget=4000)

    _, kwargs = chroma.embed_texts.call_args
    assert kwargs["priority"] == "interactive"
    assert kwargs["max_wait"] == 0.5


def test_recall_degrades_to_recency_when_embedding_unavailable(vault):
    # embed_texts returning None covers both a denied lease and a failed
    # embed call -- RECALL must never wait or error, only degrade.
    graph, _ = _graph_with_two_turns("first turn", "second turn")
    chroma = MagicMock()
    chroma.embed_texts.return_value = None
    toolbox = ChatToolbox(chroma, MagicMock(), vault)

    result = toolbox.call("RECALL", "anything", session_graph=graph, remaining_budget=4000)

    # networkx preserves insertion order (chat.messages order) -- recency
    # fallback is newest-first.
    assert result.text.index("second turn") < result.text.index("first turn")


def test_recall_returns_nothing_found_when_nothing_fits_the_budget(vault):
    graph, _ = _graph_with_two_turns("x" * 4000, "y" * 4000)
    chroma = MagicMock()
    chroma.embed_texts.return_value = None
    toolbox = ChatToolbox(chroma, MagicMock(), vault)

    result = toolbox.call("RECALL", "anything", session_graph=graph, remaining_budget=100)

    assert result.text == "(nothing found)"
    assert result.raw == []


def test_recall_packs_greedily_skipping_candidates_that_dont_fit(vault):
    # Recency fallback ranks "y"*4000 (newest) first, but it doesn't fit --
    # packing should skip it and still include the older, smaller "short".
    graph, _ = _graph_with_two_turns("short", "y" * 4000)
    chroma = MagicMock()
    chroma.embed_texts.return_value = None
    toolbox = ChatToolbox(chroma, MagicMock(), vault)

    result = toolbox.call("RECALL", "anything", session_graph=graph, remaining_budget=10)

    assert "short" in result.text
    assert "y" * 4000 not in result.text


def test_recall_wraps_result_as_untrusted_content(vault):
    graph, _ = _graph_with_two_turns("a claim from earlier", "another turn")
    chroma = MagicMock()
    chroma.embed_texts.return_value = None
    toolbox = ChatToolbox(chroma, MagicMock(), vault)

    result = toolbox.call("RECALL", "anything", session_graph=graph, remaining_budget=4000)

    assert "<untrusted_source" in result.text
    assert result.raw[0]["kind"] == "turn"
    assert "node_id" in result.raw[0]


def test_recall_without_chat_slug_result_has_no_chat_slug(vault):
    # Same-chat-only behavior (no chat_slug passed) must still tag every
    # result chat_slug: None, not omit the key -- RecallRef requires it.
    graph, _ = _graph_with_two_turns("a", "b")
    chroma = MagicMock()
    chroma.embed_texts.return_value = None
    toolbox = ChatToolbox(chroma, MagicMock(), vault)

    result = toolbox.call("RECALL", "anything", session_graph=graph, remaining_budget=4000)

    assert all(item["chat_slug"] is None for item in result.raw)


# ── Cross-chat RECALL (raised 2026-08-05, docs/dev/specs/chat-session-graph.md#status) ─────

def _vault_chat_with_two_turns(vault: VaultService, title: str, text_a: str, text_b: str):
    from prismarium.schema_gov import RichContent
    from prismarium.storage.models.vault_models import ChatRole, TurnNode

    chat = vault.create_chat(title=title)
    vault.append_messages(chat.slug, [
        TurnNode(role=ChatRole.user, content=RichContent(value=text_a)),
        TurnNode(role=ChatRole.assistant, content=RichContent(value=text_b)),
    ])
    return vault.get_chat(chat.slug)


def test_recall_with_chat_slug_pulls_in_other_chats(vault):
    graph, current = _graph_with_two_turns("current chat turn one", "current chat turn two")
    _vault_chat_with_two_turns(vault, "Other chat", "other chat turn one", "other chat turn two")
    chroma = MagicMock()
    toolbox = ChatToolbox(chroma, MagicMock(), vault)

    # 5 texts go in: query + 2 current-chat candidates + 2 other-chat candidates.
    chroma.embed_texts.return_value = [[1.0]] * 5

    result = toolbox.call("RECALL", "anything", session_graph=graph, remaining_budget=4000, chat_slug=current.slug)

    slugs = {item["chat_slug"] for item in result.raw}
    assert None in slugs  # the current chat's own candidates
    assert any(s is not None for s in slugs)  # at least one cross-chat candidate got in
    assert "other chat turn one" in result.text


def test_recall_excludes_the_active_chat_from_its_own_cross_chat_search(vault):
    # The active chat is persisted for real (not just held in memory) so it's
    # discoverable via vault.list_chats() -- the exclusion filter has to
    # actually find and skip it, this isn't just "nothing else exists yet."
    current = _vault_chat_with_two_turns(vault, "Current chat", "only turn a", "only turn b")
    from prismarium.agents.session_orchestrator import SessionOrchestrator
    graph = SessionOrchestrator(system_prompt="sys", max_history_tokens=16000).graph_for(current.messages)
    chroma = MagicMock()
    chroma.embed_texts.return_value = [[1.0]] * 3  # query + the 2 in-chat candidates only
    toolbox = ChatToolbox(chroma, MagicMock(), vault)

    result = toolbox.call("RECALL", "anything", session_graph=graph, remaining_budget=4000, chat_slug=current.slug)

    # If exclusion failed, the active chat would also surface via the
    # cross-chat path, tagged with its own slug instead of None -- and its
    # 2 turns would appear twice (once None, once self-tagged).
    assert all(item["chat_slug"] != current.slug for item in result.raw)
    node_ids = [item["node_id"] for item in result.raw]
    assert len(node_ids) == len(set(node_ids))


def test_recall_caps_number_of_other_chats_searched(vault):
    from prismarium.services.chat_tools import _RECALL_CROSS_CHAT_LIMIT

    graph, current = _graph_with_two_turns("current a", "current b")
    for i in range(_RECALL_CROSS_CHAT_LIMIT + 3):
        _vault_chat_with_two_turns(vault, f"Other {i}", f"other {i} turn a", f"other {i} turn b")
    chroma = MagicMock()
    toolbox = ChatToolbox(chroma, MagicMock(), vault)

    def _fake_embed(texts, **kwargs):
        return [[1.0]] * len(texts)
    chroma.embed_texts.side_effect = _fake_embed

    toolbox.call("RECALL", "anything", session_graph=graph, remaining_budget=100_000, chat_slug=current.slug)

    texts_embedded = chroma.embed_texts.call_args[0][0]
    # query (1) + current chat's own 2 nodes + at most _RECALL_CROSS_CHAT_LIMIT other chats' 2 nodes each
    assert len(texts_embedded) <= 1 + 2 + _RECALL_CROSS_CHAT_LIMIT * 2


def test_recall_applies_cross_chat_discount(vault):
    graph, current = _graph_with_two_turns("current relevant", "current irrelevant")
    _vault_chat_with_two_turns(vault, "Other chat", "other more relevant", "other irrelevant")
    chroma = MagicMock()
    # Order: [query, current_relevant, current_irrelevant, other_more_relevant, other_irrelevant]
    # current_relevant: raw cosine 0.6. other_more_relevant: raw cosine 0.8,
    # but *0.7 discount -> 0.56 < 0.6 -- the in-chat candidate must still win.
    chroma.embed_texts.return_value = [
        [1.0, 0.0], [0.6, 0.8], [0.0, 1.0], [0.8, 0.6], [0.0, 1.0],
    ]
    toolbox = ChatToolbox(chroma, MagicMock(), vault)

    result = toolbox.call("RECALL", "anything", session_graph=graph, remaining_budget=4000, chat_slug=current.slug)

    assert result.text.index("current relevant") < result.text.index("other more relevant")


def test_recall_degrade_path_drops_cross_chat_candidates(vault):
    graph, current = _graph_with_two_turns("current a", "current b")
    _vault_chat_with_two_turns(vault, "Other chat", "other a", "other b")
    chroma = MagicMock()
    chroma.embed_texts.return_value = None  # lease denied / embed failed
    toolbox = ChatToolbox(chroma, MagicMock(), vault)

    result = toolbox.call("RECALL", "anything", session_graph=graph, remaining_budget=4000, chat_slug=current.slug)

    assert "other a" not in result.text
    assert "other b" not in result.text
    assert all(item["chat_slug"] is None for item in result.raw)


def test_call_unknown_marker_raises():
    toolbox = ChatToolbox(MagicMock(), MagicMock(), MagicMock())
    with pytest.raises(ValueError):
        toolbox.call("NOT_A_TOOL", "x")


# ── EXPAND_NODE / GOD_NODES / READ_SOURCE (Phase A) ──────────────────────────
# Three-layer coverage per tool: system-prompt visibility, TOOL_CALL_RE match,
# ChatToolbox.call() behaviour.

from prismarium.storage.models.kg_models import ExpandNodeResponse, TopEntity  # noqa: E402
from prismarium.storage.models.kg_models import EdgeInfo, EntityInfo  # noqa: E402
from prismarium.storage.models.kg_models import SurprisingConnection  # noqa: E402
from prismarium.storage.models.kg_models import SuggestedQuestion  # noqa: E402


@pytest.mark.parametrize("marker", [
    "EXPAND_NODE:", "GOD_NODES:", "SURPRISING_CONNECTIONS:", "READ_SOURCE:", "SUGGEST_QUESTIONS:",
])
def test_new_tools_advertised_in_system_prompt(marker):
    assert marker in system_prompt_tool_section()


@pytest.mark.parametrize("marker,query", [
    ("EXPAND_NODE", "bricken2023_sparse_autoencoders"),
    ("GOD_NODES", "-"),
    ("SURPRISING_CONNECTIONS", "-"),
    ("READ_SOURCE", "attention-is-all-you-need"),
    ("SUGGEST_QUESTIONS", "-"),
])
def test_tool_call_re_matches_new_markers(marker, query):
    assert TOOL_CALL_RE.findall(f"{marker}: {query}") == [(marker, query)]


def test_toolbox_expand_node_lists_neighbours_with_a_sources_header(vault):
    kg = MagicMock()
    kg.expand_node.return_value = ExpandNodeResponse(
        entities=[
            # neighbour entity source_file is last-writer -- must NOT be cited
            EntityInfo(id="n1", label="Neighbour One", source_file="wrong/lastwriter.md"),
            EntityInfo(id="n2", label="Neighbour Two", source_file="wrong/lastwriter.md"),
        ],
        edges=[
            EdgeInfo(source="center", relation="cites", target="n1", source_file="sources/a.md"),
            EdgeInfo(source="n2", relation="extends", target="center", source_file="notes/b.md"),
        ],
    )
    toolbox = ChatToolbox(MagicMock(), kg, vault)

    result = toolbox.call("EXPAND_NODE", "center")

    kg.expand_node.assert_called_once_with("center")
    assert "center --[cites]--> Neighbour One (n1)" in result.text
    assert "Neighbour Two (n2) --[extends]--> center" in result.text
    assert "Sources: sources--a, notes--b" in result.text
    assert "lastwriter" not in result.text
    assert 'path="knowledge-graph"' in result.text
    assert result.raw[0]["entities"][0]["id"] == "n1"


def test_toolbox_expand_node_empty_when_no_neighbours(vault):
    kg = MagicMock()
    kg.expand_node.return_value = ExpandNodeResponse(entities=[], edges=[])
    toolbox = ChatToolbox(MagicMock(), kg, vault)

    result = toolbox.call("EXPAND_NODE", "lonely")

    assert result.text == ""
    assert result.raw == []


def test_toolbox_expand_node_empty_text_when_no_neighbour_has_a_source(vault):
    # No resolvable source slug -> nothing citable -> empty text (ungrounded).
    kg = MagicMock()
    kg.expand_node.return_value = ExpandNodeResponse(
        entities=[EntityInfo(id="n1", label="Neighbour One")],
        edges=[EdgeInfo(source="center", relation="cites", target="n1")],
    )
    toolbox = ChatToolbox(MagicMock(), kg, vault)

    result = toolbox.call("EXPAND_NODE", "center")

    assert result.text == ""
    assert result.raw and result.raw[0]["entities"][0]["id"] == "n1"


def test_toolbox_expand_node_omits_edges_without_their_own_provenance(vault):
    # A rendered edge with no source_file, shown under another edge's
    # `Sources:` header, would let the model misattribute it.
    kg = MagicMock()
    kg.expand_node.return_value = ExpandNodeResponse(
        entities=[EntityInfo(id="n1", label="Cited N"), EntityInfo(id="n2", label="Uncited N")],
        edges=[
            EdgeInfo(source="center", relation="cites", target="n1", source_file="sources/a.md"),
            EdgeInfo(source="center", relation="mentions", target="n2"),  # no source_file
        ],
    )
    result = ChatToolbox(MagicMock(), kg, vault).call("EXPAND_NODE", "center")

    assert "Cited N (n1)" in result.text
    assert "Uncited N" not in result.text
    assert "mentions" not in result.text
    assert "Sources: sources--a" in result.text


def test_toolbox_god_nodes_lists_hubs_with_sources_header(vault):
    # Same filename in two directories -- the compound slug keeps them
    # distinct where a bare stem would collapse both to "paper".
    kg = MagicMock()
    kg.god_nodes.return_value = [
        TopEntity(id="h1", label="Hub One", degree=7,
                  sample_relations=["cites", "builds_on"],
                  source_files=["sources/paper.md", "notes/paper.md"]),
        TopEntity(id="h2", label="Hub Two", degree=3, source_files=["notes/paper.md"]),
    ]
    toolbox = ChatToolbox(MagicMock(), kg, vault)

    result = toolbox.call("GOD_NODES", "-")

    assert "Hub One (7 connections) — e.g. cites, builds_on" in result.text
    assert "Sources: sources--paper, notes--paper" in result.text
    assert len(result.raw) == 2


def test_toolbox_god_nodes_empty_graph(vault):
    kg = MagicMock()
    kg.god_nodes.return_value = []
    toolbox = ChatToolbox(MagicMock(), kg, vault)

    result = toolbox.call("GOD_NODES", "-")

    assert result.text == ""


def test_toolbox_god_nodes_empty_text_when_no_hub_has_a_source(vault):
    kg = MagicMock()
    kg.god_nodes.return_value = [TopEntity(id="h1", label="Hub One", degree=7)]
    toolbox = ChatToolbox(MagicMock(), kg, vault)

    result = toolbox.call("GOD_NODES", "-")

    assert result.text == ""
    assert len(result.raw) == 1


def test_toolbox_god_nodes_omits_hubs_without_provenance(vault):
    kg = MagicMock()
    kg.god_nodes.return_value = [
        TopEntity(id="h1", label="Cited Hub", degree=9, source_files=["sources/a.md"]),
        TopEntity(id="h2", label="Uncited Hub", degree=4, source_files=[]),
    ]
    result = ChatToolbox(MagicMock(), kg, vault).call("GOD_NODES", "-")

    assert "Cited Hub" in result.text
    assert "Uncited Hub" not in result.text


def test_toolbox_surprising_connections_lists_links_with_a_sources_header(vault):
    kg = MagicMock()
    kg.surprising_connections.return_value = [
        SurprisingConnection(entity_a="a", entity_b="c", bridge="b",
                              relation_a="cites", relation_b="extends", score=0.8,
                              source_file_a="sources/x.md", source_file_b="notes/y.md"),
    ]
    toolbox = ChatToolbox(MagicMock(), kg, vault)

    result = toolbox.call("SURPRISING_CONNECTIONS", "-")

    kg.surprising_connections.assert_called_once_with(limit=15)
    assert "a --[cites]-- b --[extends]-- c" in result.text
    assert "Sources: sources--x, notes--y" in result.text
    assert 'path="knowledge-graph"' in result.text
    assert len(result.raw) == 1


def test_toolbox_surprising_connections_empty_text_when_endpoints_have_no_source(vault):
    kg = MagicMock()
    kg.surprising_connections.return_value = [
        SurprisingConnection(entity_a="a", entity_b="c", bridge="b",
                              relation_a="cites", relation_b="extends", score=0.8),
    ]
    toolbox = ChatToolbox(MagicMock(), kg, vault)

    result = toolbox.call("SURPRISING_CONNECTIONS", "-")

    assert result.text == ""
    assert len(result.raw) == 1


def test_toolbox_surprising_connections_omits_links_missing_an_endpoint_source(vault):
    kg = MagicMock()
    kg.surprising_connections.return_value = [
        SurprisingConnection(entity_a="a", entity_b="c", bridge="Bridge",
                              relation_a="cites", relation_b="extends", score=0.9,
                              source_file_a="sources/x.md", source_file_b="notes/y.md"),
        SurprisingConnection(entity_a="p", entity_b="q", bridge="Half",
                              relation_a="cites", relation_b="extends", score=0.8,
                              source_file_a="sources/x.md", source_file_b=None),
    ]
    result = ChatToolbox(MagicMock(), kg, vault).call("SURPRISING_CONNECTIONS", "-")

    assert "Bridge" in result.text
    assert "Half" not in result.text


def test_toolbox_surprising_connections_empty(vault):
    kg = MagicMock()
    kg.surprising_connections.return_value = []
    toolbox = ChatToolbox(MagicMock(), kg, vault)

    result = toolbox.call("SURPRISING_CONNECTIONS", "-")

    assert result.text == ""
    assert result.raw == []


def test_toolbox_suggest_questions_lists_questions_with_a_sources_header(vault):
    kg = MagicMock()
    kg.suggest_questions.return_value = [
        SuggestedQuestion(question="What connects 'A' and 'B'?", grounding_source_file="notes/paper.md"),
    ]
    toolbox = ChatToolbox(MagicMock(), kg, vault)

    result = toolbox.call("SUGGEST_QUESTIONS", "-")

    assert "- What connects 'A' and 'B'?" in result.text
    assert "Sources: notes--paper" in result.text


def test_toolbox_suggest_questions_empty_graph(vault):
    kg = MagicMock()
    kg.suggest_questions.return_value = []
    toolbox = ChatToolbox(MagicMock(), kg, vault)

    result = toolbox.call("SUGGEST_QUESTIONS", "-")

    assert result.text == ""
    assert result.raw == []


def test_toolbox_read_source_returns_wrapped_excerpt(vault):
    note = vault.root / "notes" / "big-paper.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("---\ntype: note\n---\nThe transformer uses self-attention.", encoding="utf-8")
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)

    result = toolbox.call("READ_SOURCE", "big-paper")

    assert 'path="big-paper"' in result.text
    assert "self-attention" in result.text
    assert result.raw[0]["mode"] == "summary"


def test_toolbox_read_source_missing_slug(vault):
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)

    result = toolbox.call("READ_SOURCE", "does-not-exist")

    assert result.text == ""
    assert result.raw == []


def test_toolbox_read_source_rejects_path_traversal_slug(vault, tmp_path):
    outside = vault.root.parent / "secret.md"
    outside.write_text("---\ntype: note\n---\nleaked", encoding="utf-8")
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)

    result = toolbox.call("READ_SOURCE", "..--secret")

    assert result.text == ""


# ── zotero_search (reaches Zotero bookmarks the vault's import boundary
# would otherwise hide from SEARCH_VAULT entirely) ───────────────────────

def _item(key: str, title: str, abstract: str | None, year: str | None = "2024") -> ZoteroItem:
    return ZoteroItem(
        key=key, item_type="journalArticle", title=title, abstract_note=abstract, date=year,
        creators=[ZoteroCreator(creator_type="author", first_name="Ada", last_name="Lovelace")],
    )


def test_zotero_available_false_when_no_client_configured(vault):
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)
    assert toolbox.zotero_available is False


def test_zotero_available_true_when_client_given(vault):
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault, zotero=MagicMock())
    assert toolbox.zotero_available is True


def test_zotero_search_returns_placeholder_when_not_configured(vault):
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)
    result = toolbox.call("ZOTERO_SEARCH", "quantization")
    assert result.raw == []
    assert "not configured" in result.text


def test_zotero_search_wraps_each_item_under_its_zotero_key(vault):
    zotero = MagicMock()
    zotero.search_items.return_value = [_item("ABC123", "1-bit quantization", "Extreme quantization reduces memory.")]
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault, zotero=zotero)

    result = toolbox.call("ZOTERO_SEARCH", "quantization")

    assert 'path="zotero:ABC123"' in result.text
    assert "Extreme quantization reduces memory." in result.text
    assert result.raw == [{"key": "ABC123", "title": "1-bit quantization", "year": 2024}]


def test_zotero_search_skips_items_with_no_abstract(vault):
    zotero = MagicMock()
    zotero.search_items.return_value = [_item("NOABS", "No abstract here", None)]
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault, zotero=zotero)

    result = toolbox.call("ZOTERO_SEARCH", "anything")

    assert result.text == ""
    assert result.raw == []


def test_zotero_search_degrades_on_api_error(vault):
    zotero = MagicMock()
    zotero.search_items.side_effect = RuntimeError("Zotero API down")
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault, zotero=zotero)

    result = toolbox.call("ZOTERO_SEARCH", "anything")

    assert result.raw == []
    assert "failed" in result.text


def test_get_node_text_resolves_a_zotero_item(vault):
    zotero = MagicMock()
    zotero.get_item.return_value = _item("ABC123", "Title", "The abstract text.")
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault, zotero=zotero)

    assert toolbox.get_node_text("zotero:ABC123") == "The abstract text."
    zotero.get_item.assert_called_once_with("ABC123")


def test_get_node_text_returns_none_for_zotero_when_not_configured(vault):
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)
    assert toolbox.get_node_text("zotero:ABC123") is None


def test_get_node_text_returns_none_for_unknown_zotero_key(vault):
    zotero = MagicMock()
    zotero.get_item.return_value = None
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault, zotero=zotero)

    assert toolbox.get_node_text("zotero:MISSING") is None


def test_slug_resolves_true_for_a_real_zotero_item(vault):
    zotero = MagicMock()
    zotero.get_item.return_value = _item("ABC123", "Title", "abstract")
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault, zotero=zotero)

    assert toolbox.slug_resolves("zotero:ABC123") is True


def test_slug_resolves_false_for_a_missing_zotero_item(vault):
    zotero = MagicMock()
    zotero.get_item.return_value = None
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault, zotero=zotero)

    assert toolbox.slug_resolves("zotero:MISSING") is False


def test_slug_resolves_false_for_zotero_prefix_when_not_configured(vault):
    toolbox = ChatToolbox(MagicMock(), MagicMock(), vault)
    assert toolbox.slug_resolves("zotero:ABC123") is False
