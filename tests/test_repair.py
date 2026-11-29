"""
Unit tests for archive repair and folder matching engine.
"""

import unittest
import tempfile
import shutil
from pathlib import Path

from tests.make_test_archive import write_sample_zip_file
from liveextract.core.manifest import generate_manifest_from_zip
from liveextract.client.stream_client import StreamClient
from liveextract.core.repair import check_link_folder_match, prepare_repair
from liveextract.core.verifier import verify_destination


class TestRepairEngine(unittest.TestCase):
    def setUp(self):
        self.temp_root = Path(tempfile.mkdtemp())
        self.zip_a = self.temp_root / "archive_a.zip"
        self.zip_b = self.temp_root / "archive_b.zip"

        write_sample_zip_file(self.zip_a, num_files=6, file_size_kb=8)

        # Create a completely different archive B with different file paths
        import zipfile
        with zipfile.ZipFile(self.zip_b, "w") as zf:
            zf.writestr("unrelated/video.mp4", b"video data here")
            zf.writestr("unrelated/audio.ogg", b"audio data here")

        self.folder_a = self.temp_root / "extracted_a"

        # Extract archive A into folder_a
        client = StreamClient()
        manifest_a = generate_manifest_from_zip(self.zip_a)
        client.extract_from_manifest(
            manifest=manifest_a,
            archive_source=str(self.zip_a),
            target_dir=self.folder_a,
        )

    def tearDown(self):
        shutil.rmtree(self.temp_root, ignore_errors=True)

    def test_check_link_folder_match_identical(self):
        is_match, res, expected = check_link_folder_match(self.folder_a, str(self.zip_a))
        self.assertTrue(is_match)
        self.assertGreaterEqual(res.confidence, 0.9)
        self.assertGreater(res.matched_names, 0)
        self.assertEqual(res.matched_names, res.total_folder_files)

    def test_check_link_folder_match_mismatched_archive(self):
        # Folder A contains files from archive A; check against archive B
        is_match, res, expected = check_link_folder_match(self.folder_a, str(self.zip_b))
        self.assertFalse(is_match)
        self.assertEqual(res.matched_names, 0)
        self.assertEqual(res.confidence, 0.0)
        self.assertIn("Mismatch", res.message)

    def test_check_link_folder_match_empty_folder(self):
        empty_folder = self.temp_root / "empty"
        empty_folder.mkdir()
        is_match, res, expected = check_link_folder_match(empty_folder, str(self.zip_a))
        self.assertTrue(is_match)
        self.assertEqual(res.total_folder_files, 0)

    def test_repair_missing_and_corrupted_files(self):
        # 1. Manually corrupt one file and delete another
        target_files = [p for p in self.folder_a.rglob("*") if p.is_file() and not p.name.startswith(".")]
        self.assertGreaterEqual(len(target_files), 2)

        file_to_delete = target_files[0]
        file_to_corrupt = target_files[1]

        rel_deleted = file_to_delete.relative_to(self.folder_a).as_posix()
        rel_corrupted = file_to_corrupt.relative_to(self.folder_a).as_posix()

        file_to_delete.unlink()
        file_to_corrupt.write_bytes(b"\x00" * file_to_corrupt.stat().st_size)

        # 2. Check folder match succeeds
        is_match, match_res, expected_table = check_link_folder_match(self.folder_a, str(self.zip_a))
        self.assertTrue(is_match)

        # 3. Verification finds 1 missing and 1 corrupted
        report = verify_destination(self.folder_a, archive_source=str(self.zip_a))
        self.assertFalse(report.is_valid)
        self.assertEqual(len(report.missing_files), 1)
        self.assertEqual(len(report.corrupted_files), 1)

        # 4. Prepare repair (purges corrupted file from disk and invalidates in journal)
        repaired_count = prepare_repair(self.folder_a, str(self.zip_a), report)
        self.assertEqual(repaired_count, 2)
        self.assertFalse(file_to_corrupt.exists())

        # 5. Extract with resume=True (repairs only the 2 bad files, skips the intact ones)
        manifest_a = generate_manifest_from_zip(self.zip_a)
        client = StreamClient(resume=True)
        res = client.extract_from_manifest(
            manifest=manifest_a,
            archive_source=str(self.zip_a),
            target_dir=self.folder_a,
        )
        self.assertEqual(res["status"], "completed")

        # 6. Verify destination again: 100% intact!
        final_report = verify_destination(self.folder_a, archive_source=str(self.zip_a))
        self.assertTrue(final_report.is_valid)
        self.assertEqual(len(final_report.missing_files), 0)
        self.assertEqual(len(final_report.corrupted_files), 0)
        self.assertTrue(file_to_delete.exists())
        self.assertTrue(file_to_corrupt.exists())

    def test_repair_failure_keeps_missing_files_detected_by_verify(self):
        """
        Critical regression test:
        If user deletes files, runs repair, but the download fails (e.g. invalid/expired URL),
        a subsequent verification MUST still detect the files as missing!
        It must NEVER report 'All files intact' when files were never downloaded.
        """
        target_files = [p for p in self.folder_a.rglob("*") if p.is_file() and not p.name.startswith(".")]
        self.assertGreaterEqual(len(target_files), 2)
        deleted1 = target_files[0]
        deleted2 = target_files[1]
        deleted1.unlink()
        deleted2.unlink()

        # Initial verify detects 2 missing
        report = verify_destination(self.folder_a, archive_source=str(self.zip_a))
        self.assertFalse(report.is_valid)
        self.assertEqual(len(report.missing_files), 2)

        # Prepare repair marks them pending in journal
        prepare_repair(self.folder_a, str(self.zip_a), report)

        # Simulate failed download (e.g. invalid/broken/expired URL)
        broken_url = "http://127.0.0.1:9999/nonexistent.zip"
        client = StreamClient(resume=True)
        try:
            client.extract_from_url(broken_url, self.folder_a)
        except Exception:
            pass  # Expected download failure!

        # Now run verification with broken url OR without archive_source (fallback to .extract_state.json)
        # 1. Fallback to local state journal
        local_report = verify_destination(self.folder_a, archive_source=broken_url)
        self.assertFalse(local_report.is_valid, "Verification must NOT pass after a failed repair download!")
        self.assertEqual(len(local_report.missing_files), 2, "Missing files must still be detected after failed download!")

        # 2. Pure local verification (archive_source=None)
        state_report = verify_destination(self.folder_a, archive_source=None)
        self.assertFalse(state_report.is_valid, "Pure state verification must NOT pass when files are missing!")
        self.assertEqual(len(state_report.missing_files), 2)


if __name__ == "__main__":
    unittest.main()
