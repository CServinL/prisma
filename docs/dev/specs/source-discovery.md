# Source discovery and validation

- **Status:** implemented
- **Verified against code:** `main` at `d16891d`; read `agents/search_agent.py`, `integrations/sources/base.py` and
  `__init__.py`, `storage/models/source_quality.py` and `services/rate_limiter.py`; the individual source modules
  were not read beyond their tests. Checked against `tests/unit/agents/test_search_agent.py`,
  `tests/unit/integrations/sources/` and `tests/unit/services/test_rate_limiter.py`.

## Goal

Find candidate papers and books in several external academic sources through one interface, keep what looks like
real academic content, rank it by how much the source can be trusted, and remove the same work found twice, without
exceeding any source's published request limits.

## Requirements

**Sources**

- **R1.** A source is one module that implements `search(query, limit, published_after)` and `probe(timeout)`. The
  six built-in sources are `arxiv`, `semanticscholar`, `pubmed`, `ieee_xplore`, `openlibrary` and `googlebooks`. Each
  has a name that matches its entry in the source registry and in the configuration's valid source names, and a
  star rating from 1 to 5 in the registry.
- **R2.** A source's `search` returns at most `limit` items, and never raises on a network or parse failure: it logs
  and returns nothing. `probe` never raises and by default says the source is reachable.
- **R3.** Each source makes every request through its own rate limiter: a token bucket refilled at its configured
  rate with a burst of one, and an optional hard daily cap counted by UTC day. When the limiter denies a request
  because the wait would be too long or the daily cap is spent, the source logs a warning and returns nothing
  instead of waiting. A source's rate and key can be overridden with `search.source_overrides`; a key is read from
  the environment variable the override names, and `pubmed` runs at 10 requests per second with a key and 3 without.
- **R4.** A request limit of 0 or less is a configuration error.

**Searching**

- **R5.** `SearchAgent.search(query, sources, limit, published_after)` searches the named sources, or
  `search.sources` when none are named. With `search.prefer_high_quality` the sources are searched best-rated first.
  A source name that is not built in is skipped with a log line, and `zotero` is accepted and not searched.
- **R6.** `preflight(sources, timeout)` returns the requested sources whose `probe` says they answer, leaving out
  an unknown source, a source that does not answer in time or is over its quota, and a source whose probe raises.
- **R7.** Papers pass the validation in R8 and R9 when `search.require_academic_validation` is on; books are never
  validated. Each source's papers are scored with that source's own star rating.
- **R8.** A paper is rejected unless it has a title of at least 10 characters, at least one author, a venue, an
  abstract of at least 50 characters, and none of the words `blog post`, `social media`, `news article`,
  `advertisement`, `spam`, `duplicate`, `test document` or `placeholder` anywhere in its title, abstract or venue.
  Publication-year limits (1990 to 2030) exist in the criteria, but no caller passes a year, so they never apply.
- **R9.** A paper that passes is also rejected when its confidence is below `search.min_confidence_score`
  (default 0.5). Confidence is the share of 1.0 earned from the source's stars (0.06 each, up to 0.30), a long
  enough title (0.15), an author (0.15), a venue (0.10), venue words such as `journal`, `conference` or
  `proceedings` (0.05 each, up to 0.20), and a long enough abstract (0.10).
- **R10.** Across all sources, papers are de-duplicated in this order of signals: the same `arxiv_id`, the same DOI
  (case-insensitive), the same normalized title, or at least five word-stems in common with a paper already kept.
  The first paper seen is kept. Books are de-duplicated separately.
- **R11.** The result holds at most `limit` papers and at most `limit` books in total, not per source, and reports
  `total_found` before that cut, the sources searched, and the query. The per-source figures (quality, found,
  rejected) are printed, not returned.
- **R12.** `published_after`, when given, is passed to each source so a repeated search does not fetch papers older
  than the last run.

## Non-goals

Searching Zotero or the vault, full-text retrieval, ranking by citations, and choosing sources automatically from
the topic.

## Interfaces

- Python: `SearchAgent.search`, `SearchAgent.preflight`, `SearchAgent.available_sources`, `build_sources`,
  `validate_academic_content`, `get_academic_confidence_score`, `RateLimiter`.
- Configuration: `[search]` (`sources`, `default_limit`, `min_confidence_score`, `prefer_high_quality`,
  `require_academic_validation`, `source_overrides`). See [Sources](../../wiki/using/sources.md).
- Used by [Literature review](literature-review.md) and [Research streams](research-streams.md).

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_every_built_source_name_matches_its_registry_key`, `test_every_built_source_has_real_quality_metadata`, `test_every_built_source_name_is_config_valid` |
| R2 | `test_search_returns_empty_on_http_error` and its counterparts in each source's test file; `probe` is **untested** |
| R3 | `test_smooths_to_configured_rate`, `test_timeout_denies_when_bucket_empty`, `test_daily_cap_denies_immediately_without_waiting`, `test_daily_cap_not_double_consumed_by_retry_loop`, `test_thread_safe_under_concurrent_callers`, `test_rate_limiter_denial_skips_the_call`; the override and key handling are **untested** |
| R4 | `test_rejects_non_positive_rate` |
| R5 | `test_search_success`, `test_search_unsupported_source`; the quality ordering is **untested** |
| R6 | **untested** |
| R7, R8, R9 | **untested**: nothing tests `validate_academic_content` or `get_academic_confidence_score` |
| R10 | `test_deduplicate_papers`; only part of the order is covered |
| R11, R12 | **untested** |

## Known gaps

- The validator rejects a paper whose title or abstract merely contains `spam` or `duplicate`; see
  [suspected bugs](../suspected-bugs.md#the-academic-validator-rejects-legitimate-papers-on-keyword-substrings).
- The docstring of `SearchAgent.search` says `limit` is per source; the final cut is overall (R11).

## Related

[Sources](../../wiki/using/sources.md), [Research streams](research-streams.md), [Literature review](literature-review.md),
[Source](../concepts/source.md), [Paper metadata](../concepts/paper-metadata.md).
