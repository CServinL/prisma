# Adding a search source

Sources are independent modules under `prismarium/integrations/sources/`. Each implements the
`Source` interface in `base.py` and owns its own rate limiter, so `SearchAgent` does not change
when a source is added.

1. Create `prismarium/integrations/sources/<name>.py` with a class that implements `Source`:
   `search()` is required and `probe()` is optional. Use a `RateLimiter` set to the API's real
   published limit.
2. Register it in `build_sources()` in `prismarium/integrations/sources/__init__.py`.
3. Add its name to `SOURCE_NAMES` in the same file. `SearchConfig` validates `search.sources`
   against that set.
4. Add a `SourceMetadata` entry under the same key in `SOURCE_REGISTRY` in
   `prismarium/storage/models/source_quality.py`. A missing entry falls back to the lowest quality
   tier instead of raising.
5. Add a test next to the others in `tests/unit/integrations/sources/`.

`tests/unit/integrations/sources/test_registry.py` checks that every built source's name matches
its registry key, has real quality metadata, and is valid in the config.
