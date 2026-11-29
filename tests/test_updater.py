"""
Unit tests for Smart Differential Updates:
  - Checking for updates by comparing local destination against a new remote archive manifest
  - Computing unchanged files, modified files, new files, and obsolete files
  - Applying update plan: preserving intact files, removing obsolete files, updating state journal
"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from liveextract.core.manifest import ArchiveManifest, FileManifestEntry
from liveextract.core.updater import (
    UpdatePlan,
    check_for_updates,
    compute_update_diff,
    apply_update_plan,
)
from liveextract.core.checksum import calculate_file_crc32


class TestDifferentialUpdater(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp(prefix="liveextract_update_test_"))
        self.target_dir = self.test_dir / "game_v1"
        self.target_dir.mkdir(parents=True, exist_ok=True)

        # Create v1 installed files
        # 1. Unchanged in v2: engine.dll
        self.f_engine = self.target_dir / "bin" / "engine.dll"
        self.f_engine.parent.mkdir(parents=True, exist_ok=True)
        self.f_engine.write_bytes(b"ENGINE_CORE_V1_UNCHANGED_CONTENT_STAYS_SAME")

        # 2. Unchanged in v2: music.pak (large data file)
        self.f_music = self.target_dir / "assets" / "music.pak"
        self.f_music.parent.mkdir(parents=True, exist_ok=True)
        self.f_music.write_bytes(b"MASSIVE_MUSIC_TRACKS_AUDIO_DO_NOT_REDOWNLOAD")

        # 3. Modified in v2: game.exe
        self.f_exe = self.target_dir / "bin" / "game.exe"
        self.f_exe.write_bytes(b"GAME_EXECUTABLE_VERSION_1_0_OLD_PATCH")

        # 4. Obsolete in v2 (removed): legacy_plugin.dll
        self.f_obsolete = self.target_dir / "plugins" / "legacy_plugin.dll"
        self.f_obsolete.parent.mkdir(parents=True, exist_ok=True)
        self.f_obsolete.write_bytes(b"OLD_PLUGIN_NOT_USED_IN_V2")

        # Write v1 state journal
        state = {
            "version": 1,
            "archive_source": "http://example.com/game_v1.0.zip",
            "completed_files": {
                "bin/engine.dll": {"crc32": calculate_file_crc32(self.f_engine), "size": len(self.f_engine.read_bytes())},
                "assets/music.pak": {"crc32": calculate_file_crc32(self.f_music), "size": len(self.f_music.read_bytes())},
                "bin/game.exe": {"crc32": calculate_file_crc32(self.f_exe), "size": len(self.f_exe.read_bytes())},
                "plugins/legacy_plugin.dll": {"crc32": calculate_file_crc32(self.f_obsolete), "size": len(self.f_obsolete.read_bytes())},
            },
            "status": "completed",
        }
        with open(self.target_dir / ".extract_state.json", "w", encoding="utf-8") as f:
            json.dump(state, f)

        # Define v2 Remote Archive Manifest:
        # engine.dll (same), music.pak (same), game.exe (modified), patch_v2.pak (new)
        # legacy_plugin.dll is absent!
        self.v2_entries = [
            FileManifestEntry(
                path="bin/engine.dll",
                is_dir=False,
                uncompressed_size=len(self.f_engine.read_bytes()),
                compressed_size=len(self.f_engine.read_bytes()),
                compression_method=0,
                crc32=calculate_file_crc32(self.f_engine),
                local_header_offset=0,
            ),
            FileManifestEntry(
                path="assets/music.pak",
                is_dir=False,
                uncompressed_size=len(self.f_music.read_bytes()),
                compressed_size=len(self.f_music.read_bytes()),
                compression_method=0,
                crc32=calculate_file_crc32(self.f_music),
                local_header_offset=100,
            ),
            FileManifestEntry(
                path="bin/game.exe",
                is_dir=False,
                uncompressed_size=50,
                compressed_size=50,
                compression_method=0,
                crc32="aabbccdd",  # Different CRC in v2
                local_header_offset=200,
            ),
            FileManifestEntry(
                path="patches/patch_v2.pak",
                is_dir=False,
                uncompressed_size=80,
                compressed_size=80,
                compression_method=0,
                crc32="11223344",  # Brand new file in v2
                local_header_offset=300,
            ),
        ]

        self.v2_manifest = ArchiveManifest(
            archive_name="game_v2.0.zip",
            total_archive_size=1000,
            total_uncompressed_size=sum(e.uncompressed_size for e in self.v2_entries),
            total_files=4,
            total_dirs=3,
            files=self.v2_entries,
        )

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_compute_update_diff(self):
        plan = compute_update_diff(self.target_dir, self.v2_manifest, "http://example.com/game_v2.0.zip")

        self.assertTrue(plan.has_updates)
        self.assertEqual(len(plan.unchanged_files), 2)  # engine.dll and music.pak
        self.assertIn("bin/engine.dll", plan.unchanged_files)
        self.assertIn("assets/music.pak", plan.unchanged_files)

        self.assertEqual(len(plan.modified_files), 1)  # game.exe
        self.assertIn("bin/game.exe", plan.modified_files)

        self.assertEqual(len(plan.new_files), 1)  # patch_v2.pak
        self.assertIn("patches/patch_v2.pak", plan.new_files)

        self.assertEqual(len(plan.obsolete_files), 1)  # legacy_plugin.dll
        self.assertIn("plugins/legacy_plugin.dll", plan.obsolete_files)

        self.assertGreater(plan.savings_percent, 0.0)

    def test_apply_update_plan_removes_obsolete_and_updates_journal(self):
        plan = compute_update_diff(self.target_dir, self.v2_manifest, "http://example.com/game_v2.0.zip")
        apply_update_plan(plan, remove_obsolete=True)

        # 1. Obsolete file should be deleted from disk
        self.assertFalse(self.f_obsolete.exists())

        # 2. Modified game.exe should be removed so new version can stream cleanly
        self.assertFalse(self.f_exe.exists())

        # 3. Unchanged files must stay on disk untouched
        self.assertTrue(self.f_engine.exists())
        self.assertTrue(self.f_music.exists())

        # 4. State journal should be configured for v2, marking unchanged files as completed
        with open(self.target_dir / ".extract_state.json", "r", encoding="utf-8") as f:
            updated_state = json.load(f)

        self.assertEqual(updated_state["archive_source"], "http://example.com/game_v2.0.zip")
        self.assertIn("bin/engine.dll", updated_state["completed_files"])
        self.assertIn("assets/music.pak", updated_state["completed_files"])
        self.assertNotIn("bin/game.exe", updated_state["completed_files"])
        self.assertNotIn("patches/patch_v2.pak", updated_state["completed_files"])
        self.assertNotIn("plugins/legacy_plugin.dll", updated_state["completed_files"])
        self.assertEqual(updated_state["status"], "in_progress")


if __name__ == "__main__":
    unittest.main()
