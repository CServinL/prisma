# Developer documentation

For people who change Prismarium. To run it, see the [user documentation](../wiki/README.md).

## Working on the code

- [Development setup](setup.md) — run the server and the desktop app from source, run the tests
- [Adding a search source](adding-a-source.md)
- [Suspected bugs](suspected-bugs.md) — places where the code disagrees with the documentation
- [Fact-check ledger](fact-check.md) — what each document was checked against, and what was not
- [Plan](plan.md) — what must be true before the project is ready for a community
- [Roadmap](roadmap.md)
- [Quality rubric](software-engineering-quality-aspects.md) — what to evaluate refactoring against

## What the system is

Each kind of knowledge has one home.

| Kind | Home | Answers |
|---|---|---|
| Ontology | [ontology.md](ontology.md) | What exists, and which rules always hold |
| Concepts | [concepts/](concepts/) | One page per entity |
| Specifications | [specs/](specs/README.md) | What each feature does and must do |
| Architecture | [architecture.md](architecture.md), [diagrams/](diagrams/) | How the parts fit together |
| Data models | [data-models.md](data-models.md) | The shape of each persisted type |
| Decisions | [adr/](adr/README.md) | Why each significant choice was made |

## Evidence

- [research/](research/) — dated measurements and evaluations behind configuration choices
  (LLM concurrency, extraction quality, benchmarks). They record what was true when they were run.
