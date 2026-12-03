"""Every code-style name in the developer and user docs exists somewhere in the code."""
import re

import pytest

from .helpers import DOCS, REPO

# Named in the docs as design that is not built; each page says so.
DESIGN_ONLY = {
    "SmartTag", "TagCategory",   # concepts/smart-tag.md
    "exclude_tags", "since_date",  # concepts/search-criteria.md: the intended SearchCriteria model
    # specs/chat-session-graph.md names these as design; its verification notes say what the code has instead.
    "PINNED_IN", "RECALLS", "RebuttalNode",
}
# Example output, not a code name.
EXAMPLES = {"Doe2024MachineLearningApplications"}

IDENTIFIER = re.compile(r"`([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*(?:\(\))?)`")
FILE_SUFFIXES = (".py", ".md", ".json", ".toml", ".yaml", ".svelte", ".rs", ".sh")
SOURCE_SUFFIXES = {".py", ".svelte", ".ts", ".js", ".json", ".toml"}


def _looks_like_code(name: str) -> bool:
    name = name.rstrip("()")
    return bool(
        ("_" in name and name.lower() == name and len(name) > 4)
        or re.search(r"[a-z][A-Z]", name)
        or re.fullmatch(r"[A-Z][A-Z_]{3,}", name)
        or "." in name
    )


def _corpus() -> str:
    parts = []
    for root in ("prismarium", "ui/src", "tests", "tests-sets", "schemas"):
        for path in (REPO / root).rglob("*"):
            if path.is_file() and path.suffix in SOURCE_SUFFIXES:
                parts.append(path.read_text(encoding="utf-8", errors="replace"))
    for name in ("config.example.toml", "pyproject.toml"):
        parts.append((REPO / name).read_text(encoding="utf-8"))
    return "\n".join(parts)


def _doc_files():
    files = sorted((DOCS / "wiki").rglob("*.md"))
    files += sorted((DOCS / "dev" / "concepts").glob("*.md"))
    files += sorted((DOCS / "dev" / "specs").glob("*.md"))
    files += [DOCS / "dev" / "ontology.md", DOCS / "dev" / "architecture.md", DOCS / "dev" / "data-models.md"]
    return files


def _file_exists(name: str) -> bool:
    return any(REPO.rglob(name)) if "/" not in name else (REPO / name).exists()


@pytest.fixture(scope="module")
def corpus():
    return _corpus()


@pytest.mark.parametrize("path", _doc_files(), ids=lambda p: str(p.relative_to(REPO)))
def test_named_code_exists(path, corpus):
    missing = []
    for raw in IDENTIFIER.findall(path.read_text(encoding="utf-8")):
        name = raw.rstrip("()")
        if name in DESIGN_ONLY or name in EXAMPLES or not _looks_like_code(name):
            continue
        if name.endswith(FILE_SUFFIXES):
            if not (_file_exists(name) or name in corpus):
                missing.append(name)
            continue
        probe = name.split(".")[-1]
        if probe not in corpus:
            missing.append(name)
    assert not missing, f"{path.name} names code that does not exist: {sorted(set(missing))}"
