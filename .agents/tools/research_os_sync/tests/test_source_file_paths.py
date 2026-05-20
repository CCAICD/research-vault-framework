"""
Tests for portable / resolved source-file path conversion.

Run from vault root::

    python -m unittest discover .agents/tools/research_os_sync/tests -v
"""

import sys
import unittest
from pathlib import Path

# Make the scripts directory importable
SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from source_file_paths import (            # noqa: E402
    make_portable_from_bibtex_file,
    make_portable_from_source_path,
    resolve_source_file,
    PORTABLE_VAR,
)


# Canonical test storage root (forward slashes)
_ZSD = "D:/Zotero/storage"


class TestMakePortableFromBibtexFile(unittest.TestCase):
    """Raw BibTeX ``file`` field → portable path."""

    def test_windows_absolute_to_portable(self):
        """A real Windows absolute path under storage → portable."""
        raw = (
            r"D:\Zotero\storage\ABC123\paper.pdf"
            r"; D:\Zotero\storage\ABC123\paper.pdf:application/pdf"
        )
        result = make_portable_from_bibtex_file(raw, _ZSD)
        self.assertEqual(result, "${ZOTERO_STORAGE_DIR}/ABC123/paper.pdf")

    def test_bbt_paired_path_to_portable(self):
        """Better-BibTeX paired path (Zotero 7 style) → portable."""
        raw = (
            r"C:\Users\foo\Zotero\storage\KEY\paper.pdf"
            r"; C:\Users\foo\Zotero\storage\KEY\paper.pdf:application/pdf"
        )
        mappings = [
            {"from": r"C:\Users\foo\Zotero\storage", "to": _ZSD},
        ]
        result = make_portable_from_bibtex_file(raw, _ZSD, mappings)
        self.assertEqual(result, "${ZOTERO_STORAGE_DIR}/KEY/paper.pdf")

    def test_empty_or_none_returns_none(self):
        """Empty / missing file field → None."""
        self.assertIsNone(make_portable_from_bibtex_file("", _ZSD))
        self.assertIsNone(make_portable_from_bibtex_file("", _ZSD, []))

    def test_no_storage_dir_returns_none(self):
        """When zotero_storage_dir is None or empty → None."""
        self.assertIsNone(
            make_portable_from_bibtex_file(r"D:\Zotero\storage\K\f.pdf", "")
        )


class TestMakePortableFromSourcePath(unittest.TestCase):
    """YAML ``source_file`` value → portable path (migration preview)."""

    def test_already_portable__unchanged(self):
        portable, cat = make_portable_from_source_path(
            "${ZOTERO_STORAGE_DIR}/KEY/file.pdf", _ZSD,
        )
        self.assertEqual(portable, "${ZOTERO_STORAGE_DIR}/KEY/file.pdf")
        self.assertEqual(cat, "already_portable")

    def test_absolute_under_storage__convertible(self):
        portable, cat = make_portable_from_source_path(
            r"D:\Zotero\storage\KEY\file.pdf", _ZSD,
        )
        self.assertEqual(portable, "${ZOTERO_STORAGE_DIR}/KEY/file.pdf")
        self.assertEqual(cat, "convertible")

    def test_absolute_with_mapping__convertible(self):
        mappings = [
            {"from": r"C:\Users\foo\Zotero\storage", "to": _ZSD},
        ]
        portable, cat = make_portable_from_source_path(
            r"C:\Users\foo\Zotero\storage\KEY\file.pdf", _ZSD, mappings,
        )
        self.assertEqual(portable, "${ZOTERO_STORAGE_DIR}/KEY/file.pdf")
        self.assertEqual(cat, "convertible")

    def test_outside_storage__returns_none(self):
        portable, cat = make_portable_from_source_path(
            r"C:\Other\path\paper.pdf", _ZSD,
        )
        self.assertIsNone(portable)
        self.assertEqual(cat, "outside_zotero_storage")

    def test_missing_or_empty__returns_none(self):
        portable, cat = make_portable_from_source_path("", _ZSD)
        self.assertIsNone(portable)
        self.assertEqual(cat, "missing_or_empty")

        portable, cat = make_portable_from_source_path("   ", _ZSD)
        self.assertIsNone(portable)
        self.assertEqual(cat, "missing_or_empty")

    def test_forward_slashed_already_portable(self):
        """Portable with forward slashes is recognised regardless of platform."""
        portable, cat = make_portable_from_source_path(
            "${ZOTERO_STORAGE_DIR}/ABC/file.pdf", _ZSD,
        )
        self.assertEqual(cat, "already_portable")


class TestResolveSourceFile(unittest.TestCase):
    """Portable or absolute → real absolute path."""

    def test_portable_to_resolved(self):
        resolved = resolve_source_file(
            "${ZOTERO_STORAGE_DIR}/ABC/file.pdf", _ZSD,
        )
        self.assertIsNotNone(resolved)
        # resolved should be a real absolute path (platform-native)
        p = Path(resolved)
        self.assertTrue(p.is_absolute())
        self.assertEqual(p.name, "file.pdf")

    def test_absolute_passthrough(self):
        resolved = resolve_source_file(
            r"D:\Zotero\storage\ABC\file.pdf", _ZSD,
        )
        self.assertIsNotNone(resolved)
        self.assertTrue(Path(resolved).is_absolute())

    def test_portable_with_mappings(self):
        mappings = [
            {"from": "D:/Zotero/storage", "to": "E:/Sync/zotero/storage"},
        ]
        resolved = resolve_source_file(
            "${ZOTERO_STORAGE_DIR}/KEY/paper.pdf", _ZSD, mappings,
        )
        self.assertIsNotNone(resolved)
        self.assertIn("E:/Sync/zotero/storage", resolved.replace("\\", "/"))

    def test_empty_returns_none(self):
        self.assertIsNone(resolve_source_file("", _ZSD))


if __name__ == "__main__":
    unittest.main()
