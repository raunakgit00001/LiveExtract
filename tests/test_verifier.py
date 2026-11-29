"""
Tests for liveextract.core.verifier module.
"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from liveextract.core.checksum import calculate_file_crc32
from liveextract.core.manifest import ArchiveManifest, FileManifestEntry
from liveextract.core.verifier import verify_destination


class TestVerifier(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp(prefix="liveextract_verifier_test_"))
        self.target_dir = self.test_dir / "target"
        self.target_dir.mkdir(parents=True, exist_ok=True)

        self.f1 = self.target_dir / "data.bin"
        self.f1.write_bytes(b"DATA_FILE_CONTENTS_12345")
        self.crc1 = calculate_file_crc32(self.f1)

        self.f2 = self.target_dir / "sub" / "text.txt"
        self.f2.parent.mkdir(parents=True, exist_ok=True)
        self.f2.write_bytes(b"SUB_FOLDER_TEXT")
        self.crc2 = calculate_file_crc32(self.f2)

        # Write state journal
        state = {
            "version": 1,
            "archive_source": "http://example.com/test.zip",
            "completed_files": {
                "data.bin": {"crc32": self.crc1, "size": len(self.f1.read_bytes())},
                "sub/text.txt": {"crc32": self.crc2, "size": len(self.f2.read_bytes())},
            },
            "status": "completed",
        }
        with open(self.target_dir / ".extract_state.json", "w", encoding="utf-8") as f:
            json.dump(state, f)

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_verify_all_intact(self):
        rep = verify_destination(self.target_dir, "http://example.com/test.zip")
        self.assertTrue(rep.is_valid)
        self.assertEqual(len(rep.intact_files), 2)
        self.assertEqual(len(rep.missing_files), 0)
        self.assertEqual(len(rep.corrupted_files), 0)

    def test_verify_detects_missing(self):
        self.f1.unlink()
        rep = verify_destination(self.target_dir, "http://example.com/test.zip")
        self.assertFalse(rep.is_valid)
        self.assertEqual(len(rep.missing_files), 1)
        self.assertIn("data.bin", rep.missing_files)

    def test_verify_detects_corrupted(self):
        self.f2.write_bytes(b"MODIFIED_CORRUPT_BYTES")
        rep = verify_destination(self.target_dir, "http://example.com/test.zip")
        self.assertFalse(rep.is_valid)
        self.assertEqual(len(rep.corrupted_files), 1)
        self.assertIn("sub/text.txt", rep.corrupted_files)


if __name__ == "__main__":
    unittest.main()
