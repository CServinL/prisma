# Suspected bugs

Places where the code and the documentation disagree and the code is the likely culprit, found
while fact-checking the docs. The docs describe the intended behavior; each entry here is a
candidate fix on the code side. Verification states which checks were done: **read** means
the code was read, **run** means the behavior was reproduced.

## prismarium status probes Ollama regardless of provider

- **Where:** `prismarium/cli/prismarium_cli.py` — the "LLM" check in `status`.
- **Behavior:** always requests `http://{llm.host}/api/tags` (Ollama's API) and marks the
  whole run failed (`exit 1`) when it does not answer.
- **Expected:** the check follows `llm.provider`. With `openrouter` the `host` setting is
  ignored (see `LLMConfig`), so a correct cloud setup would report an Ollama failure. With
  `llama_cpp` the `/api/tags` endpoint does not exist. `[chat]` and `[retrieval]` backends are
  not checked at all.
- **Verification:** read.
- **Related:** the same function carries WSL-specific hints, a platform that is no longer
  supported.

## An invalid config file silently resets every setting

- **Where:** `prismarium/utils/config.py` — `ConfigLoader._load_config`.
- **Behavior:** a TOML syntax error, or any field failing validation, logs an error and
  returns `PrismariumConfig()` — the defaults for *all* sections, not just the bad one.
- **Expected:** fail loudly at startup. Other config paths already do this (`resolve_api_key`
  raises when a named environment variable is missing).
- **Impact:** a typo in one value turns a cloud-only deployment into one that looks for Ollama
  on localhost, with only a log line as evidence.
- **Verification:** read.

## A malformed `[[compute_pools]]` is silently replaced by the default pool

- **Where:** `prismarium/server/supervisor.py` — `_load_compute_pools`.
- **Behavior:** any exception while parsing falls back to a single pool named `default`
  (concurrency 1) and logs a warning.
- **Expected:** same as above; concurrency limits are what keeps background work from starving
  interactive chat.
- **Verification:** read.

## Configuration that nothing reads

- **`[logging]`** (`level`, `file`): no code consumes these settings. The server's log is
  written to `~/.local/share/prismarium/logs/server.log` regardless.
- **`output.format`**: validated (`markdown`, `json`, `yaml`, `txt`) and never read; reports are always Markdown.
  (`output.directory` is used, by `POST /review`.)
- **`sources.zotero.library_path` and `data_directory`:** defined on `ZoteroConfig`, never
  used; local Zotero Desktop integration was removed.
- **Verification:** read (searched the package for consumers).
- **Decision needed:** remove the fields, or wire them up.

## Stale comment about a `--config` flag

- **Where:** `prismarium/utils/config.py` — `ConfigLoader.__init__` mentions "the CLI's --config
  flag".
- **Behavior:** no CLI command has such an option; the path is chosen with `PRISMARIUM_CONFIG`.
- **Verification:** read, and `--help` of every command.

## `chat.provider = "anthropic"` is accepted but not implemented

- **Where:** `prismarium/utils/config.py` — `ChatConfig` validator; `prismarium/services/chat_llm.py`.
- **Behavior:** the validator accepts `"anthropic"`, but the module docstring says Anthropic
  "would need its own adapter when that backend is actually built", and without `chat.base_url`
  `_resolve_base_url` raises `no default base_url for provider 'anthropic'`.
- **Expected:** reject the value at load time, or build the adapter.
- **Verification:** read.

## `[llm]` ignores `api_key_env` unless the provider is `openrouter`

- **Where:** `prismarium/utils/config.py` — `LLMConfig.resolve_api_key`.
- **Behavior:** for `ollama` and `llama_cpp` the key is a placeholder and `api_key_env` is not
  looked at, so a keyed OpenAI-compatible endpoint other than OpenRouter only works by setting
  `provider = "openrouter"` together with `base_url_override`.
- **Expected:** a provider name for generic OpenAI-compatible endpoints, or `api_key_env`
  honoured for every provider (`ChatConfig` already does this).
- **Verification:** read.

## The academic validator rejects legitimate papers on keyword substrings

- **Where:** `prismarium/storage/models/source_quality.py` — `validate_academic_content`,
  `AcademicValidationCriteria.exclude_keywords`.
- **Behavior:** rejects a paper when any of `spam`, `duplicate`, `blog post`, `news article`,
  `advertisement`, `social media`, `test document`, `placeholder` appears anywhere in the title,
  abstract, venue or publisher.
- **Reproduced:** with a valid author, venue and abstract, "Transformer-based spam detection in
  email" and "Near-duplicate detection for scientific papers" both come back
  `valid=False` ("Contains non-academic keyword"). Papers about spam or duplicate detection are
  dropped before the relevance check.
- **Expected:** match against venue/publisher metadata, or whole phrases, not substrings of
  titles and abstracts.
- **Verification:** run.
- **Also:** the criteria are code defaults only — no config section exposes them.

## `POST /maintenance/deduplicate` fails without an explicit `sensitivity`

- **Where:** `prismarium/server/app.py` — `deduplicate_library`.
- **Behavior:** when `sensitivity` is omitted (the default) the handler calls
  `ConfigLoader().load()`, and `ConfigLoader` has no `load` method.
- **Expected:** `ConfigLoader().config.analysis.nltk_dedup_sensitivity`. The tests call
  `_run_deduplicate` directly with a sensitivity, so the route's default path is untested.
- **Verification:** read, and confirmed the attribute is missing (`hasattr` is `False`). The
  endpoint itself was not called.
- **Also:** `dry_run` defaults to `false`, so a call with no parameters deletes duplicates from
  the Zotero library. A safe default would be `true`.

## The offline write queue is never filled and never flushed at startup

- **Where:** `prismarium/storage/pending_queue.py`.
- **Behavior:** `PendingWriteQueue.enqueue()` is called only by tests. Nothing in the product
  queues a write, and the only flush is the manual `POST /zotero/sync-pending`. The module
  docstring still mentions flushing "on start or via `prismarium sync`", and that command no longer
  exists.
- **Impact:** every description of "writes are queued while offline and flushed on the next
  start" is untrue today.
- **Verification:** read; searched for every caller of `enqueue` and `flush`.

## A stream run with Zotero unreachable still advances the schedule

- **Where:** `prismarium/services/stream_runner.py`.
- **Behavior:** when Zotero is not available the run reports the error "papers found but not saved"
  and writes nothing; this is intended and covered by `test_zotero_offline_finds_but_does_not_save`.
  `next_update` is nevertheless set unconditionally at the end of the run, and `papers_found`
  still counts the search results.
- **Impact:** a weekly stream run during a Zotero outage finds papers, saves none, and waits
  another week before trying again; the papers are only found again if a later search returns
  them.
- **Expected:** leave `next_update` unchanged, or retry soon, when nothing could be saved.
- **Verification:** read.

## `ReviewRequest.zotero_only` is ignored

- **Where:** `prismarium/server/app.py` — `ReviewRequest`.
- **Behavior:** the field is declared and never read anywhere in the package.
- **Verification:** read; searched the package for every use of the name.

## Review auto-save and its configuration are unreachable

- **Where:** `prismarium/coordinator.py`.
- **Behavior:** it reads `sources.zotero.auto_save_papers`, `auto_save_collection` and
  `min_confidence_for_save`. None is a field of `ZoteroConfig`, which ignores unknown keys, so
  the values can never be set and the defaults apply. The code that tags saved items
  (`Prismarium-Discovery`, `Confidence-X.XX`, …) can therefore never run.
- **Verification:** read.

## The Chroma manifest is written outside `.vault-files/`

- **Where:** `prismarium/services/chroma_service.py` and `prismarium/server/supervisor.py`.
- **Behavior:** the ChromaDB server stores its data under `{vault_root}/.vault-files/chromadb`
  while `ChromaService` writes `manifest.json` and `embedding_model.json` to
  `{vault_root}/chromadb/`. `vault.py` states that internal state lives under `.vault-files/`.
- **Verification:** read.

## Ontology axioms the code does not follow

The ontology states these as always true. Each needs a decision: change the code, or change the
axiom.

- **Axiom 3, "Every `LiteratureReviewReport` becomes a `Note`."** `_run_review` writes the report
  to a file and renders it to HTML for the job result. Nothing creates a vault `Note` from it
  (the only `create_note` call in the review's neighborhood promotes a chat attachment).
  Verification: read.
- **Axiom 5, "Chats are grounded: only vault nodes as context, no external retrieval at chat
  time."** The `zotero_search` chat tool searches the user's whole Zotero library, "including
  items never imported into the vault". Verification: read.
- **Axiom 11, "Every `Source` has a `zotero_key`; sources enter the vault only via Zotero import."**
  `Source.zotero_key` is optional (`str | None`), and `POST /sources` plus the companion routes
  create and edit Sources by hand. Verification: read.
- **Axiom 9, "`slug` is stable: once assigned, a node's slug never changes, so all DSL links remain
  valid."** `POST /nodes/{slug}/rename` derives a new slug from the new title and renames the file. No code
  that rewrites links pointing at the old slug was found, so `[[old-slug]]` would render as broken.
  Verification: read (`vault.rename_node`, the route); links to a renamed node were not exercised.
- **Axiom 1, "Sources are immutable."** `PATCH /notes/{slug}/source` edits a Source's bibliographic fields
  in place (title, authors, tags, year, DOI, kind, journal, volume, issue, pages, publisher, URL, item type).
  Verification: read the request model; whether `PUT /notes/{slug}` also rewrites a Source's body was not checked.

## `sources.zotero.enabled` has no effect

- **Where:** `prismarium/utils/config.py` — `ZoteroConfig.enabled`, `ConfigLoader.has_zotero_credentials`.
- **Behavior:** only `has_zotero_credentials()` checks `enabled`, and nothing in the product calls it
  (only tests do). The server decides with `ZoteroClient.is_available()`, which looks at the API key and
  library ID alone, so `enabled = false` does not turn Zotero off. `prismarium status` prints the value, and
  the review auto-save in `coordinator.py` reads it behind a flag that cannot be set (see above).
- **Verification:** read; searched the package for every caller.

## A missing Zotero environment variable is swallowed at startup

- **Where:** `prismarium/server/app.py` — the Zotero client factory.
- **Behavior:** `ZoteroConfig.resolve_api_key()` raises when `api_key_env` names an unset variable, but
  the factory catches every exception, logs a warning and carries on with an unconfigured client. The
  fail-loud contract documented on `resolve_api_key` therefore does not reach the user.
- **Verification:** read.

## Two chat tool descriptions disagree with what the tools do

- **Where:** `prismarium/services/chat_tools.py`.
- **Behavior:** the `recall` description given to the model says it searches "THIS conversation's own
  history", but the handler also searches the most recently modified other chats at a discounted score.
  The `search_vault` description says it finds "notes/sources/chats", but the semantic index covers
  Markdown files only and chats are stored as `.sess`.
- **Verification:** read.

## The knowledge-graph process is reachable on every interface and has no access control

- **Where:** `prismarium/server/supervisor.py` (the `kg` worker) and `prismarium/server/kg_app.py`.
- **Behavior:** ChromaDB is started with `--host 127.0.0.1`, and the supervisor's control API binds
  `127.0.0.1`, but the knowledge-graph worker is started with `--host <the serve host>`. With the image's
  default `prismarium serve --host 0.0.0.0` it listens on all interfaces, and `kg_app.py` adds no
  authentication or zone check. `architecture.md` described it as "loopback only".
- **Impact:** harmless while the port is not published, as in the documented container command. Anything
  that publishes it, such as host networking, exposes the process without a password.
- **Verification:** read.

## A literature review fails at its last step when the output directory is missing

- **Where:** `prismarium/coordinator.py`, `prismarium/server/app.py` — `_run_review`.
- **Behavior:** the report path is `{output.directory}/literature_review_<topic>.md` (default `./outputs`,
  relative to the server's working directory). Nothing creates the directory, so the write raises after the
  search, relevance and analysis steps have already run, and the job ends in `error`. In the container the
  working directory is `/data`, which has no `outputs/`.
- **Verification:** read; the failure itself was not reproduced.

## Citekeys are not unique on import

- **Where:** `prismarium/services/vault.py` — `create_source_from_citekey`; `prismarium/services/renderer.py` — `_build_citekey_index`.
- **Behavior:** `create_source_from_citekey` enforces no citekey uniqueness (its docstring says so; the manual route
  uses the `_if_free` variant). Two imports with the same first author and year share a citekey, and the index
  maps a citekey to the last file the vault walk reaches, so `[[@citekey]]` silently points at one of them.
- **Verification:** read.
