"""Unit tests for VaultService's promoted public surface — iter_files,
find_file, node_type_from_frontmatter, unique_slug, find_stream_path,
create_source_from_citekey — previously reached externally (renderer.py,
app.py, chroma_service.py, knowledge_graph_service.py) only through their
underscore-prefixed private equivalents."""
from pathlib import Path

import pytest

from prismarium.services.vault import VaultService, save_chat_session
from prismarium.storage.models.vault_models import NodeType, SourceKind, SourceOrigin


@pytest.fixture
def vault(tmp_path):
    v = VaultService(vault_root=tmp_path / "vault")
    v.ensure_dirs()
    return v


class TestIterFiles:
    def test_default_extension_is_md_only(self, vault):
        vault.create_note("Note A")
        (vault.root / "sources" / "companion.html").parent.mkdir(parents=True, exist_ok=True)
        (vault.root / "sources" / "companion.html").write_text("<html></html>")

        found = {p.suffix for p in vault.iter_files()}
        assert found == {".md"}

    def test_extensions_override_finds_only_matching_files(self, vault):
        vault.create_note("Note A")
        html_dir = vault.root / "sources"
        html_dir.mkdir(parents=True, exist_ok=True)
        (html_dir / "companion.html").write_text("<html></html>")

        found = list(vault.iter_files(extensions=(".html",)))
        assert len(found) == 1
        assert found[0].suffix == ".html"

    def test_multiple_extensions(self, vault):
        vault.create_note("Note A")
        html_dir = vault.root / "sources"
        html_dir.mkdir(parents=True, exist_ok=True)
        (html_dir / "companion.html").write_text("<html></html>")

        found = {p.suffix for p in vault.iter_files(extensions=(".md", ".html"))}
        assert found == {".md", ".html"}


class TestFindFile:
    def test_finds_md_file_by_slug(self, vault):
        note = vault.create_note("My Note")
        assert vault.find_file(note.slug) == vault._find_md(note.slug)

    def test_finds_html_file_by_slug(self, vault):
        html_dir = vault.root / "sources"
        html_dir.mkdir(parents=True, exist_ok=True)
        (html_dir / "paper.html").write_text("<html></html>")
        found = vault.find_file("paper")
        assert found is not None
        assert found.name == "paper.html"

    def test_returns_none_when_not_found(self, vault):
        assert vault.find_file("does-not-exist") is None

    def test_finds_md_file_by_serialized_dir_slug(self, vault):
        # "sources--paper" -- the same dir--name encoding move_node()
        # returns, and what the UI's "Copy slug" button now copies.
        sources_dir = vault.root / "sources"
        sources_dir.mkdir(parents=True, exist_ok=True)
        (sources_dir / "paper.md").write_text("---\ntype: source\n---\nBody.", encoding="utf-8")
        found = vault.find_file("sources--paper")
        assert found is not None
        assert found == sources_dir / "paper.md"

    def test_slug_for_relpath_round_trips_through_find_file_for_a_nested_path(self, vault):
        # slug_for_relpath() is the encode counterpart of the dir--name decode
        # in _resolve_compound_slug()/_find_md(); the two must stay inverses,
        # including for a path more than one directory deep.
        nested_dir = vault.root / "sources" / "archive"
        nested_dir.mkdir(parents=True, exist_ok=True)
        md = nested_dir / "paper.md"
        md.write_text("---\ntype: source\n---\nBody.", encoding="utf-8")
        rel = md.relative_to(vault.root)

        slug = vault.slug_for_relpath(rel)

        assert slug == "sources--archive--paper"
        assert vault.find_file(slug) == md
        assert vault._resolve_compound_slug(slug, ".md") == md

    def test_slug_for_relpath_round_trips_for_a_dotted_filename(self, vault):
        # `paper.v1.md` encodes to `sources--paper.v1`; the decode must not
        # rewrite the trailing `.v1` as a suffix and collapse the file to
        # `sources/paper.md`.
        sources_dir = vault.root / "sources"
        sources_dir.mkdir(parents=True, exist_ok=True)
        md = sources_dir / "paper.v1.md"
        md.write_text("---\ntype: source\n---\nBody.", encoding="utf-8")
        rel = md.relative_to(vault.root)

        slug = vault.slug_for_relpath(rel)

        assert slug == "sources--paper.v1"
        assert vault.find_file(slug) == md
        assert vault._resolve_compound_slug(slug, ".md") == md

    def test_compound_slug_cannot_escape_vault_root_via_dotdot(self, vault, tmp_path):
        # vault.root is tmp_path/"vault"; "..--secret" decodes via
        # .replace("--", "/") to "../secret", landing exactly at
        # tmp_path/"secret.md" -- one level above vault.root, where this
        # test actually plants the file.
        outside = tmp_path / "secret.md"
        outside.write_text("---\ntype: note\n---\nleaked", encoding="utf-8")
        assert vault.find_file("..--secret") is None

    def test_compound_slug_of_bare_separator_does_not_raise(self, vault):
        assert vault.find_file("--") is None

    def test_compound_slug_resolving_to_a_directory_is_not_returned_as_a_file(self, vault):
        # A directory literally named "notes.md" -- exists() is True for it,
        # so read_source() would open() a directory and 500. is_file() must
        # reject it, degrading to the intended 404.
        (vault.root / "wiki" / "page.md").mkdir(parents=True, exist_ok=True)
        assert vault._resolve_compound_slug("wiki--page", ".md") is None
        assert vault.find_file("wiki--page") is None

    def test_compound_slug_cannot_escape_vault_root_via_leading_separator(self, vault):
        # "--etc--passwd" decodes to "/etc/passwd" -- Path's own / operator
        # discards the left operand entirely when the right side is
        # absolute, so self.root / "/etc/passwd" would otherwise silently
        # become Path("/etc/passwd") rather than staying inside the vault.
        assert vault.find_file("--etc--passwd") is None

    def test_bare_slug_still_resolves_when_a_dir_slug_also_exists(self, vault):
        # Existing bare-name [[wiki-links]] must keep resolving exactly as
        # before -- the dir--name decode is additive, not a replacement.
        sources_dir = vault.root / "sources"
        sources_dir.mkdir(parents=True, exist_ok=True)
        (sources_dir / "paper.md").write_text("---\ntype: source\n---\nBody.", encoding="utf-8")
        assert vault.find_file("paper") == sources_dir / "paper.md"


class TestGetAnyResolvesCompoundSlugs:
    # Regression: find_file() had the dir--name decode, but get_any()
    # (the real GET /notes/{slug} path) discards find_file()'s resolved
    # path after sniffing node_type, and re-resolves via get_source()/
    # get_note() -> _find_md() directly -- which didn't have the decode
    # until it moved there. A find_file()-only test wouldn't have caught
    # this; get_any() is what the API route actually calls.

    def test_get_any_resolves_a_compound_slug_for_a_source(self, vault):
        sources_dir = vault.root / "sources"
        sources_dir.mkdir(parents=True, exist_ok=True)
        (sources_dir / "paper.md").write_text("---\ntype: source\n---\nBody.", encoding="utf-8")
        node = vault.get_any("sources--paper")
        assert node.slug == "paper"

    def test_get_any_resolves_a_compound_slug_for_a_note(self, vault):
        notes_dir = vault.root / "notes"
        notes_dir.mkdir(parents=True, exist_ok=True)
        (notes_dir / "idea.md").write_text("---\ntype: note\n---\nBody.", encoding="utf-8")
        node = vault.get_any("notes--idea")
        assert node.slug == "idea"


class TestFrontmatterForRelpath:
    def test_reads_year_from_a_nested_relative_path(self, vault):
        (vault.root / "sources").mkdir(parents=True, exist_ok=True)
        (vault.root / "sources" / "paper.md").write_text(
            "---\ntype: source\nyear: 2018\n---\nBody.", encoding="utf-8")
        assert vault.frontmatter_for_relpath("sources/paper.md")["year"] == 2018

    def test_missing_file_is_empty(self, vault):
        assert vault.frontmatter_for_relpath("sources/nope.md") == {}

    def test_cannot_escape_the_vault_root(self, vault, tmp_path):
        (tmp_path / "outside.md").write_text("---\nyear: 1999\n---\nx", encoding="utf-8")
        assert vault.frontmatter_for_relpath("../outside.md") == {}


class TestNodeTypeFromFrontmatter:
    def test_recognized_type(self, vault):
        assert vault.node_type_from_frontmatter({"type": "source"}) == NodeType.source

    def test_missing_type_defaults_to_note(self, vault):
        assert vault.node_type_from_frontmatter({}) == NodeType.note

    def test_unrecognized_type_falls_back_to_note(self, vault):
        assert vault.node_type_from_frontmatter({"type": "not-a-real-type"}) == NodeType.note


class TestUniqueSlug:
    def test_slugifies_title(self, vault):
        assert vault.unique_slug("Deep Learning") == "deep-learning"

    def test_disambiguates_on_collision(self, vault):
        vault.create_note("Deep Learning")
        assert vault.unique_slug("Deep Learning") == "deep-learning-1"

    def test_disambiguates_repeated_collisions(self, vault):
        vault.create_note("Foo")
        vault.create_note("Foo")
        assert vault.unique_slug("Foo") == "foo-2"


class TestFindStreamPath:
    def test_finds_existing_stream(self, vault):
        stream = vault.create_stream(title="My Stream", query="q")
        path = vault.find_stream_path(stream.slug)
        assert path is not None
        assert path.suffix == ".yaml"

    def test_returns_none_when_not_found(self, vault):
        assert vault.find_stream_path("does-not-exist") is None


class TestCreateSourceFromCitekey:
    def test_creates_source_with_full_metadata(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "paper body text",
            zotero_key="ABC123", authors=["Jane Smith"], tags=["ml"],
            year=2024, doi="10.1/xyz", url="https://example.com/paper",
        )
        assert source.citekey == "smith2024"
        assert source.title == "A Great Paper"
        assert source.body == "paper body text"
        assert source.zotero_key == "ABC123"
        assert source.authors == ["Jane Smith"]
        assert source.year == 2024
        assert source.doi == "10.1/xyz"
        # ADR-020: url was previously written to frontmatter but never read
        # back by get_source() -- silently dropped on every load. This
        # assertion is the regression test for that fix.
        assert source.url == "https://example.com/paper"

    def test_failed_write_does_not_leave_an_undetectable_garbage_file(self, vault, monkeypatch):
        # A failed write must not leave a truncated, unparseable file
        # under this slug -- citekey_exists() can't detect a citekey
        # inside malformed frontmatter, so a retry would land on a
        # different slug instead of reusing this one.
        # write_text() must actually write bytes before raising, or the
        # stub doesn't exercise a real partial write.
        original_write_text = Path.write_text

        def boom(self, data, encoding=None):
            original_write_text(self, "---\ntitle: x\nno closing delimiter", encoding=encoding)
            raise OSError("disk full")

        monkeypatch.setattr(Path, "write_text", boom)
        with pytest.raises(OSError):
            vault.create_source_from_citekey(
                "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
            )
        assert not (vault.default_dirs[NodeType.source] / "smith2024.md").exists()
        assert vault.citekey_exists("smith2024") is False

    def test_omits_optional_fields_when_not_given(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body",
            zotero_key="ABC123", authors=[], tags=[],
        )
        assert source.year is None
        assert source.doi is None
        assert source.url is None
        assert source.journal is None
        assert source.item_type is None

    def test_creates_source_with_apa_bibliographic_fields(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body",
            zotero_key="ABC123", authors=["Jane Smith"], tags=[],
            journal="Journal of Examples", volume="12", issue="3", pages="45-67",
            publisher="Example Press", item_type="journalArticle",
        )
        assert source.journal == "Journal of Examples"
        assert source.volume == "12"
        assert source.issue == "3"
        assert source.pages == "45-67"
        assert source.publisher == "Example Press"
        assert source.item_type == "journalArticle"

    def test_year_zero_is_not_silently_dropped_at_creation(self, vault):
        # Same falsy-zero bug class fixed on the update side
        # (test_year_zero_is_not_silently_dropped below) -- must agree, or
        # POST /notes/sources and PATCH /{slug}/source disagree on whether
        # year=0 sticks for the identical field.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[], year=0,
        )
        assert source.year == 0

    def test_slug_disambiguated_on_citekey_collision(self, vault):
        vault.create_source_from_citekey(
            "smith2024", "First", "body1", zotero_key="A", authors=[], tags=[],
        )
        second = vault.create_source_from_citekey(
            "smith2024", "Second", "body2", zotero_key="B", authors=[], tags=[],
        )
        assert second.slug == "smith2024-1"

    def test_origin_defaults_to_zotero_when_zotero_key_given(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        assert source.origin == SourceOrigin.zotero

    def test_creates_upload_source_with_no_zotero_key(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body",
            zotero_key=None, origin=SourceOrigin.upload, authors=[], tags=[],
        )
        assert source.zotero_key is None
        assert source.origin == SourceOrigin.upload
        # Not just None after parsing -- the key must be absent from the
        # raw frontmatter entirely, not written as `zotero_key: null`.
        raw = source.path.read_text(encoding="utf-8")
        assert "zotero_key" not in raw

    def test_source_kind_round_trips(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body",
            zotero_key="ABC123", authors=[], tags=[], source_kind=SourceKind.web,
        )
        assert vault.get_source(source.slug).source_kind == SourceKind.web

    def test_source_kind_defaults_to_paper_when_absent_from_frontmatter(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        # Not written to frontmatter at all for the default -- only a
        # non-default source_kind gets persisted (see create_source_from_
        # citekey). Confirms get_source() still falls back correctly.
        raw = source.path.read_text(encoding="utf-8")
        assert "source_kind" not in raw
        assert vault.get_source(source.slug).source_kind == SourceKind.paper

    def test_unrecognized_origin_falls_back_instead_of_raising(self, vault):
        # Same defensive-fallback contract as VaultService.node_type_from_
        # frontmatter() (an unrecognized `type:` value degrades to `note`
        # rather than crashing the read) -- origin/source_kind must do the
        # same for a hand-edited or forward-incompatible frontmatter value,
        # or GET /notes/{slug} 500s for that one node instead of degrading.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        raw = source.path.read_text(encoding="utf-8")
        source.path.write_text(raw.replace("origin: zotero", "origin: some-future-value"), encoding="utf-8")
        assert vault.get_source(source.slug).origin == SourceOrigin.zotero

    def test_unrecognized_source_kind_falls_back_instead_of_raising(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body",
            zotero_key="ABC123", authors=[], tags=[], source_kind=SourceKind.web,
        )
        raw = source.path.read_text(encoding="utf-8")
        source.path.write_text(raw.replace("source_kind: web", "source_kind: some-future-value"), encoding="utf-8")
        assert vault.get_source(source.slug).source_kind == SourceKind.paper


class TestCitekeyExists:
    def test_true_for_an_existing_citekey(self, vault):
        vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        assert vault.citekey_exists("smith2024") is True

    def test_false_for_an_unused_citekey(self, vault):
        assert vault.citekey_exists("nobody2099") is False

    def test_finds_citekey_even_with_a_large_body(self, vault):
        # citekey_exists() reads only each file's head (_CITEKEY_SCAN_READ_
        # BYTES), not the whole file -- it runs inside create_source_from_
        # citekey_if_free()'s lock, so a full-body read per file would
        # serialize every manual create behind a scan whose cost scales
        # with total vault content, not just file count. This confirms the
        # bound doesn't break detection: frontmatter is always at the start
        # of the file, so a body far larger than the bound (e.g. a full
        # PDF-extracted paper) doesn't hide the citekey.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "x" * 50_000, zotero_key="ABC123", authors=[], tags=[],
        )
        assert vault.citekey_exists("smith2024") is True

    def test_finds_citekey_even_with_a_huge_frontmatter_block(self, vault):
        # A frontmatter block larger than _FRONTMATTER_READ_BYTES must
        # still be scanned in full -- a long author list can push it well
        # past that.
        huge_authors = [f"Author Number {i}" for i in range(500)]
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=huge_authors, tags=[],
        )
        raw = source.path.read_text(encoding="utf-8")
        frontmatter_end = raw.index("\n---", 3) + 4
        assert frontmatter_end > 8192  # confirms this actually exercises the old, too-small bound
        assert vault.citekey_exists("smith2024") is True

    def test_finds_citekey_past_a_fixed_scan_bound_entirely(self, vault):
        # A frontmatter block can exceed even a generous fixed scan bound:
        # yaml.dump()'s sort_keys=True places `citekey:` after `authors:`,
        # so a maxed-out author list (within SourceCreateRequest's own
        # caps) pushes `citekey:` itself past any fixed-size window.
        huge_authors = [f"Author Number {i} " + "x" * 490 for i in range(200)]
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=huge_authors, tags=[],
        )
        raw = source.path.read_text(encoding="utf-8")
        frontmatter_end = raw.index("\n---", 3) + 4
        assert frontmatter_end > 65536  # confirms this exceeds the old fixed bound too
        assert vault.citekey_exists("smith2024") is True

    def test_scan_bound_is_measured_in_bytes_not_characters(self, vault, monkeypatch):
        # _CITEKEY_SCAN_MAX_BYTES must bound real bytes, not characters --
        # multi-byte UTF-8 content could otherwise consume up to 4x the
        # ceiling. Re-encodes each read() call's return value back to
        # UTF-8 so the measurement doesn't assume text vs binary mode.
        from prismarium.services.vault import _CITEKEY_SCAN_MAX_BYTES

        path = vault.default_dirs[NodeType.source] / "malformed.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        # 20MB on disk, no second "---" anywhere -- comfortably larger than
        # the 4MB ceiling either way this gets measured.
        with path.open("w", encoding="utf-8") as f:
            f.write("---\ntitle: x\n")
            for _ in range(5_000_000):
                f.write("\U0001F600")  # 4 bytes/char in UTF-8

        total_bytes = 0
        real_open = Path.open

        def counting_open(self, *args, **kwargs):
            f = real_open(self, *args, **kwargs)
            real_read = f.read

            def counting_read(n=-1):
                nonlocal total_bytes
                data = real_read(n)
                total_bytes += len(data) if isinstance(data, bytes) else len(data.encode("utf-8"))
                return data

            f.read = counting_read
            return f

        monkeypatch.setattr(Path, "open", counting_open)
        vault.citekey_exists("nobody2099")
        assert total_bytes < _CITEKEY_SCAN_MAX_BYTES * 1.5, (
            f"read {total_bytes} real bytes, expected close to the {_CITEKEY_SCAN_MAX_BYTES}-byte ceiling"
        )

    def test_skips_a_file_that_vanishes_mid_scan(self, vault, monkeypatch):
        # A concurrent delete/move between iter_files()'s walk yielding a
        # path and this scan's own read is harmless to an existence check
        # -- that file is gone either way -- so it must not abort the scan
        # of every other file.
        vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        real_open = Path.open

        def vanishing_open(self, *args, **kwargs):
            if self.name == "smith2024.md":
                raise FileNotFoundError(self)
            return real_open(self, *args, **kwargs)

        monkeypatch.setattr(Path, "open", vanishing_open)
        assert vault.citekey_exists("smith2024") is False

    def test_does_not_silently_swallow_a_permission_error(self, vault, monkeypatch):
        # An unreadable file must abort the check, not be treated as if
        # it didn't count towards the uniqueness scan.
        vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        real_open = Path.open

        def unreadable_open(self, *args, **kwargs):
            if self.name == "smith2024.md":
                raise PermissionError(13, "Permission denied", str(self))
            return real_open(self, *args, **kwargs)

        monkeypatch.setattr(Path, "open", unreadable_open)
        with pytest.raises(PermissionError):
            vault.citekey_exists("smith2024")


class TestCreateSourceFromCitekeyIfFree:
    def test_raises_on_collision(self, vault):
        vault.create_source_from_citekey_if_free(
            "smith2024", "First", "body1", zotero_key="A", authors=[], tags=[],
        )
        with pytest.raises(ValueError):
            vault.create_source_from_citekey_if_free(
                "smith2024", "Second", "body2", zotero_key="B", authors=[], tags=[],
            )

    def test_concurrent_creates_with_the_same_citekey_lock_out_one_of_them(self, vault, monkeypatch):
        # A purely sequential duplicate-citekey test (test_raises_on_collision
        # above) passes identically whether or not _vault_write_lock exists
        # at all -- it never has two requests in flight together, so it can't
        # prove the TOCTOU race is actually closed. This widens the window
        # between the check and the write (real file I/O in both already
        # releases the GIL, so genuine OS-thread interleaving is possible
        # even without this, just not reliably reproducible on demand) and
        # asserts exactly one of two truly concurrent callers wins.
        import threading
        import time

        real_citekey_exists = VaultService.citekey_exists

        def slow_citekey_exists(self, citekey):
            result = real_citekey_exists(self, citekey)
            time.sleep(0.05)
            return result

        monkeypatch.setattr(VaultService, "citekey_exists", slow_citekey_exists)

        results: list[str] = []

        def worker():
            try:
                vault.create_source_from_citekey_if_free(
                    "smith2024", "A Great Paper", "body", zotero_key="X", authors=[], tags=[],
                )
                results.append("created")
            except ValueError:
                results.append("rejected")

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert sorted(results) == ["created", "rejected"]

    def test_a_concurrent_move_of_the_colliding_file_does_not_let_a_duplicate_citekey_through(
        self, vault, monkeypatch
    ):
        # See move_node()'s docstring for the race this closes.
        #
        # Hooks citekey_exists() directly, not iter_files() -- iter_files()
        # is also used by find_file()/_find_md(), so a global slowdown
        # there would slow move_node()'s own path resolution too and
        # muddy the timing this test depends on.
        import threading
        import time

        existing = vault.create_source_from_citekey(
            "smith2024", "Existing Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )

        def slow_citekey_exists(self, citekey):
            # Stands in for a scan already past this file's directory,
            # still using the path it had at scan start.
            time.sleep(0.2)
            try:
                content = existing.path.read_text(encoding="utf-8")
            except FileNotFoundError:
                return False
            return f"citekey: {citekey}" in content

        monkeypatch.setattr(VaultService, "citekey_exists", slow_citekey_exists)

        results: dict[str, object] = {}

        def create_duplicate():
            try:
                vault.create_source_from_citekey_if_free(
                    "smith2024", "Duplicate Paper", "body", zotero_key="XYZ789", authors=[], tags=[],
                )
                results["create"] = "created"
            except ValueError:
                results["create"] = "rejected"

        def move_existing():
            time.sleep(0.05)  # let the create call grab the lock and start its scan first
            try:
                vault.move_node(existing.slug, dest_dir="notes")
                results["move"] = "moved"
            except Exception as e:  # noqa: BLE001 -- captured for the assertion message below, not swallowed
                results["move"] = f"raised {e!r}"

        t1 = threading.Thread(target=create_duplicate)
        t2 = threading.Thread(target=move_existing)
        t1.start()
        t2.start()
        t1.join(timeout=2)
        t2.join(timeout=2)

        monkeypatch.undo()
        matching = [
            p for p in vault.iter_files()
            if p.is_file() and "citekey: smith2024" in p.read_text(encoding="utf-8")
        ]
        assert len(matching) == 1, (
            f"exactly one file must carry citekey 'smith2024' after a create races a move of the "
            f"file that already has it -- found {len(matching)}; results={results}"
        )


class TestAttachSourceCompanion:
    def test_attaches_svg_without_touching_body(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "original body", zotero_key="ABC123", authors=[], tags=[],
        )
        updated = vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")
        assert updated.original_ext == ".svg"
        assert updated.body == "original body"

    def test_rejects_a_node_converted_away_from_source_out_from_under_it(self, vault):
        # Same regression as TestUpdateSourceBibliographicFields's version
        # above, for the companion-upload path.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.set_node_type(source.slug, NodeType.note)

        with pytest.raises(ValueError):
            vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")

    def test_attaches_html_and_reaches_ensure_md_format(self, vault):
        # Real docu_craft HTML->MD conversion, same non-committal assertion
        # style as test_notes_routes.py's test_generate_md_format_creates_
        # companion -- whether the body actually gets populated depends on
        # docu_craft's own conversion succeeding for this snippet, not this
        # method's concern to assert on. What matters: the companion file
        # exists, original_ext updates, and the call doesn't raise.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "", zotero_key="ABC123", authors=[], tags=[],
        )
        updated = vault.attach_source_companion(source.slug, "paper.html", b"<html><body>hi</body></html>")
        assert updated.original_ext == ".html"

    def test_rejects_unsupported_extension(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        with pytest.raises(ValueError):
            vault.attach_source_companion(source.slug, "archive.zip", b"data")

    def test_replacing_extension_removes_stale_companion(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")
        vault.attach_source_companion(source.slug, "figure.jpg", b"\xff\xd8\xff")
        updated = vault.get_source(source.slug)
        assert updated.original_ext == ".jpg"
        assert vault.find_companion(source.slug).suffix == ".jpg"

    def test_raises_file_not_found_for_missing_slug(self, vault):
        with pytest.raises(FileNotFoundError):
            vault.attach_source_companion("does-not-exist", "figure.svg", b"<svg></svg>")

    def test_replacing_extension_preserves_old_companion_if_write_fails(self, vault, monkeypatch):
        # A write failure while replacing a companion with a different
        # extension must not leave the Source with no companion at all.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")
        old_companion = vault.find_companion(source.slug)
        assert old_companion.suffix == ".svg"

        def boom(self, data):
            raise OSError("disk full")

        monkeypatch.setattr(Path, "write_bytes", boom)
        with pytest.raises(OSError):
            vault.attach_source_companion(source.slug, "figure.jpg", b"\xff\xd8\xff")
        assert old_companion.exists(), "old companion must survive a failed replacement write"

    def test_same_extension_reupload_preserves_old_companion_if_write_fails(self, vault, monkeypatch):
        # Same-extension case: companion_path IS the existing file, so a
        # failed write there must not destroy the original.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "paper.pdf", b"original pdf bytes v1")
        companion = vault.find_companion(source.slug)
        assert companion.suffix == ".pdf"

        # A bare raise-only stub wouldn't reproduce the real bug: real
        # write_bytes() opens the target in "wb" (truncating immediately)
        # before the write can fail, so the fake must truncate too, or this
        # test would pass even against the unfixed code.
        original_write_bytes = Path.write_bytes

        def boom(self, data):
            original_write_bytes(self, b"")
            raise OSError("disk full")

        monkeypatch.setattr(Path, "write_bytes", boom)
        with pytest.raises(OSError):
            vault.attach_source_companion(source.slug, "paper.pdf", b"corrected pdf bytes v2")
        assert companion.read_bytes() == b"original pdf bytes v1", (
            "a failed re-upload must not destroy the existing companion"
        )

    def test_failed_replace_leaves_no_tmp_file_behind(self, vault, monkeypatch):
        # tmp_path must be cleaned up even when the write itself succeeds
        # but the atomic replace() fails -- a write_bytes-raises stub
        # wouldn't prove this, since it never lets the real tmp file get
        # created in the first place.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )

        def boom(self, target):
            raise OSError("rename failed")

        monkeypatch.setattr(Path, "replace", boom)
        with pytest.raises(OSError):
            vault.attach_source_companion(source.slug, "paper.pdf", b"pdf bytes")
        leftovers = list(vault.root.rglob("*.upload.tmp"))
        assert leftovers == [], f"tmp file(s) leaked: {leftovers}"

    def test_concurrent_uploads_do_not_share_a_tmp_filename(self, vault, monkeypatch):
        # Two concurrent uploads to the same slug must not write through
        # the same tmp path -- proven by capturing the tmp path used by
        # two separate calls and asserting they differ.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        seen: list[str] = []
        real_write_bytes = Path.write_bytes

        def recording_write_bytes(self, data):
            if self.name.endswith(".upload.tmp"):
                seen.append(self.name)
            return real_write_bytes(self, data)

        monkeypatch.setattr(Path, "write_bytes", recording_write_bytes)
        vault.attach_source_companion(source.slug, "paper.pdf", b"v1")
        vault.attach_source_companion(source.slug, "paper.pdf", b"v2")
        assert len(seen) == 2
        assert seen[0] != seen[1], "two uploads must not reuse the same tmp filename"

    def test_concurrent_metadata_edit_and_companion_upload_do_not_lose_the_edit(self, vault, monkeypatch):
        # A metadata edit racing a companion upload's extraction must not
        # be silently discarded. pdf_bytes_to_md() is monkeypatched to
        # sleep, standing in for real extraction's multi-second cost.
        import threading
        import time

        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "", zotero_key="ABC123", authors=["Original Author"], tags=[],
        )

        def slow_pdf_bytes_to_md(data):
            time.sleep(0.15)
            return "extracted text"

        monkeypatch.setattr("prismarium.services.vault.pdf_bytes_to_md", slow_pdf_bytes_to_md)

        def upload():
            vault.attach_source_companion(source.slug, "paper.pdf", b"pdf bytes")

        def edit():
            time.sleep(0.05)  # let upload grab the lock and start its slow extraction first
            vault.update_source_bibliographic_fields(source.slug, authors=["New Author"])

        t1 = threading.Thread(target=upload)
        t2 = threading.Thread(target=edit)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert vault.get_source(source.slug).authors == ["New Author"], (
            "a metadata edit racing a companion upload's extraction must not be silently lost"
        )

    def test_concurrent_first_uploads_of_different_extensions_do_not_both_persist(self, vault, monkeypatch):
        # Two concurrent first-time uploads to a companion-less source
        # must not both persist a companion. find_companion() is
        # monkeypatched to sleep between its read and return, widening the
        # window for real thread interleaving.
        import threading
        import time

        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        real_find_companion = VaultService.find_companion

        def slow_find_companion(self, slug):
            result = real_find_companion(self, slug)
            time.sleep(0.05)
            return result

        monkeypatch.setattr(VaultService, "find_companion", slow_find_companion)

        def upload_svg():
            vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")

        def upload_docx():
            vault.attach_source_companion(source.slug, "paper.docx", b"docx bytes")

        t1 = threading.Thread(target=upload_svg)
        t2 = threading.Thread(target=upload_docx)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        existing = [ext for ext in (".svg", ".docx") if source.path.with_suffix(ext).exists()]
        assert len(existing) == 1, f"exactly one companion should survive, found: {existing}"

    def test_first_attach_does_not_clobber_a_hand_typed_body(self, vault, monkeypatch):
        # A first attachment must not force through the empty-body-only
        # gate -- a genuinely hand-typed body must survive it.
        monkeypatch.setattr("prismarium.services.vault.pdf_bytes_to_md", lambda data: "extracted text")
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "hand-typed body, no companion yet",
            zotero_key="ABC123", authors=[], tags=[],
        )
        updated = vault.attach_source_companion(source.slug, "paper.pdf", b"pdf bytes")
        assert updated.body == "hand-typed body, no companion yet"

    def test_first_pdf_attach_after_a_non_extraction_companion_does_not_clobber(self, vault, monkeypatch):
        # A .jpg cover attached first never runs extraction, so a
        # following .pdf attach is still a first real extraction, not a
        # replace -- it must not force through the empty-body-only gate.
        monkeypatch.setattr("prismarium.services.vault.pdf_bytes_to_md", lambda data: "extracted text")
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "My own hand-typed summary.",
            zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "cover.jpg", b"\xff\xd8\xff")
        updated = vault.attach_source_companion(source.slug, "paper.pdf", b"pdf bytes")
        assert updated.body == "My own hand-typed summary."

    def test_replacing_a_pdf_companion_reextracts_the_body(self, vault, monkeypatch):
        # Re-uploading a corrected PDF must re-extract the body, not keep
        # serving the first extraction. docu_craft's real pdf/html
        # conversion isn't installed in this dev venv (degrades to ""),
        # so pdf_bytes_to_md is monkeypatched to exercise the force gate.
        calls = iter(["first extracted text", "second extracted text"])
        monkeypatch.setattr("prismarium.services.vault.pdf_bytes_to_md", lambda data: next(calls))
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "paper.pdf", b"pdf bytes v1")
        assert vault.get_source(source.slug).body == "first extracted text"
        vault.attach_source_companion(source.slug, "paper.pdf", b"pdf bytes v2")
        assert vault.get_source(source.slug).body == "second extracted text"

    def test_pdf_then_jpg_then_pdf_reextracts_the_second_pdf(self, vault, monkeypatch):
        # A PDF -> JPG -> PDF chain must still re-extract the second PDF --
        # the JPG swap in between must not make it look like a first
        # extraction.
        calls = iter(["first extracted text", "second extracted text"])
        monkeypatch.setattr("prismarium.services.vault.pdf_bytes_to_md", lambda data: next(calls))
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "paper.pdf", b"pdf bytes A")
        assert vault.get_source(source.slug).body == "first extracted text"
        vault.attach_source_companion(source.slug, "cover.jpg", b"\xff\xd8\xff")
        assert vault.get_source(source.slug).body == "first extracted text"  # untouched by the jpg swap
        vault.attach_source_companion(source.slug, "paper.pdf", b"pdf bytes B")
        assert vault.get_source(source.slug).body == "second extracted text"

    def test_manual_body_edit_survives_a_later_companion_replace(self, vault, monkeypatch):
        # save_note() is generic across every .md node, Source included --
        # after a hand edit, body_extracted must no longer read as True, or
        # the next companion replace force-reextracts and discards the edit.
        calls = iter(["first extracted text", "second extracted text"])
        monkeypatch.setattr("prismarium.services.vault.pdf_bytes_to_md", lambda data: next(calls))
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "paper.pdf", b"pdf bytes A")
        assert vault.get_source(source.slug).body == "first extracted text"
        vault.save_note(source.slug, "manually corrected body")
        vault.attach_source_companion(source.slug, "paper.pdf", b"pdf bytes B")
        assert vault.get_source(source.slug).body == "manually corrected body"

    def test_reuploading_identical_bytes_does_not_reextract(self, vault, monkeypatch):
        calls = []
        monkeypatch.setattr("prismarium.services.vault.pdf_bytes_to_md", lambda data: calls.append(data) or "extracted once")
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "paper.pdf", b"identical bytes")
        assert len(calls) == 1
        vault.attach_source_companion(source.slug, "paper.pdf", b"identical bytes")
        assert len(calls) == 1  # not called a second time -- byte-identical re-upload is a no-op

    def test_differently_sized_reupload_skips_reading_the_old_companion(self, vault, monkeypatch):
        # A differently-sized upload can never be byte-identical -- checking
        # size first avoids reading the whole old companion into memory just
        # to prove two objects of different length aren't equal, doubling
        # peak memory on every meaningfully-changed large-file re-upload.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "figure.jpg", b"\xff\xd8\xff old")

        def boom(self):
            raise AssertionError("must not read the old companion when sizes differ")

        monkeypatch.setattr(Path, "read_bytes", boom)
        vault.attach_source_companion(source.slug, "figure.jpg", b"\xff\xd8\xff a much longer new image")


class TestEnsureMdFormatCleansUpOnFailure:
    def test_temp_file_is_removed_when_docu_craft_render_raises(self, vault, monkeypatch, tmp_path):
        # A render failure must not leak the temp file NamedTemporaryFile
        # creates before _dc_render() runs.
        import tempfile as tempfile_module

        created: list[Path] = []
        real_ntf = tempfile_module.NamedTemporaryFile

        def recording_ntf(*args, **kwargs):
            tf = real_ntf(*args, **kwargs)
            created.append(Path(tf.name))
            return tf

        monkeypatch.setattr(tempfile_module, "NamedTemporaryFile", recording_ntf)
        monkeypatch.setattr("docu_craft.render", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("boom")))

        companion = vault.default_dirs[NodeType.source] / "paper.html"
        companion.parent.mkdir(parents=True, exist_ok=True)
        companion.write_text("<html><body>hi</body></html>", encoding="utf-8")

        result = vault.ensure_md_format("paper")

        assert result is False
        assert len(created) == 1
        assert not created[0].exists()

    def test_preserves_the_body_when_html_conversion_produces_empty_output(self, vault, monkeypatch):
        # A forced HTML conversion producing only whitespace must not
        # overwrite an existing body with empty content.
        def fake_dc_render(source, format, output):
            Path(output).write_text("   \n", encoding="utf-8")

        monkeypatch.setattr("docu_craft.render", fake_dc_render)

        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "hand-typed body", zotero_key="ABC123", authors=[], tags=[],
        )
        companion = source.path.with_suffix(".html")
        companion.write_text("<html><body>hi</body></html>", encoding="utf-8")

        result = vault.ensure_md_format(source.slug, force=True)

        assert result is False
        assert vault.get_source(source.slug).body == "hand-typed body"

    def test_failed_final_write_preserves_the_existing_md_body(self, vault, monkeypatch):
        # A failed final write must not destroy the body this Source
        # already had.
        monkeypatch.setattr("prismarium.services.vault.pdf_bytes_to_md", lambda data: "extracted text")
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "original body", zotero_key="ABC123", authors=[], tags=[],
        )
        companion_path = source.path.with_suffix(".pdf")
        companion_path.write_bytes(b"pdf bytes")

        # write_text() must actually truncate before raising, or the
        # stub doesn't exercise a real partial write.
        original_write_text = Path.write_text

        def boom(self, data, encoding=None):
            original_write_text(self, "", encoding=encoding)
            raise OSError("disk full")

        monkeypatch.setattr(Path, "write_text", boom)
        with pytest.raises(OSError):
            vault.ensure_md_format(source.slug, force=True)
        assert vault.get_source(source.slug).body == "original body"

    def test_concurrent_metadata_edit_and_generate_md_format_do_not_lose_the_edit(self, vault, monkeypatch):
        # A metadata edit racing generate_md_format()'s own extraction
        # (the /{slug}/md route's caller) must not be silently discarded,
        # same as the companion-upload case above.
        import threading
        import time

        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "", zotero_key="ABC123", authors=["Original Author"], tags=[],
        )
        companion_path = source.path.with_suffix(".pdf")
        companion_path.write_bytes(b"pdf bytes")

        def slow_pdf_bytes_to_md(data):
            time.sleep(0.15)
            return "extracted text"

        monkeypatch.setattr("prismarium.services.vault.pdf_bytes_to_md", slow_pdf_bytes_to_md)

        def generate():
            vault.ensure_md_format(source.slug)

        def edit():
            time.sleep(0.05)  # let generate() grab the lock and start its slow extraction first
            vault.update_source_bibliographic_fields(source.slug, authors=["New Author"])

        t1 = threading.Thread(target=generate)
        t2 = threading.Thread(target=edit)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert vault.get_source(source.slug).authors == ["New Author"], (
            "a metadata edit racing generate_md_format()'s extraction must not be silently lost"
        )

    def test_resolves_the_companion_again_after_acquiring_its_lock(self, vault, monkeypatch):
        # ensure_md_format() used to take an already-resolved companion
        # Path from its caller (the /{slug}/md route resolved it
        # externally, unlocked) -- a concurrent move landing before this
        # method's own lock was acquired left it locking and operating on
        # a stale path with no way to notice. It now resolves the
        # companion itself, and must do so again after acquiring the lock
        # (the reconfirm half of the same resolve-then-lock-then-reconfirm
        # protocol every other slug-based mutator uses).
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "", zotero_key="ABC123", authors=[], tags=[],
        )
        companion_path = source.path.with_suffix(".pdf")
        companion_path.write_bytes(b"pdf bytes")
        monkeypatch.setattr("prismarium.services.vault.pdf_bytes_to_md", lambda data: "extracted text")

        lock_key = vault._key_for(source.path.with_suffix(".md"))
        real_find_companion = VaultService.find_companion
        calls_while_locked = []

        def hooked_find_companion(self, slug):
            calls_while_locked.append(self._get_lock(lock_key).locked())
            return real_find_companion(self, slug)

        monkeypatch.setattr(VaultService, "find_companion", hooked_find_companion)

        vault.ensure_md_format(source.slug)

        assert any(calls_while_locked), (
            "ensure_md_format() must resolve the companion again after acquiring its lock, "
            "not only from the caller's own unlocked resolve"
        )


class TestSetNodeTypeLocking:
    def test_holds_its_file_lock_for_its_whole_duration(self, vault, monkeypatch):
        # Tests lock ownership directly (a concurrent non-blocking acquire
        # attempt must fail while set_node_type() is mid-flight) rather
        # than a sleep-timed race -- this method has no operation slow
        # enough to reliably win a real race, so a sleep-based version was
        # flaky. Hooks Path.write_text, not find_file() -- _locked_path()
        # calls the resolver *before* acquiring the lock (to know which
        # key to lock), so a hook there would fire while nothing is held
        # yet; the write is the one thing guaranteed to run only after the
        # lock is confirmed held.
        import threading

        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )

        lock_held_during_call = threading.Event()
        proceed = threading.Event()
        real_write_text = Path.write_text

        def blocking_write_text(self, data, encoding=None):
            lock_held_during_call.set()
            proceed.wait(timeout=2)
            return real_write_text(self, data, encoding=encoding)

        monkeypatch.setattr(Path, "write_text", blocking_write_text)

        t = threading.Thread(target=lambda: vault.set_node_type(source.slug, NodeType.source))
        t.start()
        assert lock_held_during_call.wait(timeout=2), "set_node_type() never reached its write"

        key = vault._key_for(source.path)
        acquired = vault._get_lock(key).acquire(blocking=False)
        proceed.set()
        t.join()
        if acquired:
            vault._get_lock(key).release()
        assert not acquired, "set_node_type() must hold this file's lock while it runs"

    def test_failed_write_preserves_the_existing_source(self, vault, monkeypatch):
        # A failed write must not destroy the Source's existing content.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "original body",
            zotero_key="ABC123", authors=["Jane Smith"], tags=[],
        )

        original_write_text = Path.write_text

        def boom(self, data, encoding=None):
            original_write_text(self, "", encoding=encoding)
            raise OSError("disk full")

        monkeypatch.setattr(Path, "write_text", boom)
        with pytest.raises(OSError):
            vault.set_node_type(source.slug, NodeType.source)

        preserved = vault.get_source(source.slug)
        assert preserved.title == "A Great Paper"
        assert preserved.authors == ["Jane Smith"]
        assert preserved.body == "original body"


class TestSaveNoteLocking:
    def test_holds_its_file_lock_for_its_whole_duration(self, vault, monkeypatch):
        # Tests lock ownership directly, same reasoning and same
        # Path.write_text hook point as TestSetNodeTypeLocking above.
        import threading

        note = vault.create_note("My Note", "original body")

        lock_held_during_call = threading.Event()
        proceed = threading.Event()
        real_write_text = Path.write_text

        def blocking_write_text(self, data, encoding=None):
            lock_held_during_call.set()
            proceed.wait(timeout=2)
            return real_write_text(self, data, encoding=encoding)

        monkeypatch.setattr(Path, "write_text", blocking_write_text)

        t = threading.Thread(target=lambda: vault.save_note(note.slug, "updated body"))
        t.start()
        assert lock_held_during_call.wait(timeout=2), "save_note() never reached its write"

        key = vault._key_for(note.path)
        acquired = vault._get_lock(key).acquire(blocking=False)
        proceed.set()
        t.join()
        if acquired:
            vault._get_lock(key).release()
        assert not acquired, "save_note() must hold this file's lock while it runs"

    def test_failed_write_preserves_the_existing_note(self, vault, monkeypatch):
        # A failed write must not destroy the note's existing content.
        note = vault.create_note("My Note", "original body")

        original_write_text = Path.write_text

        def boom(self, data, encoding=None):
            original_write_text(self, "", encoding=encoding)
            raise OSError("disk full")

        monkeypatch.setattr(Path, "write_text", boom)
        with pytest.raises(OSError):
            vault.save_note(note.slug, "updated body")

        preserved = vault.get_note(note.slug)
        assert preserved.body == "original body"


class TestUpdateSourceBibliographicFields:
    def test_merges_new_fields_leaving_existing_ones_untouched(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "the body text",
            zotero_key="ABC123", authors=["Jane Smith"], tags=["ml"], year=2024,
        )

        updated = vault.update_source_bibliographic_fields(
            source.slug, journal="Journal of Examples", volume="12", item_type="journalArticle",
        )

        assert updated.journal == "Journal of Examples"
        assert updated.volume == "12"
        assert updated.item_type == "journalArticle"
        # untouched
        assert updated.title == "A Great Paper"
        assert updated.authors == ["Jane Smith"]
        assert updated.year == 2024
        assert updated.body == "the body text"

    def test_rejects_a_node_converted_away_from_source_out_from_under_it(self, vault):
        # A node converted to a Note must reject a Source-only mutation,
        # even called directly (the real race is in route-layer code this
        # service-level test can't reach).
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.set_node_type(source.slug, NodeType.note)

        with pytest.raises(ValueError):
            vault.update_source_bibliographic_fields(source.slug, journal="New Journal")

    def test_failed_write_preserves_the_existing_source(self, vault, monkeypatch):
        # A failed write must not destroy the whole file instead of
        # leaving it untouched.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "original body",
            zotero_key="ABC123", authors=["Jane Smith"], tags=["ml"], year=2024,
        )

        # write_text() must actually truncate before raising, or the
        # stub doesn't exercise a real partial write.
        original_write_text = Path.write_text

        def boom(self, data, encoding=None):
            original_write_text(self, "", encoding=encoding)
            raise OSError("disk full")

        monkeypatch.setattr(Path, "write_text", boom)
        with pytest.raises(OSError):
            vault.update_source_bibliographic_fields(source.slug, journal="New Journal")

        preserved = vault.get_source(source.slug)
        assert preserved.title == "A Great Paper"
        assert preserved.authors == ["Jane Smith"]
        assert preserved.body == "original body"

    def test_does_not_blank_out_fields_when_called_with_none(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body",
            zotero_key="ABC123", authors=[], tags=[], journal="Original Journal",
        )

        updated = vault.update_source_bibliographic_fields(source.slug, volume="5")

        assert updated.journal == "Original Journal"
        assert updated.volume == "5"

    def test_raises_file_not_found_for_missing_slug(self, vault):
        with pytest.raises(FileNotFoundError):
            vault.update_source_bibliographic_fields("does-not-exist", journal="X")

    def test_merges_title_authors_year_doi_tags(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "Original Title", "body",
            zotero_key="ABC123", authors=["Jane Smith"], tags=["ml"],
            year=2020, journal="Original Journal",
        )

        updated = vault.update_source_bibliographic_fields(
            source.slug, title="New Title", authors=["Jane Smith", "Bob Jones"],
            year=2024, doi="10.1/new", tags=["ml", "nlp"],
        )

        assert updated.title == "New Title"
        assert updated.authors == ["Jane Smith", "Bob Jones"]
        assert updated.year == 2024
        assert updated.doi == "10.1/new"
        assert updated.tags == ["ml", "nlp"]
        # journal was set at creation and not passed to this update call --
        # must stay untouched, same merge-only-given-fields guarantee the
        # original 7-field version already had.
        assert updated.journal == "Original Journal"

    def test_source_kind_is_editable_after_creation(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        assert source.source_kind == SourceKind.paper
        updated = vault.update_source_bibliographic_fields(source.slug, source_kind=SourceKind.web)
        assert updated.source_kind == SourceKind.web

    def test_explicit_empty_string_clears_doi(self, vault):
        # doi uses `is not None` too (it's in the same new-field group as
        # authors/tags/title/year) -- an explicit "" must actually clear it,
        # matching the UI's edit-metadata dialog, which relies on this to
        # let a user blank out a wrong DOI (see +page.svelte's
        # submitSourceForm() comment on why doi isn't converted to null on
        # blank the way url/journal/etc. are).
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[], doi="10.1/wrong",
        )
        updated = vault.update_source_bibliographic_fields(source.slug, doi="")
        assert updated.doi == ""

    def test_citekey_is_not_an_accepted_parameter(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        with pytest.raises(TypeError):
            vault.update_source_bibliographic_fields(source.slug, citekey="hijacked2024")

    def test_explicit_empty_authors_and_tags_actually_clear_them(self, vault):
        # authors/tags use `is not None`, not the original 7 fields' truthy
        # check -- an explicit [] from the edit route means "clear it," a
        # real edit action, not "field wasn't given."
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body",
            zotero_key="ABC123", authors=["Jane Smith"], tags=["ml"],
        )
        updated = vault.update_source_bibliographic_fields(source.slug, authors=[], tags=[])
        assert updated.authors == []
        assert updated.tags == []

    def test_omitting_authors_leaves_it_untouched(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body",
            zotero_key="ABC123", authors=["Jane Smith"], tags=[],
        )
        updated = vault.update_source_bibliographic_fields(source.slug, doi="10.1/x")
        assert updated.authors == ["Jane Smith"]

    def test_year_zero_is_not_silently_dropped(self, vault):
        # year uses `is not None` too, unlike the original 7 fields' `if
        # value:` -- a falsy-but-meaningful value must actually take effect,
        # not silently no-op.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[], year=2020,
        )
        updated = vault.update_source_bibliographic_fields(source.slug, year=0)
        assert updated.year == 0


class TestMoveNodeRejectsPathTraversal:
    # Regression: move_node()'s own ad hoc guard only rejected ".." components
    # via `".." in Path(dest_dir).parts`, never `Path(dest_dir).is_absolute()`.
    # `self.root / "/etc/cron.d"` discards the left operand entirely (Python's
    # PurePath truediv semantics for an absolute right operand), so an
    # absolute dest_dir sailed straight through to `dest.mkdir(...)` and
    # `path.rename(new_path)`, physically moving the file outside the vault.
    def test_absolute_dest_dir_is_rejected(self, vault, tmp_path):
        note = vault.create_note("Note A")
        outside = tmp_path / "outside"

        with pytest.raises(ValueError):
            vault.move_node(note.slug, dest_dir=str(outside))

        assert not outside.exists()
        assert vault.find_file(note.slug) is not None

    def test_dotdot_dest_dir_is_still_rejected(self, vault):
        note = vault.create_note("Note A")

        with pytest.raises(ValueError):
            vault.move_node(note.slug, dest_dir="../../escaped")

    def test_relative_dest_dir_still_moves_the_file(self, vault):
        note = vault.create_note("Note A")

        new_slug, old_rel, new_rel = vault.move_node(note.slug, dest_dir="sources")

        assert (vault.root / new_rel).exists()
        assert new_rel.startswith("sources/")


class TestMoveAndRenameNodeCompanionHandling:
    def test_move_node_relocates_a_source_companion(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")

        new_slug, _, _ = vault.move_node(source.slug, dest_dir="notes")

        moved = vault.get_source(new_slug)
        assert moved.original_ext == ".svg"
        assert vault.find_companion(new_slug) is not None
        assert vault.find_companion(new_slug).parent == vault.root / "notes"

    def test_rename_node_relocates_a_source_companion(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")

        new_slug, _, _ = vault.rename_node(source.slug, "A Renamed Paper")

        moved = vault.get_source(new_slug)
        assert moved.original_ext == ".svg"
        companion = vault.find_companion(new_slug)
        assert companion is not None
        assert companion.stem == new_slug

    def test_move_node_still_relocates_an_html_primarys_md_companion(self, vault):
        # The pre-existing case this logic originally handled -- confirms
        # generalizing it didn't regress the reverse pairing.
        html_dir = vault.default_dirs[NodeType.source]
        html_dir.mkdir(parents=True, exist_ok=True)
        html_path = html_dir / "paper.html"
        html_path.write_text("<html><body>hi</body></html>", encoding="utf-8")
        md_companion = html_dir / "paper.md"
        md_companion.write_text("---\ntitle: paper\n---\nBody.", encoding="utf-8")

        new_slug, _, new_rel = vault.move_node("paper", dest_dir="notes")

        assert (vault.root / new_rel).exists()
        assert (vault.root / "notes" / "paper.md").exists()
        assert not md_companion.exists()

    def test_move_node_rejects_a_companion_destination_collision(self, vault):
        # A pre-existing file at the companion's own target name must
        # reject the move, not get silently overwritten.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")
        dest_dir = vault.root / "notes"
        dest_dir.mkdir(parents=True, exist_ok=True)
        colliding = dest_dir / "smith2024.svg"
        colliding.write_bytes(b"unrelated content")

        with pytest.raises(FileExistsError):
            vault.move_node(source.slug, dest_dir="notes")

        # Nothing moved -- rejected before either file was touched.
        assert vault.find_file(source.slug) is not None
        assert vault.find_file(source.slug).parent != dest_dir
        assert colliding.read_bytes() == b"unrelated content"

    def test_rename_node_rejects_a_companion_destination_collision(self, vault):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")
        colliding = source.path.parent / "a-renamed-paper.svg"
        colliding.write_bytes(b"unrelated content")

        with pytest.raises(FileExistsError):
            vault.rename_node(source.slug, "A Renamed Paper")

        assert vault.find_file(source.slug) is not None
        assert vault.find_file(source.slug).stem == "smith2024"
        assert colliding.read_bytes() == b"unrelated content"

    def test_move_node_rolls_back_the_primary_if_the_companion_rename_fails(self, vault, monkeypatch):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")
        original_primary = source.path
        original_companion = vault.find_companion(source.slug)

        real_rename = Path.rename
        call_count = {"n": 0}

        def flaky_rename(self, target):
            call_count["n"] += 1
            if call_count["n"] == 2:
                raise OSError("simulated failure renaming the companion")
            return real_rename(self, target)

        monkeypatch.setattr(Path, "rename", flaky_rename)

        with pytest.raises(OSError):
            vault.move_node(source.slug, dest_dir="notes")

        assert original_primary.exists(), "the primary must be rolled back, not left at the destination"
        assert original_companion.exists(), "the companion must never have moved"

    def test_rename_node_rolls_back_the_primary_if_the_companion_rename_fails(self, vault, monkeypatch):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")
        original_primary = source.path
        original_companion = vault.find_companion(source.slug)

        real_rename = Path.rename
        call_count = {"n": 0}

        def flaky_rename(self, target):
            call_count["n"] += 1
            if call_count["n"] == 2:
                raise OSError("simulated failure renaming the companion")
            return real_rename(self, target)

        monkeypatch.setattr(Path, "rename", flaky_rename)

        with pytest.raises(OSError):
            vault.rename_node(source.slug, "A Renamed Paper")

        assert original_primary.exists(), "the primary must be rolled back, not left at the destination"
        assert original_companion.exists(), "the companion must never have moved"


class TestDeleteNode:
    def test_deletes_a_source_companion_too(self, vault):
        # Deleting a Source must also remove its companion, not orphan it.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")
        companion = vault.find_companion(source.slug)
        assert companion is not None

        vault.delete_node(source.slug)

        assert not companion.exists()

    def test_holds_its_file_lock_for_its_whole_duration(self, vault, monkeypatch):
        # Hooks Path.unlink, not find_file() -- see TestSetNodeTypeLocking's
        # version above for why.
        import threading

        note = vault.create_note("Note A")

        lock_held_during_call = threading.Event()
        proceed = threading.Event()
        real_unlink = Path.unlink

        def blocking_unlink(self, missing_ok=False):
            lock_held_during_call.set()
            proceed.wait(timeout=2)
            return real_unlink(self, missing_ok=missing_ok)

        monkeypatch.setattr(Path, "unlink", blocking_unlink)

        t = threading.Thread(target=lambda: vault.delete_node(note.slug))
        t.start()
        assert lock_held_during_call.wait(timeout=2), "delete_node() never reached its unlink"

        key = vault._key_for(note.path)
        acquired = vault._get_lock(key).acquire(blocking=False)
        proceed.set()
        t.join()
        if acquired:
            vault._get_lock(key).release()
        assert not acquired, "delete_node() must hold this file's lock while it runs"

    def test_holds_the_html_md_target_lock_for_a_bare_html_node(self, vault, monkeypatch):
        # Before any .md companion exists, set_node_type()/ensure_md_format()
        # still lock this exact .md path (they may be the ones creating it)
        # -- delete_node() must hold it too, or the two share no lock at all
        # for the same node.
        import threading

        html_path = vault.root / "notes" / "raw.html"
        html_path.write_text("<html><body>hi</body></html>", encoding="utf-8")

        lock_held_during_call = threading.Event()
        proceed = threading.Event()
        real_unlink = Path.unlink

        def blocking_unlink(self, missing_ok=False):
            lock_held_during_call.set()
            proceed.wait(timeout=2)
            return real_unlink(self, missing_ok=missing_ok)

        monkeypatch.setattr(Path, "unlink", blocking_unlink)

        t = threading.Thread(target=lambda: vault.delete_node("raw"))
        t.start()
        assert lock_held_during_call.wait(timeout=2), "delete_node() never reached its unlink"

        key = vault._key_for(html_path.with_suffix(".md"))
        acquired = vault._get_lock(key).acquire(blocking=False)
        proceed.set()
        t.join()
        if acquired:
            vault._get_lock(key).release()
        assert not acquired, "delete_node() must hold the html-primary's .md target lock too, even before it exists"

    def test_deleting_a_chat_is_excluded_from_a_concurrent_append(self, vault, monkeypatch):
        import threading

        chat = vault.create_chat("Test Chat")

        append_started = threading.Event()
        proceed = threading.Event()
        real_save_chat_session = save_chat_session

        def blocking_save_chat_session(chat_obj, path):
            append_started.set()
            proceed.wait(timeout=2)
            return real_save_chat_session(chat_obj, path)

        monkeypatch.setattr("prismarium.services.vault.save_chat_session", blocking_save_chat_session)

        t_append = threading.Thread(target=lambda: vault.append_messages(chat.slug, []))
        t_append.start()
        assert append_started.wait(timeout=2), "append_messages() never reached its write"

        delete_done = threading.Event()

        def do_delete():
            vault.delete_node(chat.slug)
            delete_done.set()

        t_delete = threading.Thread(target=do_delete)
        t_delete.start()
        assert not delete_done.wait(timeout=0.3), (
            "delete_node() must not run concurrently with a still-in-flight append_messages()"
        )

        proceed.set()
        t_append.join(timeout=2)
        t_delete.join(timeout=2)
        assert delete_done.is_set()

    def test_reresolves_the_chat_path_after_acquiring_the_lock(self, vault, monkeypatch):
        # The dispatch check at the top of delete_node() (is this slug a
        # chat at all) runs before _chat_write_lock is acquired, and its
        # resolved path can go stale before the lock is actually granted
        # (e.g. a concurrent rename of this same chat). The path actually
        # acted on must come from a second, fresh resolve taken while the
        # lock is held, not the dispatch check's value.
        chat = vault.create_chat("Test Chat")
        real_find_sess = VaultService._find_sess
        calls_while_locked = []

        def hooked_find_sess(self, slug):
            calls_while_locked.append(self._chat_write_lock.locked())
            return real_find_sess(self, slug)

        monkeypatch.setattr(VaultService, "_find_sess", hooked_find_sess)

        vault.delete_node(chat.slug)

        assert any(calls_while_locked), (
            "delete_node() must re-resolve the chat's path while holding _chat_write_lock"
        )

class TestMoveAndRenameNodeLocking:
    def test_move_node_holds_its_file_lock_for_its_whole_duration(self, vault, monkeypatch):
        # Hooks Path.rename, not find_file() -- see TestSetNodeTypeLocking's
        # version above for why. Checks the source key; the sibling test
        # below checks the destination.
        import threading

        note = vault.create_note("Note A")

        lock_held_during_call = threading.Event()
        proceed = threading.Event()
        real_rename = Path.rename

        def blocking_rename(self, target):
            lock_held_during_call.set()
            proceed.wait(timeout=2)
            return real_rename(self, target)

        monkeypatch.setattr(Path, "rename", blocking_rename)

        t = threading.Thread(target=lambda: vault.move_node(note.slug, dest_dir="sources"))
        t.start()
        assert lock_held_during_call.wait(timeout=2), "move_node() never reached its rename"

        key = vault._key_for(note.path)
        acquired = vault._get_lock(key).acquire(blocking=False)
        proceed.set()
        t.join()
        if acquired:
            vault._get_lock(key).release()
        assert not acquired, "move_node() must hold this file's lock while it runs"

    def test_move_node_also_holds_the_destination_paths_lock(self, vault, monkeypatch):
        # The sibling test above only checks the *source* key -- this
        # proves the destination is locked too, not just asserted about
        # in a docstring. Same Path.rename hook point/reasoning.
        import threading

        note = vault.create_note("Note A")
        dest_path = vault.resolve_within_root("sources") / f"{note.slug}.md"

        lock_held_during_call = threading.Event()
        proceed = threading.Event()
        real_rename = Path.rename

        def blocking_rename(self, target):
            lock_held_during_call.set()
            proceed.wait(timeout=2)
            return real_rename(self, target)

        monkeypatch.setattr(Path, "rename", blocking_rename)

        t = threading.Thread(target=lambda: vault.move_node(note.slug, dest_dir="sources"))
        t.start()
        assert lock_held_during_call.wait(timeout=2), "move_node() never reached its rename"

        key = vault._key_for(dest_path)
        acquired = vault._get_lock(key).acquire(blocking=False)
        proceed.set()
        t.join()
        if acquired:
            vault._get_lock(key).release()
        assert not acquired, "move_node() must hold the destination path's lock too, not just the source's"

    def test_move_node_holds_the_html_md_target_lock_for_a_bare_html_node(self, vault, monkeypatch):
        # Before any .md companion exists, set_node_type()/ensure_md_format()
        # still lock this exact .md path (they may be the ones creating it)
        # -- move_node() must hold it too, or the two share no lock at all
        # for the same node.
        import threading

        html_path = vault.root / "notes" / "raw.html"
        html_path.write_text("<html><body>hi</body></html>", encoding="utf-8")

        lock_held_during_call = threading.Event()
        proceed = threading.Event()
        real_rename = Path.rename

        def blocking_rename(self, target):
            lock_held_during_call.set()
            proceed.wait(timeout=2)
            return real_rename(self, target)

        monkeypatch.setattr(Path, "rename", blocking_rename)

        t = threading.Thread(target=lambda: vault.move_node("raw", dest_dir="sources"))
        t.start()
        assert lock_held_during_call.wait(timeout=2), "move_node() never reached its rename"

        key = vault._key_for(html_path.with_suffix(".md"))
        acquired = vault._get_lock(key).acquire(blocking=False)
        proceed.set()
        t.join()
        if acquired:
            vault._get_lock(key).release()
        assert not acquired, "move_node() must hold the html-primary's .md target lock too, even before it exists"

    def test_rename_node_holds_its_file_lock_for_its_whole_duration(self, vault, monkeypatch):
        # Same Path.rename hook point and reasoning as move_node's version
        # above.
        import threading

        note = vault.create_note("Note A")

        lock_held_during_call = threading.Event()
        proceed = threading.Event()
        real_rename = Path.rename

        def blocking_rename(self, target):
            lock_held_during_call.set()
            proceed.wait(timeout=2)
            return real_rename(self, target)

        monkeypatch.setattr(Path, "rename", blocking_rename)

        t = threading.Thread(target=lambda: vault.rename_node(note.slug, "New Title"))
        t.start()
        assert lock_held_during_call.wait(timeout=2), "rename_node() never reached its rename"

        key = vault._key_for(note.path)
        acquired = vault._get_lock(key).acquire(blocking=False)
        proceed.set()
        t.join()
        if acquired:
            vault._get_lock(key).release()
        assert not acquired, "rename_node() must hold this file's lock while it runs"

    def test_renaming_a_chat_is_excluded_from_a_concurrent_append(self, vault, monkeypatch):
        import threading

        chat = vault.create_chat("Test Chat")

        append_started = threading.Event()
        proceed = threading.Event()
        real_save_chat_session = save_chat_session
        call_count = {"n": 0}

        def blocking_save_chat_session(chat_obj, path):
            # rename_node()'s own .sess branch also calls save_chat_session()
            # -- only the first call (append_messages()'s) should block, or
            # a concurrent rename_node() reaching its own call would block
            # on the same Event too and pass this test whether or not it's
            # actually excluded by a lock.
            call_count["n"] += 1
            if call_count["n"] == 1:
                append_started.set()
                proceed.wait(timeout=2)
            return real_save_chat_session(chat_obj, path)

        monkeypatch.setattr("prismarium.services.vault.save_chat_session", blocking_save_chat_session)

        t_append = threading.Thread(target=lambda: vault.append_messages(chat.slug, []))
        t_append.start()
        assert append_started.wait(timeout=2), "append_messages() never reached its write"

        rename_done = threading.Event()

        def do_rename():
            vault.rename_node(chat.slug, "New Title")
            rename_done.set()

        t_rename = threading.Thread(target=do_rename)
        t_rename.start()
        assert not rename_done.wait(timeout=0.3), (
            "rename_node() must not run concurrently with a still-in-flight append_messages()"
        )

        proceed.set()
        t_append.join(timeout=2)
        t_rename.join(timeout=2)
        assert rename_done.is_set()

    def test_rename_node_reresolves_the_chat_path_after_acquiring_the_lock(self, vault, monkeypatch):
        # Same reasoning as delete_node()'s version of this test: the
        # dispatch check's resolved path can go stale before the lock is
        # actually granted, so the path acted on must come from a second,
        # fresh resolve taken while the lock is held.
        chat = vault.create_chat("Test Chat")
        real_find_sess = VaultService._find_sess
        calls_while_locked = []

        def hooked_find_sess(self, slug):
            calls_while_locked.append(self._chat_write_lock.locked())
            return real_find_sess(self, slug)

        monkeypatch.setattr(VaultService, "_find_sess", hooked_find_sess)

        vault.rename_node(chat.slug, "New Title")

        assert any(calls_while_locked), (
            "rename_node() must re-resolve the chat's path while holding _chat_write_lock"
        )

    def test_create_chat_is_excluded_from_a_concurrent_rename(self, vault, monkeypatch):
        # create_chat() picks its slug via unique_slug() (a listing scan)
        # and previously wrote its .sess with no lock at all -- a
        # concurrent rename_node()/delete_node() chat branch (both
        # _chat_write_lock-guarded) could otherwise race it.
        import threading

        chat = vault.create_chat("Existing Chat")

        rename_started = threading.Event()
        proceed = threading.Event()
        real_save_chat_session = save_chat_session
        call_count = {"n": 0}

        def blocking_save_chat_session(chat_obj, path):
            # create_chat() calls this same function -- only the first call
            # (rename_node()'s) should block, or create_chat()'s own call
            # would block on this mock directly and pass this test whether
            # or not it's actually excluded by a lock (see the sibling
            # test_renaming_a_chat_is_excluded_from_a_concurrent_append,
            # which hit the identical trap first).
            call_count["n"] += 1
            if call_count["n"] == 1:
                rename_started.set()
                proceed.wait(timeout=2)
            return real_save_chat_session(chat_obj, path)

        monkeypatch.setattr("prismarium.services.vault.save_chat_session", blocking_save_chat_session)

        t_rename = threading.Thread(target=lambda: vault.rename_node(chat.slug, "Renamed"))
        t_rename.start()
        assert rename_started.wait(timeout=2), "rename_node() never reached its write"

        create_done = threading.Event()

        def do_create():
            vault.create_chat("New Chat")
            create_done.set()

        t_create = threading.Thread(target=do_create)
        t_create.start()
        assert not create_done.wait(timeout=0.3), (
            "create_chat() must not run concurrently with a still-in-flight rename_node()"
        )

        proceed.set()
        t_rename.join(timeout=2)
        t_create.join(timeout=2)
        assert create_done.is_set()

    def test_rename_node_failed_write_does_not_leave_a_truncated_file(self, vault, monkeypatch):
        note = vault.create_note("Note A", "original body")

        original_write_text = Path.write_text

        def boom(self, data, encoding=None):
            original_write_text(self, "", encoding=encoding)
            raise OSError("disk full")

        monkeypatch.setattr(Path, "write_text", boom)
        with pytest.raises(OSError):
            vault.rename_node(note.slug, "New Title")

        # A failure this late rolls back the whole rename, not just the tmp
        # file -- otherwise the note ends up silently renamed with its OLD
        # title despite the caller getting an exception, and the caller's
        # own sync broadcast (which assumes "exception means nothing
        # changed") never fires.
        remaining = list(vault.root.rglob("*.md"))
        assert len(remaining) == 1
        assert remaining[0] == note.path, "the rename must be rolled back, not left at the new path"
        assert "original body" in remaining[0].read_text(encoding="utf-8")

    def test_rename_node_rolls_back_the_companion_too_if_the_metadata_write_fails(self, vault, monkeypatch):
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")
        original_primary = source.path
        original_companion = vault.find_companion(source.slug)

        original_write_text = Path.write_text

        def boom(self, data, encoding=None):
            original_write_text(self, "", encoding=encoding)
            raise OSError("disk full")

        monkeypatch.setattr(Path, "write_text", boom)
        with pytest.raises(OSError):
            vault.rename_node(source.slug, "A Renamed Paper")

        assert original_primary.exists(), "the primary must be rolled back, not left at the new name"
        assert original_companion.exists(), "the companion must be rolled back too, not left at the new name"


class TestPerFileLockIsolation:
    def test_a_slow_companion_extraction_on_one_source_does_not_block_an_edit_on_another(
        self, vault, monkeypatch
    ):
        # The actual point of per-file locking, not just same-file
        # serialization (already covered elsewhere): source A's multi-
        # second extraction must not stall an unrelated edit to source B.
        # Every wait below is timeout-bounded, so this fails cleanly
        # against the old single global lock rather than hanging --
        # t_b.join(timeout=2) returns with is_alive() still True.
        import threading

        source_a = vault.create_source_from_citekey(
            "smith2024", "Source A", "", zotero_key="AAA111", authors=[], tags=[],
        )
        source_b = vault.create_source_from_citekey(
            "jones2024", "Source B", "original body", zotero_key="BBB222", authors=[], tags=[],
        )

        extraction_started = threading.Event()
        extraction_may_finish = threading.Event()

        def blocking_pdf_bytes_to_md(data):
            extraction_started.set()
            extraction_may_finish.wait(timeout=2)
            return "extracted text"

        monkeypatch.setattr("prismarium.services.vault.pdf_bytes_to_md", blocking_pdf_bytes_to_md)

        t_a = threading.Thread(
            target=lambda: vault.attach_source_companion(source_a.slug, "paper.pdf", b"pdf bytes")
        )
        t_a.start()
        assert extraction_started.wait(timeout=2), "source A's extraction never started"

        edit_started = threading.Event()

        def edit_b():
            edit_started.set()
            vault.update_source_bibliographic_fields(source_b.slug, journal="Updated Journal")

        t_b = threading.Thread(target=edit_b)
        t_b.start()
        assert edit_started.wait(timeout=2), "source B's edit thread never started"
        t_b.join(timeout=2)
        assert not t_b.is_alive(), (
            "an edit to an unrelated source must not block on source A's still-in-flight extraction"
        )
        assert vault.get_source(source_b.slug).journal == "Updated Journal"

    def test_waiting_on_a_busy_per_file_lock_does_not_block_an_unrelated_write_by_path(self, vault, monkeypatch):
        # move_node()/rename_node()/write_by_path() all also hold
        # _citekey_create_lock (a single, process-wide lock). Acquiring it
        # *before* a per-file lock that's already held by someone else
        # (here, a slow extraction) would hold it for however long that
        # wait takes, stalling every unrelated write_by_path/manual-create
        # across the vault for the same window -- the exact cross-file
        # contention per-file locking exists to remove.
        import threading

        source_a = vault.create_source_from_citekey(
            "smith2024", "Source A", "", zotero_key="AAA111", authors=[], tags=[],
        )

        extraction_started = threading.Event()
        extraction_may_finish = threading.Event()

        def blocking_pdf_bytes_to_md(data):
            extraction_started.set()
            extraction_may_finish.wait(timeout=2)
            return "extracted text"

        monkeypatch.setattr("prismarium.services.vault.pdf_bytes_to_md", blocking_pdf_bytes_to_md)

        t_extract = threading.Thread(
            target=lambda: vault.attach_source_companion(source_a.slug, "paper.pdf", b"pdf bytes")
        )
        t_extract.start()
        assert extraction_started.wait(timeout=2), "source A's extraction never started"

        move_reached_lock_wait = threading.Event()

        def do_move():
            move_reached_lock_wait.set()
            vault.move_node(source_a.slug, dest_dir="notes")

        t_move = threading.Thread(target=do_move)
        t_move.start()
        assert move_reached_lock_wait.wait(timeout=2), "move_node() thread never started"

        write_done = threading.Event()

        def do_write():
            vault.write_by_path("unrelated/other.md", "hello")
            write_done.set()

        t_write = threading.Thread(target=do_write)
        t_write.start()
        assert write_done.wait(timeout=1), (
            "an unrelated write_by_path() must not block behind move_node()'s wait "
            "for source A's still-busy per-file lock"
        )

        extraction_may_finish.set()
        t_extract.join(timeout=2)
        t_move.join(timeout=2)
        t_write.join(timeout=2)
        assert vault.get_source(source_a.slug).body == "extracted text"

    def test_a_failed_multi_key_acquisition_releases_locks_already_acquired(self, vault, monkeypatch):
        # delete_node() on a Source with a companion needs two keys
        # (primary + companion). If acquiring the second one ever raised,
        # the first must not stay held forever.
        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        vault.attach_source_companion(source.slug, "figure.svg", b"<svg></svg>")

        real_get_lock = VaultService._get_lock
        call_count = {"n": 0}

        class _FlakyLock:
            def __init__(self, real_lock):
                self._real = real_lock

            def acquire(self, blocking=True):
                call_count["n"] += 1
                if call_count["n"] == 2:
                    raise RuntimeError("simulated acquire failure")
                return self._real.acquire(blocking=blocking)

            def release(self):
                return self._real.release()

        def patched_get_lock(self, key):
            return _FlakyLock(real_get_lock(self, key))

        monkeypatch.setattr(VaultService, "_get_lock", patched_get_lock)

        with pytest.raises(RuntimeError, match="simulated acquire failure"):
            vault.delete_node(source.slug)

        # The first lock acquired before the second one raised must have
        # been released -- a fresh (still-patched) acquire of it, this
        # time as the 3rd call overall, must not artificially fail and
        # must succeed non-blocking if the real lock underneath is free.
        primary_key = vault._key_for(source.path)
        acquired = patched_get_lock(vault, primary_key).acquire(blocking=False)
        assert acquired, "the first lock must be released, not left held, after the second acquire failed"
        real_get_lock(vault, primary_key).release()

    def test_a_compound_slug_that_decodes_through_dotdot_gets_the_same_key_as_the_bare_slug(self, vault):
        # See _key_for()'s docstring for why this must hold.
        note = vault.create_note("Foo")
        path_plain = vault._find_md(note.slug)
        compound_slug = f"notes--..--notes--{note.slug}"
        path_compound = vault._find_md(compound_slug)
        assert path_compound is not None, "test setup: compound slug must resolve to the same file"
        assert vault._key_for(path_plain) == vault._key_for(path_compound), (
            "two slug spellings for the identical physical file must produce the same lock key"
        )

    def test_key_for_does_not_raise_for_a_file_reached_through_a_symlinked_dir(self, vault, tmp_path):
        # iter_files() walks with os.walk(followlinks=True), so a symlinked
        # directory is a real, previously-working way to reach a vault
        # file -- .resolve() on such a path lands outside self.root, and
        # relative_to(self.root) raised ValueError for exactly this case.
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "linked.md").write_text("---\ntype: note\n---\ncontent", encoding="utf-8")
        (vault.root / "notes" / "shared").symlink_to(outside)

        path = vault._find_md("linked")
        assert path is not None, "test setup: symlinked file must be found by the walk"
        vault._key_for(path)  # must not raise

    def test_a_concurrent_move_between_resolve_and_lock_is_picked_up_by_the_retry(self, vault, monkeypatch):
        # Forces _locked_path()'s resolve-then-lock window open: the first,
        # unlocked resolve returns the pre-move path, a real move_node()
        # actually runs and completes before the lock is even acquired,
        # and the edit must still land on the file's new location.
        import threading

        source = vault.create_source_from_citekey(
            "smith2024", "A Great Paper", "body", zotero_key="ABC123", authors=[], tags=[],
        )
        original_path = source.path

        real_find_md = VaultService._find_md
        call_count = {"n": 0}
        move_done = threading.Event()

        def hooked_find_md(self, slug):
            call_count["n"] += 1
            if call_count["n"] == 1:
                # This is the unlocked resolve -- return the stale path,
                # but only after the move has actually completed.
                mover.start()
                assert move_done.wait(timeout=2), "move_node() never finished"
                return original_path
            return real_find_md(self, slug)

        monkeypatch.setattr(VaultService, "_find_md", hooked_find_md)

        def do_move():
            vault.move_node(source.slug, dest_dir="notes")
            move_done.set()

        mover = threading.Thread(target=do_move)

        updated = vault.update_source_bibliographic_fields(source.slug, journal="New Journal")
        mover.join(timeout=2)

        assert updated.journal == "New Journal"
        assert updated.path != original_path, "test setup: the source should have actually moved"
        assert not original_path.exists(), "the stale pre-move path must not have been resurrected"
        assert updated.path.exists()
        assert updated.path.read_text(encoding="utf-8").count("New Journal") == 1


class TestCreateDirRejectsPathTraversal:
    def test_absolute_path_is_rejected(self, vault, tmp_path):
        outside = tmp_path / "outside"

        with pytest.raises(ValueError):
            vault.create_dir(str(outside))

        assert not outside.exists()

    def test_dotdot_path_is_still_rejected(self, vault):
        with pytest.raises(ValueError):
            vault.create_dir("../../escaped")

    def test_relative_path_still_creates_the_dir(self, vault):
        vault.create_dir("notes/subdir")

        assert (vault.root / "notes" / "subdir").is_dir()
