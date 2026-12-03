"""Drift test: the Fields table on each docs/dev/concepts page names exactly the fields of
the Pydantic model it describes. Fields shared by every vault node (VaultNodeBase) are
documented once, in docs/dev/data-models.md, and may be left out of a page's table."""
import re
from pathlib import Path

import pytest

from prismarium.storage.models import agent_models as A
from prismarium.storage.models import vault_models as V
from prismarium.storage.models import zotero_models as Z

CONCEPTS = Path(__file__).resolve().parents[3] / "docs" / "dev" / "concepts"
COMMON = set(V.VaultNodeBase.model_fields)

# (page, heading regex, model, may omit the common vault-node fields)
CASES = [
    ("stream", r"^Fields$", V.Stream, True),
    ("note", r"^Fields$", V.Note, True),
    ("source", r"^Fields$", V.Source, True),
    ("chat", r"^Fields$", V.Chat, True),
    ("chat", r"^TurnNode fields$", V.TurnNode, False),
    ("claim", r"^`CitedClaimNode`$", V.CitedClaimNode, False),
    ("claim", r"^`InferenceNode`$", V.InferenceNode, False),
    ("zotero-item", r"^Fields$", Z.ZoteroItem, False),
    ("zotero-collection", r"^Fields$", Z.ZoteroCollection, False),
    ("paper-metadata", r"^Fields — PaperMetadata$", A.PaperMetadata, False),
    ("paper-summary", r"^Fields$", A.PaperSummary, False),
    ("literature-review-report", r"^Fields$", A.LiteratureReviewReport, False),
    ("literature-review-report", r"^ReportMetadata fields$", A.ReportMetadata, False),
    ("citation", r"^Fields$", V.Citation, False),
    ("wiki-link", r"^Fields$", V.WikiLink, False),
    ("transclusion", r"^Fields$", V.Transclusion, False),
]


def _documented_fields(page: str, heading: str) -> set[str]:
    lines = (CONCEPTS / f"{page}.md").read_text(encoding="utf-8").splitlines()
    start = next(
        (i for i, line in enumerate(lines)
         if (m := re.match(r"^#{2,3} (.*)", line)) and re.search(heading, m.group(1))),
        None,
    )
    assert start is not None, f"{page}.md has no heading matching {heading!r}"
    names: set[str] = set()
    in_table = False
    for line in lines[start + 1:]:
        if line.startswith("|"):
            in_table = True
            first_cell = line.split("|")[1]
            names.update(re.findall(r"`([A-Za-z_][A-Za-z0-9_]*)`", first_cell))
        elif in_table:
            break
    return names


@pytest.mark.parametrize("page,heading,model,omit_common", CASES, ids=lambda v: getattr(v, "__name__", str(v)))
def test_fields_table_matches_model(page, heading, model, omit_common):
    documented = _documented_fields(page, heading)
    actual = set(model.model_fields)
    aliases = {f.alias for f in model.model_fields.values() if f.alias}

    unknown = documented - actual - aliases
    assert not unknown, f"{page}.md documents fields {model.__name__} does not have: {sorted(unknown)}"

    required = actual - (COMMON if omit_common else set())
    missing = {n for n in required if n not in documented and model.model_fields[n].alias not in documented}
    assert not missing, f"{page}.md leaves out fields of {model.__name__}: {sorted(missing)}"
