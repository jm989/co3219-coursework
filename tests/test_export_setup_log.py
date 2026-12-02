"""Protect the shared history when exporting upload snapshots."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import export_setup_log as exporter


class ExportSetupLogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / "repo"
        self.root.mkdir()
        self.destination = self.root.parent / "upload" / "coursework-setup-log.md"
        self.commit = "a" * 40
        self.body = "# Shared history\n\n## Entry\nVerified result.\n"
        self.calls = []
        self.patch_root = patch.object(exporter, "ROOT", self.root)
        self.patch_git = patch.object(exporter, "git", self.git)
        self.patch_root.start()
        self.patch_git.start()
        self.addCleanup(self.patch_root.stop)
        self.addCleanup(self.patch_git.stop)

    def git(self, *args):
        self.calls.append(args)
        if args == ("rev-parse", "--verify", "origin/main^{commit}"):
            return self.commit + "\n"
        if args == ("show", f"{self.commit}:{exporter.LOG}"):
            return self.body
        raise AssertionError(f"Unexpected Git operation: {args}")

    def test_exports_remote_main_with_provenance_and_allows_refresh(self):
        exporter.export(self.destination)
        match = exporter.MARKER.match(self.destination.read_text())
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), self.commit)
        self.assertEqual(self.destination.read_text()[match.end():], self.body)
        exporter.export(self.destination)
        self.assertTrue(self.destination.read_text().endswith(self.body))

    def test_legacy_log_is_preserved_until_explicitly_replaced(self):
        self.destination.parent.mkdir()
        self.destination.write_text("Unmerged contributor notes\n")
        with self.assertRaisesRegex(ValueError, "Reconcile"):
            exporter.export(self.destination)
        self.assertEqual(self.destination.read_text(), "Unmerged contributor notes\n")
        exporter.export(self.destination, replace_existing=True)
        self.assertTrue(self.destination.read_text().endswith(self.body))

    def test_locally_edited_snapshot_is_preserved(self):
        exporter.export(self.destination)
        edited = self.destination.read_text() + "\nSiji's pending result\n"
        self.destination.write_text(edited)
        with self.assertRaisesRegex(ValueError, "local edits"):
            exporter.export(self.destination)
        self.assertEqual(self.destination.read_text(), edited)

    def test_cannot_overwrite_repository_log(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            exporter.export(self.root / exporter.LOG)
        self.assertEqual(self.calls, [])

    def test_local_edit_detection_uses_original_source_revision(self):
        old_commit = "b" * 40
        old_body = "# Older merged history\n"
        self.destination.parent.mkdir()
        self.destination.write_text(
            f"<!-- CO3219 setup-log snapshot; commit={old_commit}; exported=2026-12-01T00:00:00+00:00 -->\n\n"
            + old_body
        )
        current_git = self.git
        def git_with_history(*args):
            if args == ("show", f"{old_commit}:{exporter.LOG}"):
                return old_body
            return current_git(*args)
        with patch.object(exporter, "git", git_with_history):
            exporter.export(self.destination)
        self.assertTrue(self.destination.read_text().endswith(self.body))


if __name__ == "__main__":
    unittest.main()
