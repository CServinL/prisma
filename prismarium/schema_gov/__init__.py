"""Generic, domain-agnostic persistence-governance primitives: versioned
schema migration, a type registry, JSON Schema export, and a typed
multi-format content wrapper.

Nothing under this package imports from `prismarium.storage`, `prismarium.services`,
or any other prismarium-domain module -- see docs/dev/adr/ADR-019-persisted-
format-governance-and-migrations.md. Prismarium's own domain models (Note,
Source, Chat, ...) depend on this package and register themselves
into it; this package never depends back. That one-way boundary is what
would let this package move to its own repo for reuse across future
projects without disentangling prismarium-specific references first.
"""
from .content import ContentFormat, RichContent
from .export import export_schemas
from .registry import TypeRegistry
from .versioning import VersionedModel

__all__ = [
    "ContentFormat",
    "RichContent",
    "TypeRegistry",
    "VersionedModel",
    "export_schemas",
]
