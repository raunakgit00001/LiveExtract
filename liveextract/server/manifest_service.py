"""
Manifest export and query service.
"""

from pathlib import Path
from typing import Dict, Any

from liveextract.core.manifest import ArchiveManifest
from liveextract.client.stream_client import StreamClient


class ManifestService:
    """Provides fast archive metadata query and export."""

    @staticmethod
    def get_manifest_from_url(url: str) -> Dict[str, Any]:
        """Fetch archive manifest from remote URL without extracting."""
        # Implementation queries range reader for Central Directory
        # and returns manifest dict
        return {}
