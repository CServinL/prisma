# Duplicate detection

- **Status:** implemented
- **Verified against code:** `main` at `d16891d`; read `services/dedup.py` and the maintenance routes and
  `_run_deduplicate` in `server/app.py`, and checked against `tests/unit/services/test_dedup_logic.py` and
  `tests/unit/server/test_maintenance_routes.py`

## Goal

Recognize that two records describe the same paper, so a stream does not add one twice and a researcher can clean
duplicates out of their Zotero library. A wrong merge loses data, so every level that guesses is optional or
confirmed.

## Requirements

**Placing one incoming paper against known items** (used by [research streams](research-streams.md))

- **R1.** An index of the known items is built once, by DOI (lower-cased), by normalized title (lower-cased,
  trimmed) and by title word-stems.
- **R2.** An incoming paper is compared in this order and the first match wins: the same DOI; the same normalized
  title; when a Zotero client is given, Zotero's own lookup by DOI or title (a failure continues to the next level);
  at least the "certain" number of word-stems in common with a known item; at least the "ambiguous" number, which
  the language model decides.
- **R3.** The language model is asked, in one batch, whether the incoming paper is the same work as each ambiguous
  candidate. The first candidate it confirms is the match. When the call fails, the paper is treated as new.
- **R4.** The stem thresholds, as (certain, ambiguous), are `low` (13, 10), `medium` (10, 7) and `high` (7, 5). An
  unknown sensitivity is `medium`. A lower sensitivity needs more shared words and so finds fewer duplicates.

**Grouping a whole library**

- **R5.** `find_all_duplicates(items, max_level, sensitivity)` returns groups of two or more items. Levels run in
  order and stop at `max_level`: 1, the same DOI; 2, the same normalized title; 3, publication years within one of
  each other and at least one author with the same last name and first initial; 4, "certain" stem overlap; 5,
  "ambiguous" overlap confirmed by the language model. An item joins at most one group, taking the first level that
  matches.
- **R6.** At level 3, when either item has no year the year check is skipped and the authors alone decide; an item
  with no authors never matches.
- **R7.** A language-model failure at level 5 skips that item's candidates, not the whole run.

**The maintenance endpoint**

- **R8.** `POST /maintenance/deduplicate?dry_run=&max_level=&sensitivity=` is 503 when Zotero is not configured and
  422 for a sensitivity other than `low`, `medium` or `high`; `max_level` is 1 to 5, default 3. It returns 202 with a
  `job_id` and runs in the background. `GET /maintenance/deduplicate/{job_id}` returns the job's state; an unknown
  id, or the id of a review job, is 404.
- **R9.** In each group the item to keep is the one with an abstract, then a DOI, then the most authors, then the
  highest version. Every other item in the group is a duplicate.
- **R10.** With `dry_run=true` nothing is deleted and the job lists each item it would delete with the item it would
  keep. Otherwise each duplicate is deleted from Zotero; a delete that returns false or raises is recorded in
  `errors` and not counted in `items_deleted`.
- **R11.** A job reports `status` (`running`, `done`, `error`), `duplicates_found`, `items_deleted`,
  `would_delete`, `errors`, and the `dry_run`, `max_level` and `sensitivity` it ran with.

## Non-goals

Merging the fields of duplicates, undoing a deletion, and finding duplicates between the vault and Zotero.

## Interfaces

- Python: `build_index`, `find_duplicate`, `find_all_duplicates`.
- Routes: `POST /maintenance/deduplicate`, `GET /maintenance/deduplicate/{job_id}`.
- Configuration: `analysis.nltk_dedup_sensitivity`.

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_build_index_populates_all_structures` |
| R2 | `test_find_duplicate_doi_match`, `_title_match`, `_no_match`, `_zotero_search_match`, `_zotero_search_exception_continues_to_nltk`, `_stem_certain_match` |
| R3 | `test_find_duplicate_stem_ambiguous_llm_confirms_match`, `_llm_rejects_match`, `test_find_duplicate_llm_exception_treated_as_new` |
| R4 | `test_stem_thresholds_known_values`, `test_stem_thresholds_unknown_falls_back_to_medium` |
| R5 | `test_find_all_duplicates_doi_group`, `_title_group`, `_year_author_match`, `_stem_certain_group`, `_max_level_1_skips_title`, `_max_level_3_skips_stem_matching`, `_max_level_4_skips_llm_entirely`, `_empty_input` |
| R6 | `test_find_all_duplicates_year_mismatch_no_group`, `test_authors_match_*` |
| R7 | `test_find_all_duplicates_llm_exception_skips_group_not_whole_run` |
| R8 | `test_unknown_job_id_returns_404`, `test_review_job_id_returns_404_not_500`, `test_real_dedup_job_returns_its_state`; the 503, the 422 and the default `sensitivity` path are **untested** |
| R9 | **untested** |
| R10 | `test_run_deduplicate_does_not_count_failed_deletes_as_successful`; the dry run is **untested** |
| R11 | `test_real_dedup_job_returns_its_state` |

## Known gaps

- Calling the endpoint without `sensitivity` fails, because the handler calls a configuration method that does not
  exist, and `dry_run` defaults to `false`, so a bare call deletes; see
  [suspected bugs](../suspected-bugs.md#post-maintenancededuplicate-fails-without-an-explicit-sensitivity).
- A paper found by a stream and a paper found by a review are de-duplicated by different code: a review compares only
  exact titles in Zotero (see [Literature review](literature-review.md)) and does not use this module.

## Related

[Research streams](research-streams.md), [Zotero item](../concepts/zotero-item.md),
[Source discovery](source-discovery.md).
