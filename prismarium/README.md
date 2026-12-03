# Package map

The Python package behind `prismarium serve`. For how the processes fit together see
[Architecture](../docs/dev/architecture.md) and
[ADR-012](../docs/dev/adr/ADR-012-process-supervision.md); for the folder rationale see
[ADR-006](../docs/dev/adr/ADR-006-simple-folder-structure.md).

| Path | Holds |
|---|---|
| `server/` | The processes and their routes: `supervisor.py` starts and watches them, `app.py` is the API, `web_app.py` serves the UI at `/app`, `kg_app.py` owns the knowledge graph. Routes are split by area (`notes_routes.py`, `streams_routes.py`, `zotero_routes.py`, `search_routes.py`, `graph_routes.py`, `sync_routes.py`, `admin_routes.py`); `auth.py` decides who may connect |
| `services/` | The vault (`vault.py`), the semantic index (`chroma_service.py`), the knowledge graph (`knowledge_graph_service.py`), the stream runner (`stream_runner.py`), duplicate detection (`dedup.py`), rate limiting, rendering, and the chat's LLM, tools, prompts and rendering (`chat_*.py`) |
| `agents/` | LLM-driven components: search, analysis, report, Zotero, chat, and the chat's session graph and orchestrator |
| `integrations/` | `sources/` has one module per academic source; `zotero/` is the Zotero Web API client |
| `storage/` | The Pydantic models (`models/`), the pending-write queue and the JSON Schema export |
| `schema_gov/` | Versioned persisted formats and their migrations |
| `cli/` | The `prismarium` command (Click) |
| `utils/` | Configuration loading, text helpers, vault path helpers |
| `coordinator.py` | The one-off literature review pipeline |
| `connectivity.py` | The online/offline monitor |
