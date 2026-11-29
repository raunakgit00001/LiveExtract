"""
Binary parser for RAR4 and RAR5 archive signatures and headers.
Supports:
  - RAR4 signature: Rar!\x1a\x07\x00
  - RAR5 signature: Rar!\x1a\x07\x01\x00
"""

from typing import Tuple


RAR4_SIGNATURE = b"Rar!\x1a\x07\x00"
RAR5_SIGNATURE = b"Rar!\x1a\x07\x01\x00"


class RarBinaryParser:
    """Fast binary detector and header parser for RAR archives."""

    @staticmethod
    def is_rar(head_bytes: bytes) -> bool:
        """Check if buffer begins with valid RAR4 or RAR5 magic signature."""
        return head_bytes.startswith(RAR4_SIGNATURE) or head_bytes.startswith(RAR5_SIGNATURE)

    @staticmethod
    def get_rar_version(head_bytes: bytes) -> int:
        """Return 4 for RAR4, 5 for RAR5, or 0 if not a RAR archive."""
        if head_bytes.startswith(RAR5_SIGNATURE):
            return 5
        if head_bytes.startswith(RAR4_SIGNATURE):
            return 4
        return 0
