# Requirements

## An always-on Linux host

Podman or Docker, and persistent storage for the vault and indexes. Prismarium runs as a set of
supervised processes (API, web UI, ChromaDB, knowledge graph) inside one container.

## LLM access

Prismarium needs access to an LLM backend and does not bundle one. It can use:

- local backends — Ollama, llama.cpp;
- cloud providers that support the OpenAI API;
- several resources and several models at once, each assigned to the work it should do.

Embeddings for semantic search must come from a local backend (`ollama` or `llama_cpp`).

## What needs what

| Work | Backend | Hardware |
|---|---|---|
| Embeddings (vector search) | local | CPU is enough |
| Chat | local or cloud | GPU for fast local; or use a cloud provider |
| Knowledge-graph extraction | local or cloud | same as chat |
| Prismarium itself | — | CPU and RAM |

Two common setups follow from this:

- **No GPU:** local CPU embeddings, with chat and knowledge-graph extraction on a cloud provider.
- **GPU host:** everything local.

## What to expect

Indexing is slow, even with a cloud provider. Research streams are long-running: they return
partial results and keep adding to your library over time. Prismarium is a workspace that fills in
the background, not an instant-answer tool.

Timings and resource figures are not yet measured; they will be documented from real runs.
