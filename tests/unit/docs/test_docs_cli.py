"""Every `prismarium ...` command and option the docs mention exists in the CLI."""
import re

import click
import pytest

from prismarium.cli.prismarium_cli import cli

from .helpers import REPO, doc_files, fenced_blocks

GLOBAL_OPTIONS = {"--help", "--version"}
SPAN = re.compile(r"`([^`\n]+)`")
INVOCATION = re.compile(r"(?<![\w./-])(?<!exec )(?<!--name )prismarium\s+(?!prismarium\b)([a-z][a-z-]*)(?:\s+([a-z][a-z-]*))?")


def _options(command: click.Command) -> set[str]:
    return {opt for param in command.params for opt in param.opts} | GLOBAL_OPTIONS


def _spans(path):
    text = path.read_text(encoding="utf-8")
    for _, block, _ in fenced_blocks(path):
        for line in block.splitlines():
            yield line
    for line in text.splitlines():
        yield from SPAN.findall(line)


def _check(span: str) -> list[str]:
    problems = []
    for match in INVOCATION.finditer(span):
        name, sub = match.groups()
        command = cli.commands.get(name)
        if command is None:
            problems.append(f"`prismarium {name}` is not a command")
            continue
        if isinstance(command, click.Group) and sub:
            command = command.commands.get(sub)
            if command is None:
                problems.append(f"`prismarium {name} {sub}` is not a command")
                continue
        for option in re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", span[match.end():]):
            if option not in _options(command):
                problems.append(f"`prismarium {name}` has no option {option}")
    return problems


CASES = [pytest.param(p, id=str(p.relative_to(REPO))) for p in doc_files()
         if any(INVOCATION.search(s) for s in _spans(p))]


def test_the_docs_mention_commands():
    assert CASES


@pytest.mark.parametrize("path", CASES)
def test_documented_commands_exist(path):
    problems = sorted({p for span in _spans(path) for p in _check(span)})
    assert not problems, f"{path.name}:\n  " + "\n  ".join(problems)


def _sections(path):
    """Yield (command words, option names) for each `## prismarium <command>` section of the CLI reference."""
    heading, options = None, set()
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^#{2,3}\s+`prismarium ([a-z][a-z -]*)`", line)
        if m:
            if heading:
                yield heading, options
            heading, options = m.group(1).split(), set()
        elif heading and line.startswith("|"):
            options.update(re.findall(r"`(--[a-z][a-z-]*)`", line.split("|")[1]))
    if heading:
        yield heading, options


def test_cli_reference_option_tables_match_the_commands():
    reference = REPO / "docs" / "wiki" / "reference" / "cli.md"
    problems = []
    for words, documented in _sections(reference):
        command = cli.commands[words[0]]
        if isinstance(command, click.Group) and len(words) > 1:
            command = command.commands[words[1]]
        real = _options(command) - GLOBAL_OPTIONS
        if documented - real:
            problems.append(f"prismarium {' '.join(words)}: documents {sorted(documented - real)}")
        if real - documented and documented:
            problems.append(f"prismarium {' '.join(words)}: leaves out {sorted(real - documented)}")
    assert not problems, "\n".join(problems)
