"""Prismarium Knowledge Graph process — owns the sole Kùzu connection and does
all LLM extraction, isolated from the API process (see ADR-012's follow-up
section and TODO.md).

Runs independently: a native-extension crash in Kùzu, or a wedged
extraction call, doesn't take REST/WebSocket traffic down with it, and this
process can be restarted on its own. Kùzu itself only allows one process to
ever hold its database open (verified empirically — see
knowledge_graph_service.py's module docstring), so this process is the only
place `KnowledgeGraphService` may run.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from typing import Annotated

from fastapi import FastAPI, Query
from pydantic import BaseModel, Field

from prismarium.server import log_setup as _log_setup
from prismarium.services import kg_queries
from prismarium.services.knowledge_graph_service import TOP_ENTITIES_CACHE_SIZE, KnowledgeGraphService
from prismarium.services.vault import VaultService
from prismarium.storage.models.kg_models import (
    AuthorSummary,
    ClearDeadLettersResponse,
    DeadLetterEntry,
    EntitiesForFileResponse,
    ExpandNodeResponse,
    GraphQueryResult,
    GraphRelevance,
    GraphSearchResult,
    KGStatus,
    MarkStaleResponse,
    OllamaReadyResponse,
    RankedNode,
    StatusResponse,
    SuggestedQuestion,
    SurprisingConnection,
    TaintFileResponse,
    TimelineEntry,
    TopEntity,
    VaultHealthResponse,
)

_LOG_PATHS = _log_setup.configure()
_log = logging.getLogger("prismarium.knowledge_graph")


# ── Config — loaded once here; supervisor.py keeps its own separate,
# deliberately stdlib-only resolver (see its module docstring's "stdlib
# only" constraint) since it can't depend on Pydantic. ─────────────────────

def _load_config():
    """Returns (ConfigLoader-or-None, PrismariumConfig). A broken/unreadable
    config.toml falls back to an in-memory default PrismariumConfig() rather
    than stopping this process from starting at all -- every field below
    already has a sensible default in the Pydantic model, so a load
    failure and "config.toml not present" should behave identically."""
    from prismarium.utils.config import ConfigLoader, PrismariumConfig
    try:
        loader = ConfigLoader()
        return loader, loader.config
    except Exception as exc:
        _log.warning("config load failed, falling back to in-memory defaults: %s", exc)
        return None, PrismariumConfig()


def _resolve_vault_root(loader) -> Path:
    if loader is not None:
        try:
            return loader.get_vault_root()
        except Exception as exc:
            _log.warning("get_vault_root() failed, falling back to ~/prismarium-vault: %s", exc)
    return Path.home() / "prismarium-vault"


def _resolve_kg_api_key(llm_config) -> str:
    try:
        return llm_config.resolve_api_key()
    except Exception:
        _log.warning("could not resolve openrouter API key for KG extraction", exc_info=True)
        return "ollama"


def _normalize_index_extensions(exts: list[str]) -> tuple[str, ...]:
    from prismarium.services.knowledge_graph_service import DEFAULT_INDEX_EXTENSIONS
    if not exts:
        return DEFAULT_INDEX_EXTENSIONS
    return tuple(e if e.startswith(".") else f".{e}" for e in exts)


_loader, _cfg = _load_config()

_vault = VaultService(vault_root=_resolve_vault_root(_loader))
_kg = KnowledgeGraphService(
    _vault,
    ollama_model=_cfg.llm.model,
    ollama_base_url=_cfg.llm.base_url,
    provider=_cfg.llm.provider,
    api_key=_resolve_kg_api_key(_cfg.llm),
    context_window_override=_cfg.llm.context_window,
    max_output_fraction=_cfg.kg.max_output_fraction,
    index_extensions=_normalize_index_extensions(_cfg.kg.index_extensions),
    extraction_concurrency=_cfg.kg.extraction_concurrency,
    token_budget=_cfg.kg.token_budget,
    max_entities=_cfg.kg.max_entities,
    max_relationships=_cfg.kg.max_relationships,
)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    _vault.ensure_dirs()
    _kg.start()
    _log.info("knowledge graph process ready")
    yield
    _kg.stop()


app = FastAPI(title="Prismarium Knowledge Graph", lifespan=_lifespan)


@app.get("/health", response_model=StatusResponse)
def health():
    return {"status": "ok"}


@app.get("/status", response_model=KGStatus)
def status():
    return _kg.status()


@app.post("/mark_stale", response_model=MarkStaleResponse)
def mark_stale(path: str | None = None):
    _kg.mark_stale(path)
    return {"status": _kg.status().state}


@app.post("/drop_index", response_model=StatusResponse)
def drop_index():
    _kg.drop_index()
    return {"status": "dropped"}


@app.post("/taint_file", response_model=TaintFileResponse)
def taint_file(rel: str = Query(...)):
    tainted = _kg.taint_file(rel)
    return {"tainted": tainted}


@app.get("/list_dead_letters", response_model=list[DeadLetterEntry])
def list_dead_letters():
    return _kg.list_dead_letters()


@app.post("/clear_dead_letters", response_model=ClearDeadLettersResponse)
def clear_dead_letters():
    removed = _kg.clear_dead_letters()
    return {"removed": removed}


# Every route here validates its own inputs -- the worker binds to a host
# (supervisor.py) and is directly reachable, so the /graph public router's
# bounds are not the only line of defence.

@app.get("/entities_for_file", response_model=EntitiesForFileResponse)
def entities_for_file(rel: str = Query(..., min_length=1, max_length=1024)):
    return _kg.entities_for_file(rel)


@app.get("/search", response_model=list[GraphSearchResult])
def search(q: str = Query(..., min_length=1, max_length=512), top_k: int = Query(20, ge=1, le=200)):
    """Raw graph query — keyword match over Entity nodes only, bypassing
    Ollama reasoning and ChromaDB entirely. Diagnostic tool: isolates the KG
    layer so a bad /search/deep result can be attributed to extraction vs.
    ranking vs. the LLM, rather than treated as one opaque failure."""
    return _kg.search(q, top_k=top_k)


@app.get("/ranked_nodes", response_model=list[RankedNode])
def ranked_nodes(q: str = Query(..., min_length=1, max_length=512), top_k: int = Query(20, ge=1, le=200)):
    return _kg.ranked_nodes(q, top_k=top_k)


@app.get("/query", response_model=list[GraphQueryResult])
def query(q: str = Query(..., min_length=1, max_length=512), budget: int = Query(1500, ge=1, le=20000)):
    return _kg.query(q, budget=budget)


@app.get("/top_entities", response_model=list[TopEntity])
def top_entities(limit: int = Query(TOP_ENTITIES_CACHE_SIZE, ge=1, le=TOP_ENTITIES_CACHE_SIZE)):
    """Cached ranking only -- no live Cypher call on this request path, see
    KnowledgeGraphService.top_entities()."""
    return _kg.top_entities(limit=limit)


@app.get("/ollama_ready", response_model=OllamaReadyResponse)
def ollama_ready():
    return {"reachable": _kg._ollama_ready()}


# ── Phase A retrieval capabilities (see kg_queries.py) — live Cypher, same
# pass-through pattern as /search and /entities_for_file above. ────────────────

@app.get("/expand_node", response_model=ExpandNodeResponse)
def expand_node(id: str = Query(..., min_length=1, max_length=512),
                limit: int = Query(kg_queries.DEFAULT_EXPAND, ge=1, le=kg_queries.EXPAND_MAX)):
    """One-hop neighbourhood of a single entity id."""
    return _kg.expand_node(id, limit=limit)


@app.get("/god_nodes", response_model=list[TopEntity])
def god_nodes(limit: int = Query(kg_queries.DEFAULT_TOP_ENTITIES, ge=1, le=kg_queries.GOD_NODES_MAX)):
    """Most-connected hub entities, with each one's source_file and up to 3
    sample relation strings (richer than /top_entities' cache read)."""
    return _kg.god_nodes(limit=limit)


@app.get("/surprising_connections", response_model=list[SurprisingConnection])
def surprising_connections(limit: int = Query(kg_queries.DEFAULT_TOP_ENTITIES, ge=1, le=kg_queries.SURPRISING_CONNECTIONS_MAX)):
    """Cached ranking only -- no live Cypher on this request path, see
    KnowledgeGraphService.surprising_connections()."""
    return _kg.surprising_connections(limit=limit)


@app.get("/authors", response_model=list[AuthorSummary])
def authors(limit: int = Query(kg_queries.DEFAULT_AUTHORS, ge=1, le=kg_queries.AUTHORS_MAX)):
    """Distinct Entity.author values grouped across the vault."""
    return _kg.authors(limit=limit)


@app.get("/suggest_questions", response_model=list[SuggestedQuestion])
def suggest_questions(
    limit: int = Query(kg_queries.DEFAULT_TOP_ENTITIES, ge=1, le=kg_queries.SUGGEST_QUESTIONS_MAX),
):
    """Cached ranking only -- no live Cypher on this request path, see
    KnowledgeGraphService.suggest_questions()."""
    return _kg.suggest_questions(limit=limit)


class GraphRelevanceRequest(BaseModel):
    # This route is directly reachable on the kg worker (see this module's
    # docstring) -- same validated-limit discipline as every other free-text
    # param below (e.g. `search`'s `q`). Both bounds live in kg_queries.py,
    # not as literals here, since zotero_routes.py's caller-side batching
    # must agree with them exactly.
    texts: list[Annotated[str, Field(max_length=kg_queries.GRAPH_RELEVANCE_MAX_TEXT_LENGTH)]] = (
        Field(max_length=kg_queries.GRAPH_RELEVANCE_MAX_TEXTS)
    )


@app.post("/graph_relevance", response_model=list[GraphRelevance])
def graph_relevance(body: GraphRelevanceRequest):
    """Text-overlap score against the vault's known entity labels, one per
    input text, same order -- lightweight stream-triage-by-graph-relevance
    design (see PR #106): no stream/Zotero content is ever indexed into
    Kùzu, this only scores arbitrary caller text against labels already
    extracted from the vault."""
    return _kg.graph_relevance(body.texts)


@app.get("/vault_health", response_model=VaultHealthResponse)
def vault_health(limit: int = Query(kg_queries.VAULT_HEALTH_MAX, ge=1, le=kg_queries.VAULT_HEALTH_MAX)):
    """Entities with zero RelatesTo edges (first-cut vault health)."""
    return _kg.vault_health(limit=limit)


@app.get("/timeline", response_model=list[TimelineEntry])
def timeline(q: str = Query(..., min_length=1, max_length=512),
             limit: int = Query(kg_queries.DEFAULT_TIMELINE, ge=1, le=kg_queries.TIMELINE_MAX)):
    """Entities matching `q`, joined to their Source.year, sorted chronologically."""
    return _kg.timeline(q, limit=limit)
