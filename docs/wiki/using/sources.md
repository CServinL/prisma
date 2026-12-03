# Sources

Prismarium searches several academic sources for a stream or a literature review. Each source is
rated from one to five stars by how reliable and well structured its API is. With
`search.prefer_high_quality = true` (the default), higher-rated sources are searched first.

Which sources are used is the `search.sources` list in the config. The default is
`["semanticscholar", "arxiv"]`; see the [configuration reference](../reference/configuration.md).

## Source registry

| Source | Stars | Content | Default request rate | Notes |
|---|---|---|---|---|
| `semanticscholar` | ⭐⭐⭐⭐⭐ | papers, citations, authors | 1 per second | Works without a key |
| `arxiv` | ⭐⭐⭐⭐⭐ | preprints | 1 per 3 seconds | Free |
| `pubmed` | ⭐⭐⭐⭐⭐ | biomedical papers | 3 per second; 10 with an NCBI API key | The key is free |
| `openlibrary` | ⭐⭐⭐⭐ | academic books | 3 per second | |
| `googlebooks` | ⭐⭐⭐⭐ | books and monographs | 0.5 per second; daily cap of 10,000 when a key is set | |
| `ieee_xplore` | ⭐⭐⭐⭐ | engineering and CS papers, conference papers, standards | 0.5 per second | **Needs your own API key** on every request. IEEE publishes no rate limit, so this default is a guess and has not been verified against a real key. |
| `zotero` | ⭐⭐⭐ | your own library | none | Not a discovery source: it is the bookmark layer, used for deduplication and stream discovery |

Every source enforces its own rate limit with a token bucket. Override the rate limit, the daily
cap or the API key for one source in the config, without touching code:

```toml
[search.source_overrides.pubmed]
api_key_env = "PUBMED_API_KEY"
```

## Academic validation

When `search.require_academic_validation` is true (the default), SearchAgent validates papers;
books bypass both validation and confidence scoring. Setting the flag to false bypasses both
checks for papers too. The confidence section below applies only to papers that pass enabled
academic validation.

The criteria below are fixed validator defaults, not configurable settings. Searches do not pass
a publication year to the validator, so the listed year bounds are not enforced in searches.

| Criterion | Value |
|---|---|
| Title | present, at least 10 characters |
| Authors | at least 1 |
| Venue, journal or publisher | at least one present |
| Abstract | at least 50 characters |
| Publication year | between 1990 and 2030, when a year is given |
| Excluded words | `blog post`, `social media`, `news article`, `advertisement`, `spam`, `duplicate`, `test document`, `placeholder` — found anywhere in the title, abstract, venue or publisher |

The excluded-word check is a plain substring match, so a paper about spam detection or
duplicate detection is rejected; see [suspected bugs](../../dev/suspected-bugs.md).

### Confidence score

Each result also gets a score from 0.0 to 1.0:

- **Source quality, 30%.** The source's star rating.
- **Required fields, 40%.** A long enough title, enough authors, and a venue or publisher.
- **Academic indicators, 30%.** Journal, conference or proceedings wording in the venue or
  publisher, and a long enough abstract.

Results below `search.min_confidence_score` (default `0.5`) are discarded.

## Duplicates

A paper found by several sources is kept once. Against Zotero, duplicates are found by the
cascade in [Features](features.md#duplicate-detection).

To add a source, see [Adding a source](../../dev/adding-a-source.md).
