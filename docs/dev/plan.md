# Plan: ready for a community

**Goal:** start the Prismarium community. The repository must be ready first.

## Ready means

A person with an always-on Linux host can, using only what is in the repository:

1. Understand in about 30 seconds what Prismarium is and whether it is for them.
2. Install it with the container, point it at an LLM and log in.
3. Use it from a browser or the Linux desktop app and see it working.
4. Update it without breaking anything.
5. Find where to ask questions, report bugs and contribute.

A contributor can set up a development environment, run the tests and open a PR.

## Decisions

- Server is Linux only, on an always-on host, container-first (Podman or Docker).
- The server bundles no LLM; it uses local or cloud backends the operator configures.
- Any browser on any OS is a client. The desktop app is Linux only for now; Windows and macOS
  desktop builds are left to the community.
- No supported single-machine setup; running server and desktop together is developer-only.
- Hosted or managed service: out of scope for now.

## Workstreams, in order

### B. Install and operate
- One server-mode compose file; immutable `vX.Y.Z` image tags published from `v*` git tags.
- A general `prismarium` Helm chart with neutral defaults; LLM endpoints and pools as values.
- Password setup, TLS reverse-proxy guidance, update path.
- LLM configuration: a minimal single-provider config for first install, an advanced page for
  multiple pools and models.
- First-run feedback when no LLM is reachable or a model is missing.
- Set expectations for slow indexing and long-running streams; consider a small pre-indexed
  sample vault for evaluators.
- Restart safety: interrupted indexing and stream runs resume; partial results survive; the
  container's stop grace period covers the supervisor's graceful shutdown.

### A. Identity and cleanup
- One product statement across README, pyproject, CLI help, GOVERNANCE, CONTRIBUTING, SECURITY.
- Decide the fate of the legacy discovery/review pipeline; mark or remove it.
- Remove leftover WSL code and docs.

### C. Contributor path
- Development setup doc, including running server and desktop together for testing.
- Platform contribution guide for macOS, Windows and ARM.
- Issue and PR templates, labels, good first issues; triage the public `TODO.md`.

### D. Community infrastructure
- GitHub Discussions, a public roadmap, screenshots or a short demo.

### E. Launch
- Only after the above, with community research redone from sourced material.

## Gate

Someone follows the docs on a clean Linux host with nothing else, using at least one local and
one cloud LLM configuration. Record indexing time against vault size, stream run time, and
resource use.

## Open questions

- Fate of the legacy pipeline (keep, demote, remove).
- First audience: self-hosters, university labs with IT support, or both.
- OpenAI-compatible endpoints are reachable today only through `base_url` overrides, and for
  `[llm]` only with `provider = "openrouter"` (see `suspected-bugs.md`). Decide on a
  first-class generic provider; none of this has been verified against a live endpoint.
- Whether embeddings should ever be allowed through a cloud provider.
- Whether the server should detect a same-machine desktop and avoid the duplicate vault.
- Public-internet access needs OIDC, which is not implemented; until then clients must connect
  from private addresses.
- Measured indexing times, memory and disk requirements.
