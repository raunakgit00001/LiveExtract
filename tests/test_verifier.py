"""
Unit tests for the live integrity verification engine (verify_destination).
"""

import unittest
import tempfile
import shutil
from pathlib import Path

from tests.make_test_archive import write_sample_zip_file
from liveextract.core.manifest import generate_manifest_from_zip
from liveextract.client.stream_client import StreamClient
from liveextract.core.verifier import verify_destination


class TestVerifier(unittest.TestCase):
    def setUp(self):
        self.temp_root = Path(tempfile.mkdtemp())
        self.zip_file = self.temp_root / "test_verify.zip"
        write_sample_zip_file(self.zip_file, num_files=6, file_size_kb=16)

        self.dest_dir = self.temp_root / "extracted"
        self.manifest = generate_manifest_from_zip(self.zip_file)

        # Perform initial extraction
        client = StreamClient()
        res = client.extract_from_manifest(
            manifest=self.manifest,
            archive_source=str(self.zip_file),
            target_dir=self.dest_dir,
        )
        self.assertEqual(res["status"], "completed")

    def tearDown(self):
        shutil.rmtree(self.temp_root, ignore_errors=True)

    def test_verify_intact_destination(self):
        report = verify_destination(self.dest_dir, archive_source=str(self.zip_file))
        self.assertTrue(report.is_valid)
        self.assertEqual(len(report.missing_files), 0)
        self.assertEqual(len(report.corrupted_files), 0)
        self.assertGreater(len(report.intact_files), 0)
        self.assertEqual(report.failure_summary, "All files intact and verified.")

    def test_verify_detects_missing_file(self):
        # Delete one file
        target_files = [p for p in self.dest_dir.rglob("*") if p.is_file() and not p.name.startswith(".")]
        self.assertGreater(len(target_files), 0)
        deleted = target_files[0]
        deleted.unlink()

        report = verify_destination(self.dest_dir, archive_source=str(self.zip_file))
        self.assertFalse(report.is_valid)
        self.assertEqual(len(report.missing_files), 1)
        self.assertIn("1 missing", report.failure_summary)

    def test_verify_detects_corrupted_file(self):
        # Corrupt one file
        target_files = [p for p in self.dest_dir.rglob("*") if p.is_file() and not p.name.startswith(".")]
        self.assertGreater(len(target_files), 0)
        corrupted = target_files[0]
        corrupted.write_bytes(b"\x00" * corrupted.stat().st_size)

        report = verify_destination(self.dest_dir, archive_source=str(self.zip_file))
        self.assertFalse(report.is_valid)
        self.assertEqual(len(report.corrupted_files), 1)
        self.assertIn("1 corrupted", report.failure_summary)

    def test_verify_progress_callback(self):
        events = []

        def cb(progress):
            events.append(progress)

        report = verify_destination(self.dest_dir, archive_source=str(self.zip_file), progress_cb=cb)
        self.assertTrue(report.is_valid)
        self.assertGreater(len(events), 0)
        self.assertEqual(events[-1].percent, 100.0)


if __name__ == "__main__":
    unittest.main()
