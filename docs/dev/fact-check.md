# Fact-check ledger

What has and has not been checked in the user-facing documentation, and how. A document is never
simply "verified": each entry says what was checked against the code, what was not, and what rests on
someone else's word.

The method is one of these, strongest first:

- **Test.** A test in `tests/unit/docs/` fails when the claim stops being true.
- **Run.** The behavior was executed and its output compared with the doc.
- **Read.** The code was read, and the callers searched for. Nothing was executed.
- **External.** True of software this project does not control (Ollama, browsers, Zotero); not checked here.
- **Stated.** Said by the maintainer, with no measurement behind it.
- **Not checked.**

Checked against `main` at `0447989`; the specifications added later were checked against `main` at `d16891d`. Guarded by tests: every route (`test_docs_routes.py`), every
`prismarium` command and option (`test_docs_cli.py`), every TOML example (`test_docs_toml.py`), every
concept field table (`test_concept_fields.py`), and that every code-style name in the docs exists in the code
(`test_docs_identifiers.py`). A name existing does not prove the sentence around it is true.

## User documentation

### reference/cli.md, reference/configuration.md
- **Test:** commands, options, routes, and every TOML block (including `[[compute_pools]]`, parsed by the
  supervisor's own loader).
- **Run:** defaults, by comparing with `PrismariumConfig()`.
- **Read:** exit codes; which variables the code reads; the config file lookup order; what a missing
  `*_env` variable does for Zotero, chat and `[llm]`.
- **Not checked:** the semantics of every compute-pool key beyond the loader's docstring.

### setup/installation.md
- **Read:** image tags (the build workflow), ports, `CMD` and `EXPOSE` (the Dockerfile), the paths under
  `HOME`, the default vault location, `/health`, that ChromaDB is loopback-only and the knowledge-graph
  process is not, the desktop app's settings fields.
- **Not checked:** the `podman run` command was never executed (no container runtime on the machine used);
  that an AppImage is published; the Helm chart beyond reading its templates.

### setup/llm-backends.md
- **Read:** provider names and defaults, how `base_url` and `base_url_override` are used by chat and by
  extraction (both build an `openai` client), what `api_key_env` does for each, the context clamp in
  ADR-013.
- **External:** Ollama listens on `127.0.0.1` by default; `OLLAMA_HOST`; the `ollama` commands.
- **Not checked:** none of it was run: not the Ollama steps, not a llama.cpp backend, not an OpenAI-compatible
  endpoint end to end.

### setup/deployment-models.md
- **Run:** the zone table, by calling `classify_zone` with each address class.
- **Read:** what the middleware does in each zone and mode, that `mode = "oidc"` is refused at load, the
  `trusted_proxies` default.
- **External:** browsers disable service workers on non-HTTPS origins other than `localhost`.
- **Not checked:** that a proxy must forward both ports (an inference); behavior behind a real container network.

### setup/README.md, setup/requirements.md
- **Read:** the four worker processes; which providers `[retrieval]` accepts.
- **Stated:** that embeddings run well on a CPU; that indexing and streams are long-running; the hardware table.
- **Not checked:** any timing or resource figure. There are none, and the docs say so.
- **Not checked:** that the browser client works on Windows and macOS, and what the desktop app's sync does
  (read from its own README, not run).

### using/features.md
- **Read:** the chat tool list, each tool's description and when it is offered (by parsing the definitions);
  what keyword search and both indexers read (Markdown files only); result caps; the `GET /status` keys;
  the review pipeline's steps; the duplicate cascade and what the maintenance endpoint deletes.
- **Run:** none of the above was executed except the validator.
- **Read (UI):** the "Chat instructions" label exists in the settings panel.
- **Not checked:** how well claim tagging works in practice; that the knowledge graph is built one section
  at a time (taken from the old docs and an ADR); that the semantic index keeps per-file modification times
  (a manifest file exists, its contents were not read); that indexing progress shows in the UI.

### using/streams.md
- **Read:** the whole run (`stream_runner.py`), the scheduler, every stream route, and the tests that cover
  them. The same behavior is specified in [Research streams](specs/research-streams.md).

### using/sources.md
- **Read and run:** star ratings, default request rates and key handling (`build_sources`), the validation
  criteria and the confidence formula; the validator was executed.
- **External:** what each API publishes as its own limit.

### using/zotero.md
- **Read:** the configuration fields, what makes Zotero available (credentials only), what a missing variable
  does, the routes, the import route.
- **External:** where to create a key (the URLs come from the messages `prismarium status` prints).
- **Not checked:** any real Zotero connection.

### README.md
- **Read:** the feature list against the code; the default access behavior (run).
- **Not checked:** the container command; "a CPU is enough" (stated).

## Developer documentation

- **architecture.md:** checked. Every file in the repository tree exists (the tree is partial; the 29 modules it
  omits are in `prismarium/README.md`); every method named in the flows exists; every documented route (test); the
  port table, worker names, indexer start delay, storage paths, search caps, the UI's runtime detection and
  reload polling, and the desktop shell's settings were read in the code. Not checked: ADR cross-references.
- **data-models.md:** its code examples were executed and print the documented values.
- **ontology.md:** every axiom and every mechanics row was checked against the code. Axioms 2, 4, 6, 7, 8, 10 and
  12 to 15 hold (read); axioms 1, 3, 5, 9 and 11 do not (see [suspected bugs](suspected-bugs.md)); axiom 16's
  machinery was read (claim parsing, validation, verification), but "every claim" depends on what the model writes
  and was not checked.
- **concepts/:** every page was read and checked. Field tables (test); named code (test); prose was corrected
  where the code disagreed. Not checked: the field descriptions of `claim.md` beyond what its prose states; the
  media-rendering and per-chat-model-override notes in `chat.md`; the dedup behavior in `zotero-item.md` beyond the
  relevance endpoint, which was read and matches.
- **specs/ (all of them):** each spec names the commit it was read against and, row by row in its Acceptance
  table, which requirement is covered by a named test and which is not. Every claim in a spec was read in the code
  it describes; behavior that was only read, not run, is not marked as run. These were also **run**: the stream run
  (`research-streams`), the knowledge-graph re-extraction behavior (`knowledge-graph-indexer`), and the legacy chat
  transcript conversion. **Not checked:**
  `knowledge-graph-indexer` covers the query and cache methods only in outline (`kg_queries.py`); `sync` was checked
  on the server side only (the desktop client's side was not read); no spec was checked against a running model,
  Zotero, ChromaDB or a container.
- **specs/chat.md** and **specs/chat-session-graph.md:** the node, edge and field tables, the claim pipeline, the
  schema versions and `RECALL`'s constants were compared with the code and corrected where they disagreed (the
  `paraphrase` relation, the faithfulness check, the tools that exist, `THINK`, the status of the Toulmin fields).
  **Not checked:** the UI behavior they describe, which has no tests and was read only for the points named in
  `chat.md` R22 and R23.
- **adr/** are unchanged records. **research/** are dated measurements.
- **CONTRIBUTING.md:** the branch rules (read from the repository ruleset `main-protect`, not only the older
  branch-protection API, which omits signed commits and linear history), the labels and the discussions setting
  were checked through the GitHub API; the workflow list, the PR-template location and the lint configuration through the
  repository. The statements that did not match were corrected, and the Discussions channel was restored after
  Discussions was enabled. The workflow text is otherwise guidance.
- **GOVERNANCE.md:** the repository list, the review process and the communication channels were corrected.
  The rest is policy, not fact, and is **not checked**: it describes roles and processes that do not exist yet
  (subject matter experts, an RFC process where decisions are recorded as ADRs, beta and release-candidate
  phases, a six-month support window for the previous major version, monthly, quarterly and annual
  communications). The version is `0.4.1` in `VERSION`.
- **SECURITY.md:** a "Current state" section was added from verified facts: no encryption code exists, the
  servers use no TLS options, there is no Dependabot configuration, and the repository settings (read through
  the GitHub API) show private vulnerability reporting disabled, Dependabot security updates disabled, and
  secret scanning and push protection enabled. The remaining sections are goals, **not checked**, and say so.
  Private vulnerability reporting has since been enabled and is now the only reporting channel: the placeholder
  email addresses and the PGP-on-request line were removed, because the project publishes no email address.
- **wiki/community.md:** every state in its tables was read through the GitHub API after the settings were
  applied (Discussions with its six categories, private vulnerability reporting, topics, the Wiki tab off,
  secret scanning and push protection on (they were switched off by the move to the organization and enabled again), Dependabot security updates off, no Pages site).
