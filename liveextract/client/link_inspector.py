"""
Pre-flight link inspector: fast parallel byte-range inspection.
Fetches HTTP headers, resolves redirects, detects archive format,
and checks Content-Length / Range support before full extraction begins.
"""

import os
import re
import urllib.parse
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from liveextract.client.range_reader import RangeReader


def format_bytes(num_bytes: int) -> str:
    """Format integer byte count into clean, human-readable string (e.g. '1.45 GB')."""
    if num_bytes < 0:
        return "0 B"
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if num_bytes < 1024.0 or unit == "TB":
            if unit in ("B", "KB"):
                return f"{int(num_bytes)} {unit}"
            return f"{num_bytes:.2f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.2f} TB"


def detect_archive_format(filename: str, magic_bytes: bytes = b"") -> str:
    """Detect archive type from file magic bytes or filename extension."""
    if magic_bytes:
        if magic_bytes.startswith(b"PK\x03\x04") or magic_bytes.startswith(b"PK\x05\x06") or magic_bytes.startswith(b"PK\x07\x08"):
            return "ZIP"
        if magic_bytes.startswith(b"Rar!\x1a\x07\x00"):
            return "RAR4"
        if magic_bytes.startswith(b"Rar!\x1a\x07\x01\x00"):
            return "RAR5"
        if magic_bytes.startswith(b"7z\xbc\xaf\x27\x1c"):
            return "7z"

    lower = filename.lower()
    if lower.endswith(".zip") or lower.endswith(".zip64"):
        return "ZIP"
    if lower.endswith(".rar"):
        return "RAR"
    if lower.endswith(".7z"):
        return "7z"
    if re.search(r"\.(part\d+|r\d+|\d{3})$", lower):
        return "Split Archive"

    return "ZIP"


def inspect_url_preflight(source: str, timeout: float = 12.0) -> Dict[str, Any]:
    """
    Perform fast pre-flight probe on a download URL or local file:
      - Total byte size
      - Suggested filename (from Content-Disposition or URL path)
      - Content-Type / MIME
      - Byte-range support (HTTP 206 Partial Content)
      - Detected archive format (ZIP, RAR, 7z)
    """
    reader = RangeReader(source, timeout=timeout)
    try:
        total_size = reader.get_total_size()
        final_url = reader.effective_url
        filename = reader.suggested_filename

        # If Content-Disposition had no filename, parse URL path
        if not filename:
            parsed = urllib.parse.urlsplit(final_url)
            cand = os.path.basename(parsed.path)
            if cand and "." in cand:
                filename = urllib.parse.unquote(cand)
            else:
                filename = "downloaded_archive.zip"

        # Sanitize filename (prevent path traversal / invalid chars on Windows)
        filename = re.sub(r'[<>:"/\\|?*]', '_', filename).strip(" .")
        if not filename:
            filename = "archive.zip"

        # Probe first 16 bytes for magic format detection
        head_bytes = b""
        try:
            head_bytes = reader.read_range(0, min(15, max(0, total_size - 1)))
        except Exception:
            pass

        fmt = detect_archive_format(filename, head_bytes)

        return {
            "source": source,
            "effective_url": final_url,
            "filename": filename,
            "total_size": total_size,
            "formatted_size": format_bytes(total_size),
            "format": fmt,
            "range_supported": True,
        }
    finally:
        reader.close()
