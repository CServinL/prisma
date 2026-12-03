"""Every ```toml block in the user docs is a configuration the code accepts."""
import os
import tomllib

import pytest

from prismarium.utils.config import PrismariumConfig

from .helpers import doc_files, fenced_blocks, REPO

BLOCKS = [
    pytest.param(path, text, line, id=f"{path.relative_to(REPO)}:{line}")
    for path in doc_files()
    for lang, text, line in fenced_blocks(path)
    if lang == "toml"
]


def test_the_docs_contain_toml_examples():
    assert BLOCKS


@pytest.mark.parametrize("path,text,line", BLOCKS)
def test_toml_block_is_valid_configuration(path, text, line, tmp_path, monkeypatch):
    data = tomllib.loads(text)
    pools = data.pop("compute_pools", None)

    PrismariumConfig(**data)

    if pools:
        # [[compute_pools]] is read by the supervisor, not validated by PrismariumConfig; a block it
        # cannot parse is silently replaced by a single "default" pool, so check the names survive.
        from prismarium.server import supervisor

        config = tmp_path / "config.toml"
        config.write_text(text, encoding="utf-8")
        monkeypatch.setenv("PRISMARIUM_CONFIG", str(config))
        capacity = supervisor._load_compute_pools()[0]
        assert set(capacity) == {p["name"] for p in pools}
