# LLM backends

Prismarium bundles no LLM. You configure one or more backends, and each kind of work — knowledge
graph extraction and analysis (`[llm]`), chat (`[chat]`), embeddings (`[retrieval]`) — can use a
different one. Which backends each section accepts is in the
[configuration reference](../reference/configuration.md); what each needs in hardware is in
[Requirements](requirements.md).

Inside a container, `localhost` is the container itself. A backend running on the host or on
another machine has to be addressed by an address the container can reach.

## Ollama

Pull the embedding model and a chat model:

```bash
ollama pull nomic-embed-text
ollama pull qwen2.5:7b
```

The defaults in the configuration name the model `qwen2.5:7b-32k`, which is not in the Ollama
registry: it is `qwen2.5:7b` with its context window set to 32768. Create it once:

```bash
printf 'FROM qwen2.5:7b\nPARAMETER num_ctx 32768\n' > Modelfile
ollama create qwen2.5:7b-32k -f Modelfile
```

32768 is the largest context Qwen2.5-7B supports; Ollama silently clamps larger values (see
[ADR-013](../../dev/adr/ADR-013-native-knowledge-graph.md)). If you prefer another model, set
`model` in the config to its tag, and `context_window` under `[chat]` to the context your backend
really provides.

By default Ollama listens on `127.0.0.1:11434`, which a container usually cannot reach. Set
`OLLAMA_HOST` for the Ollama server to an address the container can reach, or run Ollama on
another machine, and point `llm.host` (chat uses it too, unless `chat.base_url` is set) and
`retrieval.ollama_base_url` at it.

## llama.cpp

Run `llama-server` (or a `llama-swap` instance in front of it) and set `provider = "llama_cpp"`
in the sections that use it, with `host` or `ollama_base_url` pointing at it. A compute pool for
it takes `provider = "llama_cpp"`. Unlike Ollama, `llama-swap` has no endpoint that reports which
models are loaded, so Prismarium tracks pool usage from its own leases instead.

## Cloud providers

OpenRouter is supported for `[llm]` and `[chat]`: set `provider = "openrouter"`, a `model`, and
`api_key_env` naming the environment variable that holds the key. For `[llm]` with OpenRouter
also set `context_window`, because there is no local endpoint to ask, and give it its own compute
pool so cloud calls are not counted against local hardware. A complete example is in the
[configuration reference](../reference/configuration.md).

Chat and extraction talk to their backend with the `openai` client, so any OpenAI-compatible
endpoint can be used by setting `chat.base_url` or `llm.base_url_override` to its complete base
URL, the one the client expects, ending in `/v1`. `[llm]`
only sends the key from `api_key_env` when `provider = "openrouter"`, so use that value for a
cloud endpoint there. `provider = "anthropic"` is accepted by the config but has no
implementation.

Embeddings cannot use a cloud provider: `[retrieval]` accepts only `ollama` and `llama_cpp`, so a
deployment with no GPU still needs a local CPU-capable embedding backend.
