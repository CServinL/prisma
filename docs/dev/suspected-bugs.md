# Suspected bugs

Places where the code and the documentation disagree and the code is the likely culprit, found
while fact-checking the docs. The docs describe the intended behavior; each entry here is a
candidate fix on the code side. Verification states which checks were done: **read** means
the code was read, **run** means the behavior was reproduced.

## prisma status probes Ollama regardless of provider

- **Where:** `prisma/cli/prisma_cli.py` — the "LLM" check in `status`.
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

- **Where:** `prisma/utils/config.py` — `ConfigLoader._load_config`.
- **Behavior:** a TOML syntax error, or any field failing validation, logs an error and
  returns `PrismaConfig()` — the defaults for *all* sections, not just the bad one.
- **Expected:** fail loudly at startup. Other config paths already do this (`resolve_api_key`
  raises when a named environment variable is missing).
- **Impact:** a typo in one value turns a cloud-only deployment into one that looks for Ollama
  on localhost, with only a log line as evidence.
- **Verification:** read.

## A malformed `[[compute_pools]]` is silently replaced by the default pool

- **Where:** `prisma/server/supervisor.py` — `_load_compute_pools`.
- **Behavior:** any exception while parsing falls back to a single pool named `default`
  (concurrency 1) and logs a warning.
- **Expected:** same as above; concurrency limits are what keeps background work from starving
  interactive chat.
- **Verification:** read.

## Configuration that nothing reads

- **`[logging]`** (`level`, `file`): no code consumes these settings. The server's log is
  written to `~/.local/share/prisma/logs/server.log` regardless.
- **`[output]`** (`directory`, `format`): only `prisma status` prints the directory.
  `coordinator.py` reads a different key, `output_file`, which is not part of any config model.
- **`sources.zotero.library_path` and `data_directory`:** defined on `ZoteroConfig`, never
  used; local Zotero Desktop integration was removed.
- **Verification:** read (searched the package for consumers).
- **Decision needed:** remove the fields, or wire them up.

## Stale comment about a `--config` flag

- **Where:** `prisma/utils/config.py` — `ConfigLoader.__init__` mentions "the CLI's --config
  flag".
- **Behavior:** no CLI command has such an option; the path is chosen with `PRISMA_CONFIG`.
- **Verification:** read, and `--help` of every command.

## `chat.provider = "anthropic"` is accepted but not implemented

- **Where:** `prisma/utils/config.py` — `ChatConfig` validator; `prisma/services/chat_llm.py`.
- **Behavior:** the validator accepts `"anthropic"`, but the module docstring says Anthropic
  "would need its own adapter when that backend is actually built", and without `chat.base_url`
  `_resolve_base_url` raises `no default base_url for provider 'anthropic'`.
- **Expected:** reject the value at load time, or build the adapter.
- **Verification:** read.

## `[llm]` ignores `api_key_env` unless the provider is `openrouter`

- **Where:** `prisma/utils/config.py` — `LLMConfig.resolve_api_key`.
- **Behavior:** for `ollama` and `llama_cpp` the key is a placeholder and `api_key_env` is not
  looked at, so a keyed OpenAI-compatible endpoint other than OpenRouter only works by setting
  `provider = "openrouter"` together with `base_url_override`.
- **Expected:** a provider name for generic OpenAI-compatible endpoints, or `api_key_env`
  honoured for every provider (`ChatConfig` already does this).
- **Verification:** read.

## The academic validator rejects legitimate papers on keyword substrings

- **Where:** `prisma/storage/models/source_quality.py` — `validate_academic_content`,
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

- **Where:** `prisma/server/app.py` — `deduplicate_library`.
- **Behavior:** when `sensitivity` is omitted (the default) the handler calls
  `ConfigLoader().load()`, and `ConfigLoader` has no `load` method.
- **Expected:** `ConfigLoader().config.analysis.nltk_dedup_sensitivity`. The tests call
  `_run_deduplicate` directly with a sensitivity, so the route's default path is untested.
- **Verification:** read, and confirmed the attribute is missing (`hasattr` is `False`). The
  endpoint itself was not called.
- **Also:** `dry_run` defaults to `false`, so a call with no parameters deletes duplicates from
  the Zotero library. A safe default would be `true`.

## The offline write queue is never filled and never flushed at startup

- **Where:** `prisma/storage/pending_queue.py`.
- **Behavior:** `PendingWriteQueue.enqueue()` is called only by tests. Nothing in the product
  queues a write, and the only flush is the manual `POST /zotero/sync-pending`. The module
  docstring still mentions flushing "on start or via `prisma sync`", and that command no longer
  exists.
- **Impact:** every description of "writes are queued while offline and flushed on the next
  start" is untrue today.
- **Verification:** read; searched for every caller of `enqueue` and `flush`.

## A stream run with Zotero unreachable still advances the schedule

- **Where:** `prisma/services/stream_runner.py`.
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

- **Where:** `prisma/server/app.py` — `ReviewRequest`.
- **Behavior:** the field is declared and never read anywhere in the package.
- **Verification:** read; searched the package for every use of the name.

## Review auto-save and its configuration are unreachable

- **Where:** `prisma/coordinator.py`.
- **Behavior:** it reads `sources.zotero.auto_save_papers`, `auto_save_collection` and
  `min_confidence_for_save`. None is a field of `ZoteroConfig`, which ignores unknown keys, so
  the values can never be set and the defaults apply. The code that tags saved items
  (`Prisma-Discovery`, `Confidence-X.XX`, …) can therefore never run.
- **Verification:** read.

## The Chroma manifest is written outside `.vault-files/`

- **Where:** `prisma/services/chroma_service.py` and `prisma/server/supervisor.py`.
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
- **Axiom 1, "Sources are immutable."** Routes that edit a Source exist (`PUT /{slug}`,
  `PATCH /{slug}/source`, `POST /{slug}/companion`); whether they change content or only
  metadata was not checked. Verification: route list only.
