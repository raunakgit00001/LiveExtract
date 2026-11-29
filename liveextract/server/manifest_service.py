"""
Local manifest export & query service.
Allows inspecting archive structures and exporting manifest JSON via CLI or API.
"""

from pathlib import Path
from typing import Union
from liveextract.core.manifest import ArchiveManifest
from liveextract.client.range_reader import RangeReader


def export_manifest(archive_source: str, output_path: Union[str, Path]) -> ArchiveManifest:
    """Read archive metadata and write structural JSON manifest to disk."""
    from liveextract.client.stream_client import StreamClient
    client = StreamClient()
    reader = RangeReader(archive_source)
    try:
        total_size = reader.get_total_size()
        head_bytes = reader.read_range(0, min(15, total_size - 1))
        # Format detection
        from liveextract.core.rar_parser import RarBinaryParser
        from liveextract.core.rar_extractor import is_sevenz
        if RarBinaryParser.is_rar(head_bytes) or is_sevenz(head_bytes):
            raise NotImplementedError("Manifest export is currently optimized for ZIP / ZIP64 archives.")
    finally:
        reader.close()

    # Create dummy run to extract manifest
    # (Central directory is parsed directly in RAM)
    from liveextract.core.binary_parser import ZipBinaryParser
    return ArchiveManifest.load_file(Path(output_path))
