"""Unit tests for ChromaIndexer and chroma_service helpers."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from prismarium.services.chroma_service import ChromaIndexer, _chunk_markdown, _embed_texts


# ── _chunk_markdown ───────────────────────────────────────────────────────────

def test_chunk_markdown_preserves_content_across_chunks():
    # No longer heading-anchored (semchunk splits by token budget, not
    # markdown structure) — the contract that matters is that a forced
    # split doesn't lose any of the original content.
    text = "# Intro\nsome text\n## Section A\nmore text\n## Section B\neven more"
    chunks = _chunk_markdown(text, chunk_size=8)
    assert len(chunks) > 1
    joined = "".join(chunks)
    assert "some text" in joined
    assert "Section A" in joined
    assert "Section B" in joined


def test_chunk_markdown_short_text_returns_single_chunk():
    text = "No headings here. Just a paragraph."
    chunks = _chunk_markdown(text)
    assert len(chunks) == 1
    assert chunks[0] == text


def test_chunk_markdown_large_text_splits_by_token_budget():
    # semchunk estimates tokens as len(s)//4 here (matches kg's own
    # estimator) — each chunk should respect that budget, with some
    # slack for its atomic-unsplittable-fallback on text with no natural
    # split points.
    body = "x" * 2000
    chunks = _chunk_markdown(body, chunk_size=100)
    assert len(chunks) > 1
    for c in chunks:
        assert len(c) // 4 <= 100 + 5


def test_chunk_markdown_empty_text_returns_one_chunk():
    chunks = _chunk_markdown("")
    assert len(chunks) == 1


# ── _embed_texts ──────────────────────────────────────────────────────────────

def test_embed_texts_returns_embeddings_on_200():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"embeddings": [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]]}
    with patch("prismarium.services.chroma_service.requests.post", return_value=mock_resp):
        result = _embed_texts(["hello", "world"], model="nomic-embed-text")
    assert result == [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]]


def test_embed_texts_returns_none_on_non_200():
    mock_resp = MagicMock()
    mock_resp.status_code = 500
    with patch("prismarium.services.chroma_service.requests.post", return_value=mock_resp):
        result = _embed_texts(["hello"], model="nomic-embed-text")
    assert result is None


def test_embed_texts_returns_none_on_exception():
    with patch("prismarium.services.chroma_service.requests.post", side_effect=ConnectionError("down")):
        result = _embed_texts(["hello"], model="nomic-embed-text")
    assert result is None


# ── ChromaIndexer ─────────────────────────────────────────────────────────────

@pytest.fixture
def vault(tmp_path):
    from prismarium.services.vault import VaultService
    v = VaultService(vault_root=tmp_path / "vault")
    v.ensure_dirs()
    return v


@pytest.fixture
def indexer(vault):
    return ChromaIndexer(vault, embedding_model="nomic-embed-text")


def _mock_chroma_collection():
    col = MagicMock()
    col.count.return_value = 0
    return col


def _mock_chroma_client(collection):
    client = MagicMock()
    client.get_or_create_collection.return_value = collection
    return client


def test_status_returns_zero_on_empty_collection(indexer):
    col = _mock_chroma_collection()
    client = _mock_chroma_client(col)
    with patch("chromadb.HttpClient", return_value=client):
        status = indexer.status()
    assert status.chunks == 0
    assert status.files_indexed == 0
    assert status.model == "nomic-embed-text"
    assert status.provider == "ollama"
    assert status.current_activity is None


def test_full_index_sets_activity_per_file_then_clears(indexer, vault):
    md_file = vault.root / "notes" / "test.md"
    md_file.parent.mkdir(parents=True, exist_ok=True)
    md_file.write_text("# Title\nSome content here.", encoding="utf-8")

    col = _mock_chroma_collection()
    client = _mock_chroma_client(col)
    embed = [[0.1] * 768]

    with patch("chromadb.HttpClient", return_value=client):
        indexer._ensure_client()
        with patch("prismarium.services.chroma_service.resource_lock.acquire", return_value=(True, "local-ollama", "req-1")), \
             patch("prismarium.services.chroma_service.resource_lock.release"), \
             patch("prismarium.services.chroma_service._embed_texts", return_value=embed), \
             patch.object(indexer, "_set_activity", wraps=indexer._set_activity) as mock_set_activity:
            indexer._full_index()

    activities = [c.args[0] for c in mock_set_activity.call_args_list]
    assert any(a and "scanning file" in a and "test.md" in a for a in activities)
    assert activities[-1] is None  # cleared when done
    assert indexer.status().current_activity is None


def test_full_index_skips_chats_directory(indexer, vault):
    # ChromaDB has no trust_tier field to filter chat content out at query
    # time (unlike the knowledge graph) — chats must never enter the index.
    chat_file = vault.root / "chats" / "session.md"
    chat_file.parent.mkdir(parents=True, exist_ok=True)
    chat_file.write_text("---\ntype: chat\n---\n### You\nhi", encoding="utf-8")
    note_file = vault.root / "notes" / "test.md"
    note_file.parent.mkdir(parents=True, exist_ok=True)
    note_file.write_text("# Title\nSome content.", encoding="utf-8")

    col = _mock_chroma_collection()
    client = _mock_chroma_client(col)
    embed = [[0.1] * 768]

    with patch("chromadb.HttpClient", return_value=client):
        indexer._ensure_client()
        with patch("prismarium.services.chroma_service.resource_lock.acquire", return_value=(True, "local-ollama", "req-1")), \
             patch("prismarium.services.chroma_service.resource_lock.release"), \
             patch("prismarium.services.chroma_service._embed_texts", return_value=embed):
            indexer._full_index()

    assert "chats/session.md" not in indexer._manifest
    assert "notes/test.md" in indexer._manifest


def test_query_empty_collection_returns_empty(indexer):
    col = _mock_chroma_collection()
    col.count.return_value = 0
    client = _mock_chroma_client(col)
    with patch("chromadb.HttpClient", return_value=client):
        result = indexer.query("test question", top_k=5)
    assert result == []


def test_query_returns_ranked_file_scores(indexer, vault):
    col = _mock_chroma_collection()
    col.count.return_value = 6
    col.query.return_value = {
        "metadatas": [[
            {"path": "notes/a.md", "chunk": 0},
            {"path": "notes/b.md", "chunk": 0},
            {"path": "notes/a.md", "chunk": 1},
        ]],
        "distances": [[0.1, 0.5, 0.3]],  # lower distance = more similar
    }
    client = _mock_chroma_client(col)
    embed = [[0.1] * 768]
    with patch("chromadb.HttpClient", return_value=client):
        # Must mock resource_lock — otherwise this hits whatever supervisor
        # happens to be reachable on the default port on the machine running
        # the tests (e.g. a real `prismarium serve` the developer has up), which
        # is both flaky and an unintended side effect on production state.
        with patch("prismarium.services.chroma_service.resource_lock.acquire", return_value=(True, "local-ollama", "req-1")), \
             patch("prismarium.services.chroma_service.resource_lock.release"), \
             patch("prismarium.services.chroma_service._embed_texts", return_value=embed):
            result = indexer.query("neural networks", top_k=5)

    assert len(result) == 2
    # a.md has best chunk at distance 0.1 → score 0.9; b.md at 0.5 → score 0.5
    assert result[0].source_file == "notes/a.md"
    assert abs(result[0].score - 0.9) < 1e-6
    assert result[1].source_file == "notes/b.md"
    assert abs(result[1].score - 0.5) < 1e-6


def test_query_drops_hits_below_relevance_floor(indexer, vault):
    # Regression: query() used to always return its top_k nearest neighbors
    # even when none of them were actually related to the question -- a
    # vault with nothing on-topic would still hand back its "least bad"
    # matches, which downstream (chat_tools.py's search_vault) had no way to
    # tell apart from a real hit. Distance 0.9 -> score 0.1, well under
    # _MIN_RELEVANCE_SCORE, so this should be filtered out entirely rather
    # than ranked in.
    col = _mock_chroma_collection()
    col.count.return_value = 3
    col.query.return_value = {
        "metadatas": [[{"path": "notes/unrelated.md", "chunk": 0}]],
        "distances": [[0.9]],
    }
    client = _mock_chroma_client(col)
    embed = [[0.1] * 768]
    with patch("chromadb.HttpClient", return_value=client):
        with patch("prismarium.services.chroma_service.resource_lock.acquire", return_value=(True, "local-ollama", "req-1")), \
             patch("prismarium.services.chroma_service.resource_lock.release"), \
             patch("prismarium.services.chroma_service._embed_texts", return_value=embed):
            result = indexer.query("something the vault has nothing on", top_k=5)

    assert result == []


def test_query_leases_with_interactive_priority(indexer, vault):
    # Confirmed live 2026-08-27: query() used to lease with no priority at
    # all, defaulting to "background" -- the same unprivileged tier as
    # ChromaIndexer's own background embedding work, so a live chat turn's
    # search could get starved by the indexer and come back empty for a
    # reason that had nothing to do with relevance. SEARCH_VAULT is a live
    # turn waiting on a reply, same as RECALL (which already passes this
    # correctly) -- it must never queue behind bulk background work.
    col = _mock_chroma_collection()
    col.count.return_value = 1
    col.query.return_value = {"metadatas": [[{"path": "notes/a.md", "chunk": 0}]], "distances": [[0.1]]}
    client = _mock_chroma_client(col)
    with patch("chromadb.HttpClient", return_value=client), \
         patch("prismarium.services.chroma_service.resource_lock.acquire", return_value=(True, "local-embeddings", "req-1")) as acquire, \
         patch("prismarium.services.chroma_service.resource_lock.release"), \
         patch("prismarium.services.chroma_service._embed_texts", return_value=[[0.1] * 768]):
        indexer.query("anything", top_k=5)

    assert acquire.call_args.kwargs["priority"] == "interactive"


def test_upsert_file_updates_manifest(indexer, vault, tmp_path):
    md_file = vault.root / "notes" / "test.md"
    md_file.parent.mkdir(parents=True, exist_ok=True)
    md_file.write_text("# Title\nSome content here.", encoding="utf-8")

    col = _mock_chroma_collection()
    client = _mock_chroma_client(col)
    # "# Title\nSome content here." → 1 chunk after heading split
    embed = [[0.1] * 768]

    with patch("chromadb.HttpClient", return_value=client):
        indexer._ensure_client()
        with patch("prismarium.services.chroma_service._embed_texts", return_value=embed):
            result = indexer._upsert_file(md_file)

    assert result is True
    rel = str(md_file.relative_to(vault.root))
    assert rel in indexer._manifest
    assert col.upsert.called


def test_upsert_file_skips_on_embedding_failure(indexer, vault):
    md_file = vault.root / "notes" / "bad.md"
    md_file.parent.mkdir(parents=True, exist_ok=True)
    md_file.write_text("# Content\nSome text.", encoding="utf-8")

    col = _mock_chroma_collection()
    client = _mock_chroma_client(col)

    with patch("chromadb.HttpClient", return_value=client):
        indexer._ensure_client()
        with patch("prismarium.services.chroma_service._embed_texts", return_value=None):
            result = indexer._upsert_file(md_file)

    assert result is False
    assert not col.upsert.called


def test_upsert_file_skips_when_mtime_unchanged(indexer, vault):
    md_file = vault.root / "notes" / "test.md"
    md_file.parent.mkdir(parents=True, exist_ok=True)
    md_file.write_text("# Title\nSome content here.", encoding="utf-8")

    col = _mock_chroma_collection()
    client = _mock_chroma_client(col)
    embed = [[0.1] * 768]

    with patch("chromadb.HttpClient", return_value=client):
        indexer._ensure_client()
        with patch("prismarium.services.chroma_service._embed_texts", return_value=embed) as mock_embed:
            first = indexer._upsert_file(md_file)
            # Simulates a spurious watchdog re-fire (e.g. a metadata-only touch on
            # WSL2) with no actual content change — mtime is identical.
            second = indexer._upsert_file(md_file)

    assert first is True
    assert second is False
    assert mock_embed.call_count == 1
    assert col.upsert.call_count == 1


def test_delete_file_removes_from_manifest(indexer, vault):
    md_file = vault.root / "notes" / "gone.md"
    rel = str(md_file.relative_to(vault.root))
    indexer._manifest[rel] = 12345.0

    col = _mock_chroma_collection()
    client = _mock_chroma_client(col)

    with patch("chromadb.HttpClient", return_value=client):
        indexer._ensure_client()
        result = indexer._delete_file(md_file)

    assert result is True
    assert rel not in indexer._manifest
    col.delete.assert_called_once_with(where={"path": rel})


def test_query_skips_embed_when_lease_denied(indexer, vault):
    col = _mock_chroma_collection()
    col.count.return_value = 6
    client = _mock_chroma_client(col)

    with patch("chromadb.HttpClient", return_value=client):
        with patch("prismarium.services.chroma_service.resource_lock.acquire", return_value=(False, None, None)):
            with patch("prismarium.services.resource_lock.backoff.retry_with_backoff",
                       side_effect=lambda attempt, is_success, **kw: attempt()):
                with patch("prismarium.services.chroma_service._embed_texts") as mock_embed:
                    result = indexer.query("neural networks", top_k=5)

    assert result == []
    assert not mock_embed.called


def test_full_index_skips_when_lease_denied(indexer, vault):
    col = _mock_chroma_collection()
    client = _mock_chroma_client(col)

    with patch("chromadb.HttpClient", return_value=client):
        with patch("prismarium.services.chroma_service.resource_lock.acquire", return_value=(False, None, None)):
            with patch("prismarium.services.resource_lock.backoff.retry_with_backoff",
                       side_effect=lambda attempt, is_success, **kw: attempt()):
                with patch.object(indexer, "_upsert_file") as mock_upsert:
                    indexer._full_index()

    assert not mock_upsert.called


# ── Incremental update: lease-denial must not silently drop tracked files ────

def test_process_incremental_requeues_files_when_lease_denied(indexer, vault):
    md_file = vault.root / "notes" / "test.md"
    md_file.parent.mkdir(parents=True, exist_ok=True)
    md_file.write_text("# Title\nSome content.", encoding="utf-8")

    with patch("prismarium.services.chroma_service.resource_lock.acquire", return_value=(False, None, None)), \
         patch("prismarium.services.resource_lock.backoff.retry_with_backoff",
               side_effect=lambda attempt, is_success, **kw: attempt()), \
         patch.object(indexer, "_upsert_file") as mock_upsert:
        indexer._process_incremental({md_file})

    assert not mock_upsert.called
    assert md_file in indexer._pending  # re-queued, not silently dropped


def test_process_incremental_deletion_unaffected_by_lease_denial(indexer, vault):
    missing_file = vault.root / "notes" / "deleted.md"  # doesn't exist on disk

    with patch("prismarium.services.chroma_service.resource_lock.acquire", return_value=(False, None, None)), \
         patch("prismarium.services.resource_lock.backoff.retry_with_backoff",
               side_effect=lambda attempt, is_success, **kw: attempt()), \
         patch.object(indexer, "_delete_file", return_value=True) as mock_delete:
        indexer._process_incremental({missing_file})

    mock_delete.assert_called_once_with(missing_file)
    assert missing_file not in indexer._pending  # deletions never need a lease, never re-queued


def test_process_incremental_succeeds_and_saves_manifest_when_granted(indexer, vault):
    md_file = vault.root / "notes" / "test.md"
    md_file.parent.mkdir(parents=True, exist_ok=True)
    md_file.write_text("# Title\nSome content.", encoding="utf-8")

    with patch("prismarium.services.chroma_service.resource_lock.acquire", return_value=(True, "local-ollama", "req-1")), \
         patch("prismarium.services.resource_lock.release"), \
         patch.object(indexer, "_upsert_file", return_value=True) as mock_upsert, \
         patch.object(indexer, "_save_manifest") as mock_save:
        indexer._process_incremental({md_file})

    mock_upsert.assert_called_once_with(md_file)
    mock_save.assert_called_once()
    assert md_file not in indexer._pending


def test_loop_requeues_the_batch_when_a_cycle_raises(indexer, vault):
    # The queue is cleared before processing -- a raised (not just
    # lease-denied) cycle must not lose the batch and must not kill the loop.
    md_file = vault.root / "notes" / "x.md"
    md_file.parent.mkdir(parents=True, exist_ok=True)
    md_file.write_text("c", encoding="utf-8")
    with indexer._lock:
        indexer._pending.add(md_file)

    calls = []

    def flaky(pending):
        calls.append(1)
        if len(calls) >= 2:
            indexer._stop_event.set()
        raise RuntimeError("boom")

    with patch.object(indexer, "_full_index"), \
         patch.object(indexer, "_process_incremental", side_effect=flaky), \
         patch.object(indexer._stop_event, "wait"):
        indexer._stop_event.clear()
        indexer._loop()

    assert len(calls) == 2  # retried after the first failure instead of dying
    assert md_file in indexer._pending  # the batch was re-queued, not dropped


def test_save_and_load_manifest(indexer, vault):
    col = _mock_chroma_collection()
    client = _mock_chroma_client(col)

    with patch("chromadb.HttpClient", return_value=client):
        indexer._ensure_client()

    indexer._manifest["notes/x.md"] = 999.0
    indexer._save_manifest()

    assert indexer._manifest_path.exists()
    data = json.loads(indexer._manifest_path.read_text())
    assert data["notes/x.md"] == 999.0


# ── taint_file ──────────────────────────────────────────────────────────────

def test_taint_file_returns_false_for_nonexistent_file(indexer):
    assert indexer.taint_file("notes/does-not-exist.md") is False


def test_taint_file_clears_manifest_entry_and_enqueues_existing_file(indexer, vault):
    f = vault.root / "notes" / "test.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("some content", encoding="utf-8")
    indexer._manifest["notes/test.md"] = 12345.0

    tainted = indexer.taint_file("notes/test.md")

    assert tainted is True
    assert "notes/test.md" not in indexer._manifest
    assert f in indexer._pending


# ── embedding model consistency ──────────────────────────────────────────────
# A collection's vectors are only comparable to a query vector if both were
# built by the same embedding model -- get_or_create_collection reuses old
# vectors under a new model with no error and no dimension check, so this is
# the only thing standing between a config change and silently wrong search
# results.

def test_check_embedding_model_bootstraps_on_first_run(indexer):
    col = _mock_chroma_collection()
    client = _mock_chroma_client(col)
    with patch("chromadb.HttpClient", return_value=client):
        indexer._ensure_client()

    assert indexer._embedding_model_mismatch is False
    recorded = json.loads(indexer._embedding_model_path.read_text())
    assert recorded == {"provider": "ollama", "model": "nomic-embed-text"}


def test_check_embedding_model_detects_mismatch(indexer):
    indexer._chroma_dir.mkdir(parents=True, exist_ok=True)
    indexer._embedding_model_path.write_text(
        json.dumps({"provider": "ollama", "model": "some-other-model"}), encoding="utf-8"
    )
    col = _mock_chroma_collection()
    client = _mock_chroma_client(col)
    with patch("chromadb.HttpClient", return_value=client):
        indexer._ensure_client()

    assert indexer._embedding_model_mismatch is True


def test_check_embedding_model_matches_recorded_model(indexer):
    indexer._chroma_dir.mkdir(parents=True, exist_ok=True)
    indexer._embedding_model_path.write_text(
        json.dumps({"provider": "ollama", "model": "nomic-embed-text"}), encoding="utf-8"
    )
    col = _mock_chroma_collection()
    client = _mock_chroma_client(col)
    with patch("chromadb.HttpClient", return_value=client):
        indexer._ensure_client()

    assert indexer._embedding_model_mismatch is False


def test_query_returns_empty_without_embedding_when_mismatched(indexer):
    col = _mock_chroma_collection()
    col.count.return_value = 6
    client = _mock_chroma_client(col)
    with patch("chromadb.HttpClient", return_value=client):
        indexer._ensure_client()
    indexer._embedding_model_mismatch = True

    with patch("prismarium.services.chroma_service._embed_texts") as mock_embed:
        result = indexer.query("test question", top_k=5)

    assert result == []
    mock_embed.assert_not_called()


def test_upsert_file_skips_when_mismatched(indexer, vault):
    f = vault.root / "notes" / "test.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("some content", encoding="utf-8")
    indexer._embedding_model_mismatch = True

    with patch("prismarium.services.chroma_service._embed_texts") as mock_embed:
        result = indexer._upsert_file(f)

    assert result is False
    mock_embed.assert_not_called()
