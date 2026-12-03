# Configuration

Prismarium reads one TOML file. Every setting has a default, so only the sections you want to change
need to be present.

## Where the file is read from

The first of these that exists is used:

1. the path in the `PRISMARIUM_CONFIG` environment variable
2. `~/.config/prismarium/config.toml`
3. `./config.toml`
4. `./prismarium-config.toml`

With no file, all defaults apply. Start from the example:

```bash
mkdir -p ~/.config/prismarium
cp config.example.toml ~/.config/prismarium/config.toml
```

> **A file that fails to parse or validate is not applied.** Prismarium logs the error and starts
> with the defaults for *every* section, so a typo in one value silently resets all of them.
> After editing, run `prismarium status` and check the server log.

Changes take effect on restart. For some sections `prismarium reload-config` applies them to a
running server — see the [CLI reference](cli.md).

## Secrets

Keys and credentials are not stored in the file by default. Options named `*_env` take the name
of an environment variable to read, and that variable takes priority over the literal setting.
If a named variable is not set, the Zotero client is left unconfigured and a warning is logged; chat,
`[llm]` and the source overrides raise an error when they first need the key.

## Reference

Values shown are the defaults unless a comment says otherwise.

```toml
vault_root = ""                  # empty = ~/prismarium-vault

[sources.zotero]
enabled = false                  # not consulted by the server; credentials decide
api_key = ""                     # or api_key_env = "ZOTERO_API_KEY"
library_id = ""                  # or library_id_env = "ZOTERO_LIBRARY_ID"
library_type = "user"            # "user" | "group"
default_collections = []         # empty = all collections
include_notes = false
include_attachments = false

[search]
default_limit = 10               # 1–1000
sources = ["semanticscholar", "arxiv"]
                                 # valid: arxiv, semanticscholar, openlibrary, googlebooks,
                                 #        pubmed, ieee_xplore (and "zotero", which is not a
                                 #        discovery source)
min_confidence_score = 0.5       # 0.0–1.0
prefer_high_quality = true
require_academic_validation = true

# Optional per-source rate limit and key. Every source works without it.
# [search.source_overrides.pubmed]
# requests_per_second = 10       # > 0
# daily_cap = 1000               # >= 1
# api_key_env = "PUBMED_API_KEY"

[llm]                            # knowledge-graph extraction and analysis
provider = "ollama"              # "ollama" | "llama_cpp" | "openrouter"
model = "qwen2.5:7b-32k"
host = "localhost:11434"         # ollama / llama_cpp; ignored for openrouter
max_concurrent_inferences = 1    # 1–16
# api_key_env = "OPENROUTER_API_KEY"   # required for openrouter
# base_url_override = ""         # replaces the URL derived from provider/host
# context_window = 128000        # openrouter only; local providers report it live
# pool = "openrouter"            # compute pool to lease from; set it for openrouter

[chat]
provider = "ollama"              # "ollama" | "llama_cpp" | "openrouter"
model = "qwen2.5:7b-32k"
pool = "local-ollama"            # must match a [[compute_pools]] name
context_window = 32768           # the backend's real usable context
max_tokens = 2000                # cap on generated tokens per reply
has_native_reasoning = true      # false advertises the THINK: tool to weaker local models
# base_url = ""                  # replaces the URL derived from provider;
                                 # local providers otherwise use [llm].host
# api_key_env = ""

[retrieval]                      # embeddings for semantic search
provider = "ollama"              # "ollama" | "llama_cpp" (local backends only)
embedding_model = "nomic-embed-text"
ollama_base_url = "http://localhost:11434"   # used for either provider
chroma_port = 8767

[kg]
index_extensions = []              # empty = [".md"]
token_budget = 1000              # per-section chunk size sent to the LLM
extraction_concurrency = 3
max_entities = 15                # per chunk
max_relationships = 20           # per chunk
max_output_fraction = 0.25       # share of the context window reserved for output

[output]
directory = "./outputs"        # where POST /review writes its report; Prismarium does not create it
# format is accepted ("markdown" | "json" | "yaml" | "txt") but unused: reports are always Markdown

[analysis]
summary_length = "medium"        # "short" | "medium" | "long" | "detailed"
nltk_dedup_sensitivity = "medium"
                                 # stem-overlap thresholds for dedup levels 4–5:
                                 # low: certain 13 / ambiguous 10
                                 # medium: 10 / 7
                                 # high: 7 / 5

[server]
trusted_proxies = ["127.0.0.1", "::1"]   # peers allowed to set X-Forwarded-For
# host and port exist here but have no effect: the --host and --port options of
# `prismarium serve` decide where Prismarium listens.

[server.auth]
mode = "none"                    # "none" | "password"; "oidc" is reserved, not implemented
password_hash = ""               # from `prismarium auth hash-password`
session_ttl_hours = 720
```

Which requests need a password depends on where they come from; see
[Deployment models](../setup/deployment-models.md).

## Compute pools

Compute pools limit how many LLM and embedding calls run at once, so background work such as
indexing cannot starve an interactive chat. They are read by the supervisor, not validated with
the sections above. With no `[[compute_pools]]`, a single pool named `default` runs one call at
a time.

```toml
[[compute_pools]]
name = "local-ollama"
type = "gpu"                     # "gpu": models share a VRAM budget | "cloud": no local limit
provider = "ollama"              # "ollama" | "llama_cpp"
max_concurrent = 3               # default per model
vram_budget_mb = 14000           # total VRAM this pool may commit; omit for one model at a time

[[compute_pools.models]]
name = "qwen2.5:7b-32k"          # only name is required
max_concurrent = 4
background_max_concurrent = 3    # keeps one slot free for interactive calls
vram_mb = 7500                   # estimate used until the model has been seen loaded

[[compute_pools]]
name = "openrouter"
type = "cloud"
provider = "openrouter"
max_concurrent = 8
```

Declare one `gpu` pool per GPU. A pool that lists no `models` is a fallback for any model no
other pool claims. A `[[compute_pools]]` block that fails to parse is ignored and the default
pool is used instead — the server logs a warning.

## Example: no GPU, cloud chat, local embeddings

Chat and knowledge-graph extraction go to a cloud provider; only the embeddings run locally,
which a CPU can do.

```toml
[llm]
provider = "openrouter"
model = "openai/gpt-4o-mini"
api_key_env = "OPENROUTER_API_KEY"
context_window = 128000
pool = "openrouter"

[chat]
provider = "openrouter"
model = "openai/gpt-4o-mini"
pool = "openrouter"
api_key_env = "OPENROUTER_API_KEY"

[retrieval]
provider = "ollama"
embedding_model = "nomic-embed-text"
ollama_base_url = "http://localhost:11434"

[[compute_pools]]
name = "openrouter"
type = "cloud"
provider = "openrouter"
max_concurrent = 4

[[compute_pools]]
name = "local-embeddings"
provider = "ollama"
max_concurrent = 2

[[compute_pools.models]]
name = "nomic-embed-text"
```

## Example: include books in discovery

```toml
[search]
sources = ["semanticscholar", "arxiv", "openlibrary", "googlebooks"]
```
