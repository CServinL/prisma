<p align="center">
  <img src="ui/static/prismarium-icon.svg" alt="Prismarium" width="120">
</p>

# Prismarium
*A research workspace: a Markdown vault of your notes and papers that you can search and chat with, kept growing by research streams from Zotero and academic sources.*

[![Sponsor](https://img.shields.io/badge/Sponsor-CServinL-ea4aaa?logo=github)](https://github.com/sponsors/CServinL)

[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![Contributor Covenant](https://img.shields.io/badge/Contributor%20Covenant-2.1-4baaaa.svg)](CODE_OF_CONDUCT.md)

Prismarium is early-stage software. It runs as a server on an always-on Linux host, and you use it from a
browser, an installable PWA, or the Linux desktop app.

## What it does

- **Vault.** Notes, sources, chats and streams are plain Markdown and YAML files you own, with no
  database behind them. The search and graph indexes are built from those files.
- **Chat with your vault.** A grounded assistant searches your notes, sources and past chats, can
  follow the knowledge graph, and tags each claim in a reply with what supports it: a source, or
  an inference.
- **Search.** Keyword search, and semantic search re-ranked by the knowledge graph.
- **Knowledge graph.** Entities and relationships extracted from your files by an LLM.
- **Research streams.** Saved searches that run on a schedule over the sources you enable (arXiv and
  Semantic Scholar by default; PubMed, OpenLibrary, Google Books and IEEE Xplore optionally), drop
  duplicates and papers the LLM judges irrelevant, and add the rest to a Zotero collection.
- **Zotero stays your reference library.** Prismarium adds to it; it does not replace it.
- **Literature review.** A one-off report on a topic, from the same sources.

Indexing and streams are long-running background work; Prismarium fills your vault over time. See
[Features](docs/wiki/using/features.md).

## What it needs

- An always-on **Linux host**: a home server, a mini PC, or a rented VPS. Linux is the only
  supported server platform; any browser on any OS works as a client.
- Access to an **LLM**. Prismarium bundles none: use local Ollama or llama.cpp, or a cloud provider
  such as OpenRouter, for each kind of work. Embeddings for search must be local, and a CPU is
  enough for them.
- Optionally a **Zotero** account and API key.

See [Requirements](docs/wiki/setup/requirements.md).

## Install

Run the container image on your server and open the web UI on port `8766`:

```bash
podman run -d --name prismarium -p 8765:8765 -p 8766:8766 \
  -e HOME=/data -w /data -v prismarium-data:/data \
  -v "$PWD/config.toml":/data/.config/prismarium/config.toml:ro \
  ghcr.io/prismarium/prismarium-server:<tag>
```

Configure the LLM backends and a password first. Read [Installation](docs/wiki/setup/installation.md)
and [Deployment models and access](docs/wiki/setup/deployment-models.md) before exposing the
server to a network: by default anyone on the private network can connect without logging in.

To run from source, see [Development setup](docs/dev/setup.md).

## Documentation

- **[User documentation](docs/wiki/README.md)** — setup, usage, configuration reference
- **[Developer documentation](docs/dev/README.md)** — ontology, architecture, decisions, plan
- **[Agent skill](docs/agent-skills/prismarium/SKILL.md)** — the REST API and vault link syntax, for
  scripts and AI agents working with a running instance

## Built with

Python 3.12 and FastAPI for the API; SvelteKit for the UI, as a PWA or inside a Tauri desktop
shell ([prismarium-desktop](https://github.com/Prismarium/prismarium-desktop)); ChromaDB for semantic
search; Kùzu for the knowledge graph; Ollama, llama.cpp and OpenAI-compatible APIs for LLMs. A
supervisor process runs the API, web UI, ChromaDB and knowledge-graph module as independent,
crash-isolated processes ([ADR-012](docs/dev/adr/ADR-012-process-supervision.md)).

## Community

Questions, ideas and bug reports go to GitHub; see [Community](docs/wiki/community.md) for where.

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md), the
[Code of Conduct](CODE_OF_CONDUCT.md), [GOVERNANCE.md](GOVERNANCE.md) and the
[Security Policy](SECURITY.md).

## License

Apache License 2.0 — see [LICENSE](LICENSE).
