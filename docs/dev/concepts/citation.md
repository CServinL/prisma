# Citation

## What it is

A **Citation** is a reference to a [Source](source.md) by its citekey, written as
`[[@citekey]]` in note and chat bodies. The renderer resolves it to the source's vault node.

If the citekey has no matching `Source` in the vault, the citation is rendered as a visible warning.
A page locator such as `[[@smith2024, p. 42]]` is not supported: the whole text is taken as the citekey, so it
renders as a broken citation. This is intentional — unresolved citations must surface.

Citations create the scholarly connection between personal synthesis ([Note](note.md), [Chat](chat.md))
and the primary literature ([Source](source.md)).

## Notation

| Notation | Meaning |
|---|---|
| `[[@smith2024]]` | Cite the source with `citekey = smith2024` |

## Fields

| Field | Type | Description |
|---|---|---|
| `source_slug` | str | Note or chat containing the citation |
| `citekey` | str | Must match `Source.citekey` |
| `resolved` | bool | `False` if no Source has this citekey |

## Citekey format

Citekeys are generated at import time from the first author's last name (lowercase letters only) + year:
`vaswani2017`. With no author the first word of the title is used: `deep2020`.

Uniqueness is not enforced on import: two papers with the same first author and year get the same citekey, and
the renderer resolves a citekey to whichever matching file it reaches last. The manual Source create route checks
that a citekey is free.

## Relations

- Appears in [Note](note.md) and [Chat](chat.md) bodies.
- Resolved against [Source](source.md)s at render time.
- Broken citations appear in `RenderedNode.broken_citations`.

## Relevant axioms

> Broken citations surface. See [Axiom 6](../ontology.md).
