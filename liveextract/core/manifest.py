"""
Data structures representing archive layouts and individual file entries.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional
import zipfile


@dataclass
class FileManifestEntry:
    path: str
    is_dir: bool
    uncompressed_size: int
    compressed_size: int
    compression_method: int
    crc32: Optional[str]
    local_header_offset: int
    raw_data_offset: int = -1
    raw_data_end: int = -1

    @property
    def filename(self) -> str:
        return Path(self.path).name


@dataclass
class ArchiveManifest:
    archive_name: str
    total_archive_size: int
    total_uncompressed_size: int
    total_files: int
    total_dirs: int
    files: List[FileManifestEntry] = field(default_factory=list)

    @property
    def compression_ratio(self) -> float:
        if self.total_uncompressed_size == 0:
            return 1.0
        return self.total_archive_size / self.total_uncompressed_size


def generate_manifest_from_zip(zip_path: Path) -> ArchiveManifest:
    """Helper for testing: generate manifest from local zip file using zipfile module."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        entries = []
        tot_uncomp = 0
        file_count = 0
        dir_count = 0
        for info in zf.infolist():
            is_d = info.is_dir()
            if is_d:
                dir_count += 1
            else:
                file_count += 1
                tot_uncomp += info.file_size
            crc_hex = f"{info.CRC:08X}" if info.CRC else None
            entries.append(
                FileManifestEntry(
                    path=info.filename,
                    is_dir=is_d,
                    uncompressed_size=info.file_size,
                    compressed_size=info.compress_size,
                    compression_method=info.compress_type,
                    crc32=crc_hex,
                    local_header_offset=info.header_offset,
                )
            )

        return ArchiveManifest(
            archive_name=zip_path.name,
            total_archive_size=zip_path.stat().st_size,
            total_uncompressed_size=tot_uncomp,
            total_files=file_count,
            total_dirs=dir_count,
            files=entries,
        )
