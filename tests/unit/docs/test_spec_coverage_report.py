"""docs/dev/spec-coverage.md is generated from the specs and the code; it must not go stale."""
import importlib.util

from .helpers import REPO


def _load():
    spec = importlib.util.spec_from_file_location("spec_coverage", REPO / "scripts" / "spec_coverage.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_coverage_report_matches_the_specs_and_the_code():
    module = _load()
    committed = (REPO / "docs" / "dev" / "spec-coverage.md").read_text(encoding="utf-8")
    assert committed == module.build(), "run: python scripts/spec_coverage.py"
