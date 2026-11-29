"""
Data models and serialization for ArchiveManifest and FileManifestEntry.
"""

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class FileManifestEntry:
    """Represents a single file or directory inside an archive."""
    path: str
    is_dir: bool
    uncompressed_size: int
    compressed_size: int
    compression_method: int = 8          # 0=STORED, 8=DEFLATE, 12=BZIP2, 14=LZMA, 93=ZSTD
    crc32: Optional[str] = None          # Hex string (e.g. "4A2F8B1C")
    local_header_offset: int = 0
    raw_data_offset: int = -1            # Offset to raw compressed payload
    raw_data_end: int = -1               # End offset of raw compressed payload

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FileManifestEntry":
        return cls(
            path=data["path"],
            is_dir=data.get("is_dir", False),
            uncompressed_size=data["uncompressed_size"],
            compressed_size=data["compressed_size"],
            compression_method=data.get("compression_method", 8),
            crc32=data.get("crc32"),
            local_header_offset=data.get("local_header_offset", 0),
            raw_data_offset=data.get("raw_data_offset", -1),
            raw_data_end=data.get("raw_data_end", -1),
        )


@dataclass
class ArchiveManifest:
    """Complete structural manifest of an archive."""
    archive_name: str
    total_archive_size: int
    total_uncompressed_size: int
    total_files: int
    total_dirs: int
    files: List[FileManifestEntry]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "archive_name": self.archive_name,
            "total_archive_size": self.total_archive_size,
            "total_uncompressed_size": self.total_uncompressed_size,
            "total_files": self.total_files,
            "total_dirs": self.total_dirs,
            "files": [f.to_dict() for f in self.files],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ArchiveManifest":
        files = [FileManifestEntry.from_dict(f) for f in data.get("files", [])]
        return cls(
            archive_name=data["archive_name"],
            total_archive_size=data["total_archive_size"],
            total_uncompressed_size=data["total_uncompressed_size"],
            total_files=data["total_files"],
            total_dirs=data["total_dirs"],
            files=files,
        )

    @classmethod
    def from_json(cls, json_str: str) -> "ArchiveManifest":
        return cls.from_dict(json.loads(json_str))

    def save_file(self, path: Path) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load_file(cls, path: Path) -> "ArchiveManifest":
        with open(path, "r", encoding="utf-8") as f:
            return cls.from_dict(json.load(f))
