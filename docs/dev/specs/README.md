# Specifications

A specification says what a feature does and must do, precisely enough that someone can build,
change or test it without reading the implementation first.

Each kind of knowledge has one home:

| Kind | Home | Answers |
|---|---|---|
| Ontology | [ontology.md](../ontology.md) | What exists, and which rules always hold |
| Concepts | [concepts/](../concepts/) | One page per entity: what it is, its fields, its relations |
| **Specification** | **this folder** | **What each feature does and must do** |
| Decision | [adr/](../adr/README.md) | Why a significant choice was made |

A spec does not repeat an entity's fields (those are in the concept page and the model) and does
not argue for a decision (that is an ADR). It links to both.

## Index

| Spec | Status |
|---|---|
| [Research streams](research-streams.md) | implemented, verified |
| [Chat](chat.md) | implemented, not yet verified against the code |
| [Chat session graph](chat-session-graph.md) | implemented; node and edge tables verified, the rest not |

## Writing a spec

A new feature starts with a spec. Copy the structure below, one file per feature, named by the
feature (`research-streams.md`, not a number).

```markdown
# <Feature>

- **Status:** draft | partial | implemented | deprecated
- **Verified against code:** the commit it was last checked against, or "not verified"

## Goal
One or two sentences: what problem this solves and for whom.

## Requirements
Numbered, so tests and discussions can cite them. One observable behavior each.

## Non-goals
What this deliberately does not do.

## Interfaces
The routes, files, configuration keys and events this feature exposes or uses.

## Acceptance
A table of requirement → test. A requirement with no test says so.

## Known gaps
Behavior that differs from the requirements, linking to suspected-bugs.md.

## Related
Concept pages, ontology axioms and ADRs.
```

Requirements describe behavior, not code structure. If the code and a requirement disagree, either
the code is wrong, which goes in [suspected bugs](../suspected-bugs.md), or the requirement is, which
is a spec change. Do not leave them silently different.
