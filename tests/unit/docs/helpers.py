"""Shared helpers for the tests that check the documentation against the code."""
import ast
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DOCS = REPO / "docs"


def doc_files() -> list[Path]:
    """The documents that describe how the system behaves today."""
    files = sorted((DOCS / "wiki").rglob("*.md"))
    files += sorted((DOCS / "agent-skills").rglob("*.md"))
    files.append(DOCS / "dev" / "architecture.md")
    return files


def fenced_blocks(path: Path):
    """Yield (language, text, first line number) for each fenced code block."""
    lines = path.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        m = re.match(r"^```(\w*)\s*$", lines[i])
        if m:
            start, body = i + 1, []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                body.append(lines[i])
                i += 1
            yield m.group(1), "\n".join(body), start + 1
        i += 1


def normalize_path(path: str) -> str:
    path = path.split("?")[0].split("#")[0].rstrip("/") or "/"
    return re.sub(r"(\{[^}]*\}|<[^>]*>)", "{}", path)


def real_routes() -> set[tuple[str, str]]:
    """(METHOD, normalized path) for every route declared with a decorator in prismarium/server.

    Read from the source with `ast` rather than by importing the app: importing it runs
    startup code against the real vault and configuration."""
    routes: set[tuple[str, str]] = set()
    for source in sorted((REPO / "prismarium" / "server").glob("*.py")):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        prefix = ""
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "APIRouter":
                for kw in node.keywords:
                    if kw.arg == "prefix" and isinstance(kw.value, ast.Constant):
                        prefix = kw.value.value
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if (
                    isinstance(dec, ast.Call)
                    and isinstance(dec.func, ast.Attribute)
                    and dec.func.attr in ("get", "post", "put", "patch", "delete", "websocket")
                    and dec.args
                    and isinstance(dec.args[0], ast.Constant)
                ):
                    owner = getattr(dec.func.value, "id", "")
                    full = (prefix if owner == "router" else "") + dec.args[0].value
                    method = "GET" if dec.func.attr == "websocket" else dec.func.attr.upper()
                    routes.add((method, normalize_path(full or "/")))
    return routes


def route_exists(method: str | None, path: str, real: set[tuple[str, str]]) -> bool:
    """A documented path matches a route when every segment is equal or the route's is a parameter.

    Examples in the docs use a real value (`/streams/neural-networks`) where the route has `{slug}`."""
    want = path.strip("/").split("/")
    for real_method, template in real:
        if method is not None and method != real_method:
            continue
        have = template.strip("/").split("/")
        if len(have) == len(want) and all(h == "{}" or h == w or w == "{}" for h, w in zip(have, want)):
            return True
    return False
