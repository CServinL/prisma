# LiteratureReviewReport

## What it is

A **LiteratureReviewReport** is the output of the `POST /review` pipeline:
`SearchAgent` → `AnalysisAgent` → `ReportAgent`. It is a structured Markdown document
containing an executive summary, per-paper summaries, key findings, and bibliography.

A report is written to a Markdown file under `output.directory` (default `./outputs`) and rendered in the job
result. It is not saved to the vault as a [Note](note.md), although [Axiom 3](../ontology.md) says it should.

## Fields

| Field | Type | Description |
|---|---|---|
| `title` | str | Report title |
| `content` | str | Full formatted report in Markdown |
| `summary_count` | int | Number of papers summarised |
| `bibliography` | list[str] \| None | Bibliography entries |
| `executive_summary` | str \| None | Short overview |
| `metadata` | `ReportMetadata` | Generation timestamp, query, sources used, timing |
| `export_formats` | list[str] | Available export formats; defaults to `["markdown"]` |

### ReportMetadata fields

| Field | Type | Description |
|---|---|---|
| `search_query` | str | Original search query |
| `sources_used` | list[str] | Academic sources queried (arxiv, semanticscholar, etc.) |
| `papers_analyzed` | int | Number of papers that went through `AnalysisAgent` |
| `total_processing_time` | float \| None | Wall-clock seconds for the full pipeline |
| `search_time` | float \| None | Seconds spent in the search phase |
| `analysis_time` | float \| None | Seconds spent in the analysis phase |
| `report_time` | float \| None | Seconds spent generating the report |
| `generation_timestamp` | datetime | When the report was generated |
| `prismarium_version` | str | Prismarium version that produced it; defaults to `0.1.0-mvp` |

## Pipeline

```
POST /review  { topic }
  └── Job created (async)
       └── SearchAgent.search(topic)
            └── AnalysisAgent.analyze(papers)
                 └── ReportAgent.generate(summaries)
                      └── LiteratureReviewReport
                           └── written to {output.directory}/literature_review_<topic>.md
```

The server runs the pipeline in a `ThreadPoolExecutor` to avoid blocking the async event loop.
Status is polled via `GET /review/{job_id}`.

## Relations

- Produced by `ReportAgent` from a list of [PaperSummary](paper-summary.md)s.
- The [Job](job.md) tracks pipeline progress.

## Relevant axioms

> Every LiteratureReviewReport becomes a Note. See [Axiom 3](../ontology.md); the code does not do this yet
> ([suspected bugs](../suspected-bugs.md)).
