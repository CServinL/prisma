# Setup

How Prismarium is meant to be deployed and what it needs.

- [Deployment model](#deployment-model)
- [Requirements](requirements.md) — hosts, LLM access, hardware, what to expect
- [Installation](installation.md) — run the container, update, connect clients
- [LLM backends](llm-backends.md) — Ollama, llama.cpp, cloud providers
- [Deployment models and access](deployment-models.md) — who can connect, passwords, TLS

## Deployment model

Prismarium is a **server**. Its work is long-running — scheduled research streams, knowledge-graph
indexing, embedding — so it belongs on an always-on Linux host: a home server, a mini PC, or a
rented VPS. It is not designed to run on the machine you work at.

```
        always-on Linux host                       your machines
┌──────────────────────────────────┐        ┌──────────────────────────┐
│  Prismarium server (container)       │◄──────►│  Browser / PWA (any OS)  │
│  API · Web · ChromaDB · KG       │  HTTP  │  Desktop app (Linux)     │
│  vault, streams, indexes         │  sync  │  local copy of the vault │
└──────────────┬───────────────────┘        └──────────────────────────┘
               │
               ▼
      LLM backend(s): local or cloud
```

- **One vault per server.** The server owns the vault. The desktop app keeps its own synced
  copy of it, so running the server and the desktop app on the same machine means two copies.
  That setup is for developers testing specific things only, not a supported deployment.
- **The server does not bundle an LLM.** It needs access to one or more — see
  [Requirements](requirements.md).

## Platforms

| Component | Linux | Windows / macOS |
|---|---|---|
| Server (container) | Supported | Not planned |
| Browser / PWA client | Supported | Works from any modern browser; no local vault copy |
| Desktop app (Tauri) | Supported, includes vault sync | Wanted — community-maintained |

Linux is the only supported server platform. Anyone can install Linux or rent a Linux host, and
a Windows or macOS server would be a Linux container in a VM anyway. The desktop app is Rust +
Tauri and currently builds only for Linux; Windows and macOS builds are open for community
contributors who have the hardware to build and test them.

The container runs under Podman (rootless works) or Docker.
