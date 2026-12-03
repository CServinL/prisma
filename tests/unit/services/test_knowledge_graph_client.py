"""Unit tests for KnowledgeGraphClient — the thin HTTP client app.py uses to
reach the kg worker process (see prismarium.server.kg_app)."""
from unittest.mock import MagicMock, patch

import requests

from prismarium.services.knowledge_graph_client import KnowledgeGraphClient
from prismarium.storage.models.search_models import GraphSearchResult


def _mock_response(data):
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.json.return_value = data
    return resp


def _kg_status_payload(**overrides):
    payload = {
        "state": "idle", "last_indexed": None, "last_error": None, "current_activity": None,
        "sync_total": 0, "sync_done": 0, "current_file": None,
        "current_file_chunks_done": 0, "current_file_chunks_total": 0,
        "chunk_avg_duration_ms": None, "chunk_duration_samples": 0,
        "chunk_avg_retries": None, "chunk_avg_size_tokens": None,
        "dropped_chunks_total": 0, "dropped_chunks_recent": [],
    }
    payload.update(overrides)
    return payload


def test_status_returns_json_on_success():
    client = KnowledgeGraphClient()
    payload = _kg_status_payload(state="idle", last_indexed="x", last_error=None)
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response(payload)):
        status = client.status()
    assert status.state == "idle"
    assert status.last_indexed == "x"
    assert status.last_error is None


def test_status_fails_open_when_kg_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        status = client.status()
    assert status.state == "stale"
    assert status.last_error is not None


def test_mark_stale_posts_to_kg():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post") as mock_post:
        client.mark_stale()
    assert mock_post.call_args[0][0].endswith("/mark_stale")
    assert mock_post.call_args.kwargs["params"] is None


def test_mark_stale_forwards_path_to_kg():
    # The kg process runs in its own worker (see this module's docstring),
    # so KnowledgeGraphService.mark_stale()'s path-relevance check (added
    # alongside prismarium#42) needs the path to actually cross the HTTP
    # boundary, not just be accepted client-side and dropped.
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post") as mock_post:
        client.mark_stale("streams/my-topic.yaml")
    assert mock_post.call_args.kwargs["params"] == {"path": "streams/my-topic.yaml"}


def test_mark_stale_does_not_raise_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post", side_effect=requests.ConnectionError("down")):
        client.mark_stale()  # must not raise


def test_search_returns_empty_list_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        assert client.search("q") == []


def test_search_passes_params_and_returns_results():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response([{"source_file": "a.md", "score": 2.0}])) as mock_get:
        result = client.search("neural networks", top_k=5)
    assert [r.model_dump() for r in result] == [{"source_file": "a.md", "score": 2.0}]
    _, kwargs = mock_get.call_args
    assert kwargs["params"] == {"q": "neural networks", "top_k": 5}


def test_list_dead_letters_returns_data():
    client = KnowledgeGraphClient()
    payload = [{"file": "20260726T150000_a.md.txt", "source_file": "a.md", "error": "timeout"}]
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response(payload)) as mock_get:
        result = client.list_dead_letters()
    assert result[0].file == "20260726T150000_a.md.txt"
    assert result[0].source_file == "a.md"
    assert result[0].error == "timeout"
    assert mock_get.call_args[0][0].endswith("/list_dead_letters")


def test_list_dead_letters_returns_empty_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        assert client.list_dead_letters() == []


def test_clear_dead_letters_returns_removed_count():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post",
               return_value=_mock_response({"removed": 3})) as mock_post:
        assert client.clear_dead_letters() == 3
    assert mock_post.call_args[0][0].endswith("/clear_dead_letters")


def test_clear_dead_letters_returns_zero_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post", side_effect=requests.ConnectionError("down")):
        assert client.clear_dead_letters() == 0


def test_entities_for_file_forwards_rel_path_and_returns_data():
    client = KnowledgeGraphClient()
    payload = {"entities": [{"id": "e1", "label": "E1"}], "edges": [], "extracted_by": "qwen2.5:7b"}
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response(payload)) as mock_get:
        result = client.entities_for_file("notes/a.md")
    assert result.entities[0].id == "e1"
    assert result.edges == []
    assert result.extracted_by == "qwen2.5:7b"
    assert mock_get.call_args.kwargs["params"] == {"rel": "notes/a.md"}


def test_entities_for_file_returns_empty_shape_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        result = client.entities_for_file("notes/a.md")
    assert result.entities == []
    assert result.edges == []


def test_ollama_ready_false_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        assert client._ollama_ready() is False


def test_ollama_ready_reflects_response():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", return_value=_mock_response({"reachable": True})):
        assert client._ollama_ready() is True


def test_ollama_deep_search_merges_graph_and_chroma_scores():
    client = KnowledgeGraphClient()
    chroma = MagicMock()
    chroma.query.return_value = [GraphSearchResult(source_file="b.md", score=0.9)]
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response([{"source_file": "a.md", "score": 2.0}])):
        results = client.ollama_deep_search("q", top_k=10, chroma=chroma)

    by_file = {r.source_file: r.score for r in results}
    assert by_file["a.md"] == 1.0  # normalized max score from graph ranking
    assert by_file["b.md"] == 0.9  # from chroma, no graph match


def test_ollama_deep_search_returns_empty_when_no_scores():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", return_value=_mock_response([])):
        assert client.ollama_deep_search("q") == []


def test_drop_index_posts_to_kg():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post") as mock_post:
        client.drop_index()
    assert mock_post.call_args[0][0].endswith("/drop_index")


def test_taint_file_forwards_rel_and_returns_tainted_flag():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post",
               return_value=_mock_response({"tainted": True})) as mock_post:
        assert client.taint_file("notes/a.md") is True
    assert mock_post.call_args.kwargs["params"] == {"rel": "notes/a.md"}


def test_taint_file_returns_false_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post", side_effect=requests.ConnectionError("down")):
        assert client.taint_file("notes/a.md") is False


def test_ranked_nodes_passes_params_and_returns_results():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response([{"source_file": "a.md", "score": 1.5, "label": "A"}])) as mock_get:
        result = client.ranked_nodes("neural networks", top_k=5)
    assert [r.model_dump() for r in result] == [{"source_file": "a.md", "score": 1.5, "label": "A"}]
    assert mock_get.call_args.kwargs["params"] == {"q": "neural networks", "top_k": 5}


def test_ranked_nodes_returns_empty_list_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        assert client.ranked_nodes("q") == []


def test_top_entities_passes_limit_and_returns_results():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response([{"id": "x", "label": "X", "degree": 3}])) as mock_get:
        result = client.top_entities(limit=10)
    assert [r.model_dump() for r in result] == [
        {"id": "x", "label": "X", "degree": 3, "sample_relations": [], "source_files": []}
    ]
    assert mock_get.call_args.kwargs["params"] == {"limit": 10}


def test_top_entities_returns_empty_list_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        assert client.top_entities() == []


def test_query_passes_params_and_returns_results():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response([{"text": "some context"}])) as mock_get:
        result = client.query("neural networks", budget=500)
    assert [r.model_dump() for r in result] == [{"text": "some context", "sources": []}]
    assert mock_get.call_args.kwargs["params"] == {"q": "neural networks", "budget": 500}


def test_query_returns_empty_list_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        assert client.query("q") == []


def test_start_stop_are_safe_no_ops():
    client = KnowledgeGraphClient()
    client.start()
    client.stop()  # must not raise, no HTTP calls expected


# ── Phase A retrieval capability mirror methods ──────────────────────────────

def test_expand_node_forwards_id_and_returns_response():
    client = KnowledgeGraphClient()
    payload = {"entities": [{"id": "n1", "label": "N1"}], "edges": [{"source": "c", "relation": "cites", "target": "n1"}]}
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response(payload)) as mock_get:
        result = client.expand_node("center", limit=25)
    assert result.entities[0].id == "n1"
    assert result.edges[0].relation == "cites"
    assert mock_get.call_args.kwargs["params"] == {"id": "center", "limit": 25}


def test_expand_node_empty_shape_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        result = client.expand_node("x")
    assert result.entities == [] and result.edges == []


def test_god_nodes_passes_limit_and_returns_rich_entities():
    client = KnowledgeGraphClient()
    payload = [{"id": "h", "label": "H", "degree": 5, "source_files": ["sources/a.md"], "sample_relations": ["cites"]}]
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response(payload)) as mock_get:
        result = client.god_nodes(limit=20)
    assert result[0].source_files == ["sources/a.md"]
    assert result[0].sample_relations == ["cites"]
    assert mock_get.call_args.kwargs["params"] == {"limit": 20}


def test_god_nodes_empty_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        assert client.god_nodes() == []


def test_surprising_connections_passes_limit_and_returns_links():
    client = KnowledgeGraphClient()
    payload = [{"entity_a": "a", "entity_b": "c", "bridge": "b", "relation_a": "cites",
                "relation_b": "extends", "score": 0.8}]
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response(payload)) as mock_get:
        result = client.surprising_connections(limit=5)
    assert result[0].bridge == "b"
    assert mock_get.call_args.kwargs["params"] == {"limit": 5}


def test_surprising_connections_empty_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        assert client.surprising_connections() == []


def test_authors_passes_limit_and_returns_summaries():
    client = KnowledgeGraphClient()
    payload = [{"author": "Ada Lovelace", "file_count": 3, "sample_entities": ["e1", "e2"]}]
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response(payload)) as mock_get:
        result = client.authors(limit=50)
    assert result[0].author == "Ada Lovelace" and result[0].file_count == 3
    assert mock_get.call_args.kwargs["params"] == {"limit": 50}


def test_authors_empty_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        assert client.authors() == []


def test_suggest_questions_passes_limit_and_returns_rows():
    client = KnowledgeGraphClient()
    payload = [{"question": "What connects 'A' and 'B'?", "grounding_source_file": "notes/a.md"}]
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response(payload)) as mock_get:
        result = client.suggest_questions(limit=5)
    assert result[0].grounding_source_file == "notes/a.md"
    assert mock_get.call_args.kwargs["params"] == {"limit": 5}


def test_suggest_questions_empty_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        assert client.suggest_questions() == []


def test_graph_relevance_sends_texts_as_json_body_and_returns_scores():
    client = KnowledgeGraphClient()
    payload = [{"score": 2, "matched_entities": ["A", "B"]}, {"score": 0, "matched_entities": []}]
    with patch("prismarium.services.knowledge_graph_client.requests.post",
               return_value=_mock_response(payload)) as mock_post:
        result = client.graph_relevance(["text one", "text two"])
    assert [r.score for r in result] == [2, 0]
    assert mock_post.call_args.kwargs["json"] == {"texts": ["text one", "text two"]}


def test_graph_relevance_degrades_to_zero_scores_preserving_length_when_unreachable():
    # Positional correspondence with the input list must survive a degrade
    # -- a caller zips this back against its own item list, so this must
    # not be `[]`, which would misalign every item after the first failure.
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post", side_effect=requests.ConnectionError("down")):
        result = client.graph_relevance(["a", "b", "c"])
    assert len(result) == 3
    assert all(r.score == 0 and r.matched_entities == [] for r in result)


def test_post_still_works_with_no_json_kwarg_for_existing_call_sites():
    # Regression guard for extending _post() with an optional `json` kwarg
    # -- every pre-existing call site (mark_stale, drop_index, taint_file,
    # clear_dead_letters) passes only `params`, and must keep working
    # unchanged now that `json` defaults to None.
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post") as mock_post:
        client.mark_stale()
    assert mock_post.call_args.kwargs["json"] is None


def test_vault_health_returns_response():
    client = KnowledgeGraphClient()
    payload = {"orphans": [{"id": "o1", "label": "O1", "source_file": "notes/a.md"}], "orphan_count": 1}
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response(payload)) as mock_get:
        result = client.vault_health(limit=7)
    assert result.orphan_count == 1
    assert result.orphans[0].id == "o1"
    assert mock_get.call_args[0][0].endswith("/vault_health")
    assert mock_get.call_args.kwargs["params"] == {"limit": 7}


def test_vault_health_empty_shape_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        result = client.vault_health()
    assert result.orphans == [] and result.orphan_count == 0


def test_timeline_forwards_query_and_returns_entries():
    client = KnowledgeGraphClient()
    payload = [{"id": "e1", "label": "Transformers", "source_file": "sources/a.md", "year": 2017}]
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response(payload)) as mock_get:
        result = client.timeline("transformers", limit=25)
    assert result[0].year == 2017
    assert mock_get.call_args.kwargs["params"] == {"q": "transformers", "limit": 25}


def test_timeline_empty_when_unreachable():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get", side_effect=requests.ConnectionError("down")):
        assert client.timeline("q") == []


# ── Malformed-response degrade (kg worker reachable, body doesn't parse) ──────
# The kg process responded, but the body doesn't match what the method
# expected -- a client/server Pydantic model mismatch across a rolling
# deploy, or a genuinely broken response. Previously unhandled: a
# ValidationError/AttributeError propagated as an unhandled exception
# through this client instead of degrading the same way "unreachable" does.

def test_god_nodes_degrades_on_malformed_list_item():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response([{"not": "a valid TopEntity"}])):
        assert client.god_nodes() == []


def test_status_degrades_to_unreachable_shape_on_malformed_body():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response({"not": "a valid KGStatus"})):
        result = client.status()
    assert result.state == "stale"
    assert result.last_error == "kg process unreachable"


def test_vault_health_degrades_on_malformed_body():
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.get",
               return_value=_mock_response({"not": "a valid VaultHealthResponse"})):
        result = client.vault_health()
    assert result.orphans == [] and result.orphan_count == 0


def test_taint_file_degrades_when_response_is_not_a_dict():
    # .get() on a non-dict response (e.g. the kg worker returning a bare
    # JSON list/string) raises AttributeError, same malformed-response
    # class as a Pydantic ValidationError elsewhere.
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post",
               return_value=_mock_response(["unexpected", "shape"])):
        assert client.taint_file("notes/a.md") is False


def test_graph_relevance_degrades_preserving_length_on_malformed_list_item():
    # Same positional-correspondence requirement as the network-failure
    # degrade path -- must stay `len(texts)` long, not collapse to [].
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post",
               return_value=_mock_response([{"not": "a valid GraphRelevance"}, {"also": "bad"}])):
        result = client.graph_relevance(["a", "b"])
    assert len(result) == 2
    assert all(r.score == 0 and r.matched_entities == [] for r in result)


def test_get_degrades_when_response_body_is_not_json():
    client = KnowledgeGraphClient()
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.json.side_effect = ValueError("not JSON")
    with patch("prismarium.services.knowledge_graph_client.requests.get", return_value=resp):
        assert client.god_nodes() == []


def test_clear_dead_letters_degrades_on_a_non_numeric_removed_field():
    # int()/float() on a malformed field raises ValueError, not caught by
    # _safe's original (ValidationError, TypeError, KeyError, AttributeError)
    # tuple -- the exact class of bug this whole hardening pass exists to
    # close, just from a plain conversion instead of a Pydantic model.
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post",
               return_value=_mock_response({"removed": "not-a-number"})):
        assert client.clear_dead_letters() == 0


def test_graph_relevance_degrades_when_response_length_does_not_match_input():
    # Every item can validate individually while the kg worker still sends
    # back the wrong number of rows -- _safe's except clauses can't catch
    # "nothing raised," so the length check has to be explicit. Without it,
    # this breaks the exact positional-correspondence invariant the
    # surrounding code comment promises to preserve on every degrade path.
    client = KnowledgeGraphClient()
    with patch("prismarium.services.knowledge_graph_client.requests.post",
               return_value=_mock_response([{"score": 1, "matched_entities": []}])):
        result = client.graph_relevance(["a", "b", "c"])
    assert len(result) == 3
    assert all(r.score == 0 and r.matched_entities == [] for r in result)
