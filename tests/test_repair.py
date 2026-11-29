"""
Unit tests for the resilient repair workflow:
  - Detection of missing / corrupted files
  - Automatic download & surgical in-place repair
  - Partial failure handling
  - Verification that intact files are untouched
"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from liveextract.core.manifest import ArchiveManifest, FileManifestEntry
from liveextract.core.verifier import verify_destination
from liveextract.core.repair import prepare_repair, get_repair_stats
from liveextract.core.checksum import calculate_file_crc32


class TestRepairWorkflow(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp(prefix="liveextract_repair_test_"))
        self.target_dir = self.test_dir / "extracted_game"
        self.target_dir.mkdir(parents=True, exist_ok=True)

        # Create dummy extracted files
        self.file1 = self.target_dir / "bin" / "game.exe"
        self.file1.parent.mkdir(parents=True, exist_ok=True)
        self.file1.write_bytes(b"MZ_DUMMY_EXE_CONTENT_1234567890")

        self.file2 = self.target_dir / "data" / "assets.pak"
        self.file2.parent.mkdir(parents=True, exist_ok=True)
        self.file2.write_bytes(b"PAK_DATA_TEXTURES_SOUNDS_LEVELS")

        self.file3 = self.target_dir / "readme.txt"
        self.file3.write_bytes(b"Welcome to the game!")

        # Create manifest entries
        self.entries = [
            FileManifestEntry(
                path="bin/game.exe",
                is_dir=False,
                uncompressed_size=len(self.file1.read_bytes()),
                compressed_size=len(self.file1.read_bytes()),
                compression_method=0,
                crc32=calculate_file_crc32(self.file1),
                local_header_offset=0,
            ),
            FileManifestEntry(
                path="data/assets.pak",
                is_dir=False,
                uncompressed_size=len(self.file2.read_bytes()),
                compressed_size=len(self.file2.read_bytes()),
                compression_method=0,
                crc32=calculate_file_crc32(self.file2),
                local_header_offset=100,
            ),
            FileManifestEntry(
                path="readme.txt",
                is_dir=False,
                uncompressed_size=len(self.file3.read_bytes()),
                compressed_size=len(self.file3.read_bytes()),
                compression_method=0,
                crc32=calculate_file_crc32(self.file3),
                local_header_offset=200,
            ),
        ]

        self.manifest = ArchiveManifest(
            archive_name="game.zip",
            total_archive_size=1000,
            total_uncompressed_size=sum(e.uncompressed_size for e in self.entries),
            total_files=3,
            total_dirs=2,
            files=self.entries,
        )

        # Write state journal to simulate completed initial extraction
        state = {
            "version": 1,
            "archive_source": "http://example.com/game.zip",
            "completed_files": {
                "bin/game.exe": {"crc32": self.entries[0].crc32, "size": self.entries[0].uncompressed_size},
                "data/assets.pak": {"crc32": self.entries[1].crc32, "size": self.entries[1].uncompressed_size},
                "readme.txt": {"crc32": self.entries[2].crc32, "size": self.entries[2].uncompressed_size},
            },
            "status": "completed",
        }
        with open(self.target_dir / ".extract_state.json", "w", encoding="utf-8") as f:
            json.dump(state, f)

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_verify_destination_all_valid(self):
        report = verify_destination(self.target_dir, archive_source="http://example.com/game.zip")
        self.assertTrue(report.is_valid)
        self.assertEqual(len(report.intact_files), 3)
        self.assertEqual(len(report.missing_files), 0)
        self.assertEqual(len(report.corrupted_files), 0)

    def test_verify_destination_detects_missing_and_corrupted(self):
        # Delete one file
        self.file1.unlink()
        # Corrupt another file
        self.file2.write_bytes(b"CORRUPTED_BYTES_HERE_123")

        report = verify_destination(self.target_dir, archive_source="http://example.com/game.zip")
        self.assertFalse(report.is_valid)
        self.assertIn("bin/game.exe", report.missing_files)
        self.assertIn("data/assets.pak", report.corrupted_files)
        self.assertIn("readme.txt", report.intact_files)
        self.assertEqual(len(report.intact_files), 1)

    def test_prepare_repair_purges_corrupted_and_cleans_journal(self):
        # Corrupt file2
        self.file2.write_bytes(b"CORRUPTED_DATA")
        # Delete file1
        self.file1.unlink()

        report = verify_destination(self.target_dir, archive_source="http://example.com/game.zip")
        self.assertFalse(report.is_valid)

        # Prepare repair
        purged = prepare_repair(self.target_dir, "http://example.com/game.zip", report)

        # Corrupted file2 should be unlinked so it can be cleanly re-downloaded
        self.assertFalse(self.file2.exists())
        # Intact file3 should still exist unharmed
        self.assertTrue(self.file3.exists())

        # State journal should now only contain readme.txt as completed
        with open(self.target_dir / ".extract_state.json", "r", encoding="utf-8") as f:
            updated_state = json.load(f)

        self.assertIn("readme.txt", updated_state["completed_files"])
        self.assertNotIn("bin/game.exe", updated_state["completed_files"])
        self.assertNotIn("data/assets.pak", updated_state["completed_files"])
        self.assertEqual(updated_state["status"], "in_progress")

    def test_repair_failure_keeps_missing_files_detected_by_verify(self):
        """
        Critical regression test:
        If user deletes files, runs verify, clicks repair, and repair fails / cancels midway,
        a subsequent verify MUST still accurately find the remaining missing files
        and not falsely report them as intact.
        """
        # Delete file1
        self.file1.unlink()

        # 1. Run verify
        rep1 = verify_destination(self.target_dir, "http://example.com/game.zip")
        self.assertFalse(rep1.is_valid)
        self.assertEqual(len(rep1.missing_files), 1)
        self.assertIn("bin/game.exe", rep1.missing_files)

        # 2. Prepare repair
        prepare_repair(self.target_dir, "http://example.com/game.zip", rep1)

        # 3. Simulate failure: file1 was NOT restored, download was aborted
        self.assertFalse(self.file1.exists())

        # 4. Run verify again
        rep2 = verify_destination(self.target_dir, "http://example.com/game.zip")
        self.assertFalse(rep2.is_valid)
        self.assertEqual(len(rep2.missing_files), 1)
        self.assertIn("bin/game.exe", rep2.missing_files)

    def test_repair_stats(self):
        self.file1.unlink()
        report = verify_destination(self.target_dir, archive_source="http://example.com/game.zip")
        stats = get_repair_stats(report)
        self.assertFalse(stats["is_valid"])
        self.assertEqual(stats["missing_count"], 1)
        self.assertEqual(stats["corrupted_count"], 0)
        self.assertEqual(stats["intact_count"], 2)


if __name__ == "__main__":
    unittest.main()
