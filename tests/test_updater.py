"""
Unit tests for Differential Update & Patch Engine.
"""

import unittest
import tempfile
import shutil
import zipfile
from pathlib import Path

from liveextract.core.manifest import generate_manifest_from_zip
from liveextract.client.stream_client import StreamClient
from liveextract.core.updater import check_for_updates, apply_update_plan
from liveextract.core.verifier import verify_destination


class TestUpdateEngine(unittest.TestCase):
    def setUp(self):
        self.temp_root = Path(tempfile.mkdtemp())
        self.v1_zip = self.temp_root / "game_v1.zip"
        self.v2_zip = self.temp_root / "game_v2.zip"
        self.install_dir = self.temp_root / "installed_game"

        # Build v1 archive
        with zipfile.ZipFile(self.v1_zip, "w") as zf:
            zf.writestr("core/engine.dll", b"Engine Version 1.0.0.0" * 100)
            zf.writestr("data/levels.pack", b"Level 1 and Level 2 data" * 200)
            zf.writestr("data/config.json", b'{"version": 1, "music": true}')
            zf.writestr("old_feature.bin", b"Feature removed in version 2" * 50)

        # Build v2 archive (engine unchanged, levels modified, config modified same size, new patch added, old_feature removed)
        with zipfile.ZipFile(self.v2_zip, "w") as zf:
            zf.writestr("core/engine.dll", b"Engine Version 1.0.0.0" * 100)  # Unchanged!
            zf.writestr("data/levels.pack", b"Level 1, Level 2, AND Level 3 data" * 300)  # Modified!
            zf.writestr("data/config.json", b'{"version": 2, "music": true}')  # Same size, different bytes!
            zf.writestr("patch_v2/content.pak", b"New DLC content for v2" * 150)  # Brand new file!

        # Install v1 initially
        client = StreamClient()
        manifest_v1 = generate_manifest_from_zip(self.v1_zip)
        client.extract_from_manifest(
            manifest=manifest_v1,
            archive_source=str(self.v1_zip),
            target_dir=self.install_dir,
        )

    def tearDown(self):
        shutil.rmtree(self.temp_root, ignore_errors=True)

    def test_check_for_updates_differential_detection(self):
        plan = check_for_updates(self.install_dir, str(self.v2_zip))

        self.assertTrue(plan.has_updates)
        self.assertEqual(plan.total_remote_files, 4)

        unchanged_paths = [p for p, _, _ in plan.unchanged_files]
        self.assertIn("core/engine.dll", unchanged_paths)

        modified_paths = [p for p, _, _ in plan.modified_files]
        self.assertIn("data/levels.pack", modified_paths)
        self.assertIn("data/config.json", modified_paths)

        new_paths = [p for p, _, _ in plan.new_files]
        self.assertIn("patch_v2/content.pak", new_paths)

        self.assertIn("old_feature.bin", plan.obsolete_files)

        # Verify bandwidth savings
        self.assertGreater(plan.bytes_saved, 0)
        self.assertGreater(plan.savings_percent, 0.0)

    def test_apply_update_and_extract_seamlessly(self):
        plan = check_for_updates(self.install_dir, str(self.v2_zip))
        apply_update_plan(plan, remove_obsolete=True)

        # Obsolete file removed
        self.assertFalse((self.install_dir / "old_feature.bin").exists())

        # Stream update with resume=True
        manifest_v2 = generate_manifest_from_zip(self.v2_zip)
        client = StreamClient(resume=True)
        res = client.extract_from_manifest(
            manifest=manifest_v2,
            archive_source=str(self.v2_zip),
            target_dir=self.install_dir,
        )
        self.assertEqual(res["status"], "completed")

        # Verify updated files on disk
        self.assertEqual(
            (self.install_dir / "core" / "engine.dll").read_bytes(),
            b"Engine Version 1.0.0.0" * 100,
        )
        self.assertEqual(
            (self.install_dir / "data" / "levels.pack").read_bytes(),
            b"Level 1, Level 2, AND Level 3 data" * 300,
        )
        self.assertEqual(
            (self.install_dir / "data" / "config.json").read_bytes(),
            b'{"version": 2, "music": true}',
        )
        self.assertEqual(
            (self.install_dir / "patch_v2" / "content.pak").read_bytes(),
            b"New DLC content for v2" * 150,
        )

        # Full cryptographic integrity verification passes against v2
        report = verify_destination(self.install_dir, archive_source=str(self.v2_zip))
        self.assertTrue(report.is_valid)
        self.assertEqual(len(report.missing_files), 0)
        self.assertEqual(len(report.corrupted_files), 0)


if __name__ == "__main__":
    unittest.main()
