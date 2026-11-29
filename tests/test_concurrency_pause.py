"""
Concurrency, pause, and resume integrity tests.
"""

import threading
import time
import unittest
from pathlib import Path
import tempfile
import shutil

from liveextract.client.controller import StreamController, StreamStatus
from liveextract.client.stream_client import StreamClient
from liveextract.core.manifest import ArchiveManifest, FileManifestEntry


class TestConcurrencyAndPause(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp())
        self.controller = StreamController()

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_controller_pause_resume(self):
        self.controller.start()
        self.assertEqual(self.controller.status, StreamStatus.STREAMING)

        self.controller.pause()
        self.assertEqual(self.controller.status, StreamStatus.PAUSED)
        self.assertTrue(self.controller.is_paused)

        self.controller.resume()
        self.assertEqual(self.controller.status, StreamStatus.STREAMING)
        self.assertFalse(self.controller.is_paused)

    def test_controller_cancel(self):
        self.controller.start()
        self.controller.cancel()
        self.assertEqual(self.controller.status, StreamStatus.CANCELLED)
        self.assertTrue(self.controller.is_cancelled)


if __name__ == "__main__":
    unittest.main()
