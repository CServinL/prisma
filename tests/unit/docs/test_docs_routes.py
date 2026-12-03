"""Every HTTP route the docs mention exists in the code."""
import re

import pytest

from .helpers import REPO, doc_files, normalize_path, real_routes, route_exists

# Served without a decorator: the supervisor's own control API and the web process's static mount.
NOT_DECORATED = {"/supervisor/status", "/supervisor/restart/{}", "/app"}

METHOD_PATH = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+`?(/[A-Za-z0-9_/{}<>.\-?=&]+)")
TABLE_ROW = re.compile(r"\|\s*(GET|POST|PUT|PATCH|DELETE)\s*\|\s*`(/[^`]*)`")
URL = re.compile(r"https?://[^/\s'\"`]+:(?:8765|8766)(/[^\s'\"`)]*)")


def _mentions(path):
    found = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        for method, route in METHOD_PATH.findall(line) + TABLE_ROW.findall(line):
            found.append((number, method, normalize_path(route)))
        for route in URL.findall(line):
            found.append((number, None, normalize_path(route)))
    return found


CASES = [
    pytest.param(path, id=str(path.relative_to(REPO)))
    for path in doc_files()
    if _mentions(path)
]


def test_the_docs_mention_routes():
    assert CASES


@pytest.mark.parametrize("path", CASES)
def test_documented_routes_exist(path):
    real = real_routes()
    problems = []
    for number, method, route in _mentions(path):
        if route in NOT_DECORATED:
            continue
        if not route_exists(method, route, real):
            problems.append(f"line {number}: {method or 'URL'} {route}")
    assert not problems, f"{path.name} names routes that do not exist:\n  " + "\n  ".join(problems)
