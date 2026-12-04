# Literature review

- **Status:** implemented
- **Verified against code:** `main` at `d16891d`; read `coordinator.py`, the `/review` routes and `_run_review` in
  `server/app.py`, `agents/report_agent.py`, and `assess_relevance` and `analyze` in `agents/analysis_agent.py`,
  and checked against `tests/unit/core/coordinator/` and `tests/unit/server/test_review_route.py`

## Goal

Given a topic, search the academic sources, keep the papers that are about it, summarize them, and produce one
Markdown report the researcher can read and keep. A review is a one-off job; the standing equivalent is a
[research stream](research-streams.md).

## Requirements

**Job**

- **R1.** `POST /review` with `{topic, sources?, limit?, include_authors?}` returns 202 with a `job_id` and status
  `pending`, and runs the review in the background. `GET /review/{job_id}` returns the status (`pending`,
  `running`, `done`, `error`), `papers_analyzed`, `authors_found`, `output_file`, `content_html` and `errors`; an
  unknown job is 404. Jobs are kept in memory and are lost on restart.
- **R2.** `sources` and `limit` default to `search.sources` and `search.default_limit`. The report is written to
  `<output.directory>/literature_review_<topic>.md`, the topic with spaces and slashes replaced by `_`.
- **R3.** When the review succeeds, the report is also rendered to HTML in `content_html`. A failure to render is
  logged and leaves `content_html` empty; the job is still `done`.

**Pipeline**

- **R4.** When any requested source is an internet source and the machine is offline, the review stops at once with
  the error `Offline — selected sources require internet access`. A review over local sources only (Zotero) does not.
- **R5.** The sources are searched with the topic and the limit. No papers is a failure with `No papers found for
  the given query`.
- **R6.** Each paper's title and abstract are judged against the topic by the language model, which answers one of
  `HIGHLY_RELEVANT`, `RELEVANT`, `SOMEWHAT_RELEVANT` or `NOT_RELEVANT`. The first three keep the paper. When no
  paper is kept the review fails with `No relevant papers found for topic '<topic>' after relevance assessment`.
- **R7.** A judgement that cannot be obtained (the model gives no answer, or its answer cannot be parsed) discards
  the paper. A judgement that raises an error keeps it.
- **R8.** When Zotero auto-saving is switched on, each kept paper whose title (case-insensitively) equals the title
  of a result of a Zotero search for it is counted as existing and left out. A failed check treats every paper as
  new and adds a warning.
- **R9.** The remaining papers are summarized: the model's summary when it gives one, the abstract otherwise.
- **R10.** When Zotero auto-saving is switched on, new papers at or above the confidence threshold are saved to a
  collection named after the topic. A failure adds a warning, and the papers are reported as unsaved.
- **R11.** The report is Markdown: a title, an executive summary, the methodology (query, sources, number of papers,
  date, time per paper), one section per paper (authors, summary, key findings, methodology, a Connected Papers
  link, the analysis confidence), the top five authors, an analysis summary, and a bibliography. With
  `include_authors` a per-author research directory is appended.
- **R12.** The job's result is `done` with the counts when the report was written, and `error` with the messages
  otherwise. An exception anywhere in the pipeline is caught and becomes an `error`.

## Non-goals

Searching the vault (that is [Search](search.md)), keeping the papers in the vault, and re-running on a schedule.

## Interfaces

- Routes: `POST /review`, `GET /review/{job_id}`; the CLI has no review command.
- Configuration: `search.sources`, `search.default_limit`, `output.directory`, the language-model settings,
  `[sources.zotero]`.
- Related components: `SearchAgent`, `AnalysisAgent`, `ReportAgent`, `ZoteroAgent`, the offline write queue.

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_review_route_threads_include_authors_true_into_review_config`, `test_review_route_include_authors_defaults_to_false`; the status route and 404 are **untested** |
| R2, R3 | **untested** |
| R4 | `test_offline_arxiv_fails`, `_semanticscholar_`, `_mixed_sources_`, `_openlibrary_`, `_googlebooks_fails`, `test_offline_zotero_only_does_not_fail_early`, `test_online_arxiv_not_blocked` |
| R5 | `test_run_review_no_papers_found` |
| R6 | `test_run_review_with_irrelevant_papers`, `test_run_review_successful_workflow` |
| R7 | `test_run_review_with_relevance_assessment_error` covers the raising case; the discard on no answer is **untested** |
| R8 | `test_check_zotero_duplicate_simple*`, `test_duplicate_checking_error_with_debug` |
| R9 | **untested** here |
| R10 | `test_save_papers_to_zotero_*` |
| R11 | **untested**; no test reads the report's sections |
| R12 | `test_run_review_main_exception_handling`, `test_run_review_successful_workflow` |

## Known gaps

- Auto-saving to Zotero cannot be switched on from the configuration, so reviews never save or de-duplicate against
  Zotero in practice; see [suspected bugs](../suspected-bugs.md#review-auto-save-and-its-configuration-are-unreachable).
- `ReviewRequest.zotero_only` is ignored; see [suspected bugs](../suspected-bugs.md#reviewrequestzotero_only-is-ignored).
- A review fails at its last step when the output directory does not exist; see
  [suspected bugs](../suspected-bugs.md#a-literature-review-fails-at-its-last-step-when-the-output-directory-is-missing).
- When the language model is unreachable, every paper is discarded and the review reports "no relevant papers"
  instead of an LLM error (R7); see
  [suspected bugs](../suspected-bugs.md#a-language-model-outage-during-a-review-reads-as-no-relevant-papers).

## Related

[Research streams](research-streams.md), [Source discovery](source-discovery.md),
[Literature review report](../concepts/literature-review-report.md), [Job](../concepts/job.md).
