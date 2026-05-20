"""
Tests for vault-wide filename collision detection and resolution.

Run from vault root::

    python -m unittest discover .agents/tools/research_os_sync/tests -v
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from file_router import (                 # noqa: E402
    resolve_filename_collision,
    detect_basename_conflicts,
    FilenameCollisionError,
    generate_filename,
)


class TestResolveFilenameCollision(unittest.TestCase):
    """Deterministic three-tier fallback for filename conflicts."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.target_dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    # -- helpers ----------------------------------------------------------

    def _mkfile(self, name: str, citation_key: str = "") -> Path:
        """Create a minimal source Markdown under *target_dir*."""
        p = self.target_dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        frontmatter = ""
        if citation_key:
            frontmatter = (
                f"---\ncitation_key: {citation_key}\ntitle: Test\n---\n\n# Test\n"
            )
        else:
            frontmatter = "---\ntitle: Test\n---\n\n# Test\n"
        p.write_text(frontmatter, encoding="utf-8")
        return p

    def _registry(self, **pairs):
        """Build a minimal file-registry dict.

        Each kwarg is ``citation_key="relative/path/to/file.md"``.
        """
        reg = {}
        for ck, rel_path in pairs.items():
            reg[ck] = {
                "citation_key": ck,
                "id": ck.lower(),
                "markdown_path": rel_path,
                "title": "Test Title",
                "year": "2023",
                "authors": ["Test Author"],
            }
        return reg

    # -- tests ------------------------------------------------------------

    def test_no_collision__returns_original(self):
        """Default filename has no conflicts anywhere → returned as-is."""
        reg = self._registry(ck1="01_Sources/01_papers_0003/Other Paper.md")
        result = resolve_filename_collision(
            "Heagy 2017 - Framework.md",
            target_dir=self.target_dir,
            citation_key="heagy2017",
            entry_id="heagy2017",
            registry=reg,
            vault_root=self.target_dir,  # unrelated tree
        )
        self.assertEqual(result, "Heagy 2017 - Framework.md")

    def test_registry_same_stem_different_key__appends_citation_key(self):
        """Registry has same stem with different citation_key → [citation_key]."""
        reg = self._registry(
            ck1="01_Sources/01_papers_0001/Heagy 2017 - Framework.md",
        )
        result = resolve_filename_collision(
            "Heagy 2017 - Framework.md",
            target_dir=self.target_dir,
            citation_key="heagyDifferent",
            entry_id="heagydifferent",
            registry=reg,
            vault_root=self.target_dir,
        )
        self.assertEqual(
            result, "Heagy 2017 - Framework [heagyDifferent].md",
        )

    def test_registry_same_stem_same_citation_key__not_a_collision(self):
        """Same stem but same citation_key → treated as self, not conflict."""
        reg = self._registry(
            heagy2017="01_Sources/01_papers_0001/Heagy 2017 - Framework.md",
        )
        result = resolve_filename_collision(
            "Heagy 2017 - Framework.md",
            target_dir=self.target_dir,
            citation_key="heagy2017",
            entry_id="heagy2017",
            registry=reg,
            vault_root=self.target_dir,
        )
        self.assertEqual(result, "Heagy 2017 - Framework.md")

    def test_disk_same_name_different_key__appends_citation_key(self):
        """File exists on disk in target_dir with different citation_key → conflict."""
        self._mkfile("Heagy 2017 - Framework.md", citation_key="otherKey")
        result = resolve_filename_collision(
            "Heagy 2017 - Framework.md",
            target_dir=self.target_dir,
            citation_key="heagy2017",
            entry_id="heagy2017",
            registry=None,
            vault_root=self.target_dir,
        )
        self.assertEqual(
            result, "Heagy 2017 - Framework [heagy2017].md",
        )

    def test_disk_same_name_no_frontmatter__treated_as_conflict(self):
        """File exists on disk but no YAML frontmatter → conservative: conflict."""
        self._mkfile("Heagy 2017 - Framework.md", citation_key="")
        result = resolve_filename_collision(
            "Heagy 2017 - Framework.md",
            target_dir=self.target_dir,
            citation_key="heagy2017",
            entry_id="heagy2017",
            registry=None,
            vault_root=self.target_dir,
        )
        self.assertEqual(
            result, "Heagy 2017 - Framework [heagy2017].md",
        )

    def test_double_collision__appends_id(self):
        """[citation_key] variant also collides → [id] suffix."""
        # Setup: both default stem and [ck] variant exist (different keys)
        self._mkfile("Heagy 2017 - Framework.md", citation_key="other1")
        self._mkfile(
            "Heagy 2017 - Framework [heagyDiff].md", citation_key="other2",
        )
        result = resolve_filename_collision(
            "Heagy 2017 - Framework.md",
            target_dir=self.target_dir,
            citation_key="heagyDiff",
            entry_id="heagydifferentid",
            registry=None,
            vault_root=self.target_dir,
        )
        self.assertEqual(
            result, "Heagy 2017 - Framework [heagydifferentid].md",
        )

    def test_triple_collision__raises_error(self):
        """All three strategies exhausted → FilenameCollisionError."""
        self._mkfile("Heagy 2017 - Framework.md", citation_key="other1")
        self._mkfile(
            "Heagy 2017 - Framework [heagyDiff].md", citation_key="other2",
        )
        self._mkfile(
            "Heagy 2017 - Framework [heagydifferentid].md", citation_key="other3",
        )
        with self.assertRaises(FilenameCollisionError):
            resolve_filename_collision(
                "Heagy 2017 - Framework.md",
                target_dir=self.target_dir,
                citation_key="heagyDiff",
                entry_id="heagydifferentid",
                registry=None,
                vault_root=self.target_dir,
            )

    def test_sanitizes_special_chars_in_suffix(self):
        """Citation keys with special chars are sanitised in the suffix."""
        reg = self._registry(
            ck1="01_Sources/01_papers_0001/Heagy 2017 - Framework.md",
        )
        result = resolve_filename_collision(
            "Heagy 2017 - Framework.md",
            target_dir=self.target_dir,
            citation_key="heagy:Framework/Simulation*Inversion?2017",
            entry_id="heagyframeworksimulationinversion2017",
            registry=reg,
            vault_root=self.target_dir,
        )
        # Colons, slashes, asterisks, question marks stripped
        self.assertNotIn(":", result)
        self.assertNotIn("/", result)
        self.assertNotIn("*", result)
        self.assertNotIn("?", result)


class TestDetectBasenameConflicts(unittest.TestCase):
    """Vault-wide basename conflict detection (dry-run only)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self.tmp.name)
        # Minimal 01_Sources structure
        self.src = self.vault / "01_Sources"
        self.src.mkdir(parents=True, exist_ok=True)
        (self.src / "01_papers_0001").mkdir(parents=True, exist_ok=True)
        (self.src / "01_papers_0002").mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _mk_md(self, rel_path: str, citation_key: str, title: str = "Test",
               authors: str = "Author"):
        p = self.vault / rel_path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            f"---\ncitation_key: {citation_key}\nid: {citation_key.lower()}\n"
            f"title: {title}\nyear: '2023'\nauthors:\n- {authors}\n---\n\n# Test\n",
            encoding="utf-8",
        )

    def _registry_from_vault(self):
        """Quick registry from filesystem — only what the test needs."""
        reg = {}
        for md in self.src.rglob("*.md"):
            from yaml_normalizer import read_frontmatter
            fm = read_frontmatter(md)
            if fm:
                ck = fm.get("citation_key", "")
                if ck:
                    reg[ck] = {
                        "citation_key": ck,
                        "id": fm.get("id", ""),
                        "markdown_path": str(md.relative_to(self.vault)),
                        "title": fm.get("title", ""),
                        "year": fm.get("year", ""),
                        "authors": fm.get("authors", []),
                    }
        return reg

    def test_no_conflicts__empty_results(self):
        """Two files with different stems → zero conflicts."""
        self._mk_md(
            "01_Sources/01_papers_0001/Heagy 2017 - A Framework for Simulation.md",
            "heagy2017",
            title="A Framework for Simulation",
        )
        self._mk_md(
            "01_Sources/01_papers_0001/Brantut 2013 - Time-Dependent Cracking Review.md",
            "brantut2013",
            title="Time-Dependent Cracking Review",
        )
        reg = self._registry_from_vault()
        result = detect_basename_conflicts(reg, self.vault)
        self.assertEqual(len(result["actual_stem_conflicts"]), 0)
        self.assertEqual(len(result["generated_stem_conflicts"]), 0)

    def test_actual_stem_conflict_different_buckets(self):
        """Same stem across buckets with different citation keys → actual conflict."""
        self._mk_md(
            "01_Sources/01_papers_0001/Chen 2023 - Title.md",
            "chen2023a",
        )
        self._mk_md(
            "01_Sources/01_papers_0002/Chen 2023 - Title.md",
            "chen2023b",
        )
        reg = self._registry_from_vault()
        result = detect_basename_conflicts(reg, self.vault)
        self.assertIn("Chen 2023 - Title", result["actual_stem_conflicts"])
        self.assertEqual(
            len(result["actual_stem_conflicts"]["Chen 2023 - Title"]), 2,
        )

    def test_actual_stem_same_citation_key__not_a_conflict(self):
        """Same stem and same citation key → NOT reported as conflict."""
        # This scenario shouldn't happen in practice but if it does
        # (e.g. symlinks), len(keys)==1 → not reported.
        self._mk_md(
            "01_Sources/01_papers_0001/Heagy 2017 - Framework.md",
            "heagy2017",
        )
        self._mk_md(
            "01_Sources/01_papers_0002/Heagy 2017 - Framework.md",
            "heagy2017",
        )
        reg = self._registry_from_vault()
        result = detect_basename_conflicts(reg, self.vault)
        # Same key → only one distinct key → NOT a conflict
        self.assertNotIn(
            "Heagy 2017 - Framework", result["actual_stem_conflicts"],
        )

    def test_generated_stem_conflict(self):
        """Two entries whose default generated filename would collide."""
        self._mk_md(
            "01_Sources/01_papers_0001/Author 2020 - Short Title.md",
            "author2020a",
            title="Short Title",
            authors="Author",
        )
        self._mk_md(
            "01_Sources/01_papers_0002/Author 2020 - Short Title.md",
            "author2020b",
            title="Short Title",
            authors="Author",
        )
        reg = self._registry_from_vault()
        result = detect_basename_conflicts(reg, self.vault)
        gen_conflicts = result["generated_stem_conflicts"]
        # Same authors + year + title → same generated stem
        self.assertGreaterEqual(len(gen_conflicts), 1)


if __name__ == "__main__":
    unittest.main()
