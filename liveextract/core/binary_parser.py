"""
Direct binary parser for ZIP and ZIP64 structures.
Parses EOCD, ZIP64 EOCD Locator, ZIP64 EOCD Record, Central Directory records,
and Local File Headers directly out of byte buffers without saving archives to disk.
"""

import struct
from dataclasses import dataclass
from typing import List, Optional, Tuple


# ZIP Magic Signatures
EOCD_SIGNATURE = b"PK\x05\x06"
ZIP64_EOCD_LOCATOR_SIGNATURE = b"PK\x06\x07"
ZIP64_EOCD_SIGNATURE = b"PK\x06\x06"
CENTRAL_DIRECTORY_SIGNATURE = b"PK\x01\x02"
LOCAL_FILE_HEADER_SIGNATURE = b"PK\x03\x04"

# Fixed sizes
EOCD_MIN_SIZE = 22
ZIP64_LOCATOR_SIZE = 20
ZIP64_EOCD_MIN_SIZE = 56
CD_ENTRY_FIXED_SIZE = 46
LOCAL_HEADER_MIN_SIZE = 30


class ZipFormatError(ValueError):
    """Raised when ZIP binary data is corrupt, truncated, or invalid."""
    pass


@dataclass
class EOCDInfo:
    disk_number: int
    disk_with_cd: int
    disk_entries: int
    total_entries: int
    cd_size: int
    cd_offset: int
    comment_length: int
    is_zip64: bool = False
    zip64_eocd_offset: Optional[int] = None
    total_records: int = 0


@dataclass
class CentralDirectoryEntry:
    version_made_by: int
    version_needed: int
    flags: int
    compression_method: int
    last_mod_time: int
    last_mod_date: int
    crc32: int
    compressed_size: int
    uncompressed_size: int
    filename_length: int
    extra_field_length: int
    comment_length: int
    disk_number_start: int
    internal_attr: int
    external_attr: int
    local_header_offset: int
    filename: str
    extra_field: bytes = b""

    @property
    def is_dir(self) -> bool:
        return self.filename.endswith("/") or (self.external_attr & 0x10 != 0)

    @property
    def crc32_hex(self) -> str:
        return f"{self.crc32:08X}"


class ZipBinaryParser:
    """Fast binary parsing routines operating directly on byte buffers."""

    @staticmethod
    def find_eocd(buffer: bytes, archive_size: Optional[int] = None) -> EOCDInfo:
        """
        Scan backward through buffer (typically last 64 KB of archive) to find EOCD signature.
        Also parses ZIP64 locator if present immediately preceding EOCD.
        """
        buf_len = len(buffer)
        if buf_len < EOCD_MIN_SIZE:
            raise ZipFormatError(f"Buffer too small for EOCD ({buf_len} bytes < {EOCD_MIN_SIZE})")

        # Scan backwards for EOCD_SIGNATURE
        pos = buffer.rfind(EOCD_SIGNATURE)
        if pos == -1:
            raise ZipFormatError("Could not find End of Central Directory (EOCD) signature in tail buffer.")

        eocd_bytes = buffer[pos : pos + EOCD_MIN_SIZE]
        if len(eocd_bytes) < EOCD_MIN_SIZE:
            raise ZipFormatError("Truncated EOCD header.")

        (
            _,
            disk_no,
            cd_disk,
            disk_entries,
            total_entries,
            cd_size,
            cd_offset,
            comment_len,
        ) = struct.unpack("<4sHHHHIIH", eocd_bytes)

        is_zip64 = False
        z64_eocd_offset = None
        total_recs = total_entries

        # Check for ZIP64 EOCD Locator immediately preceding standard EOCD
        if pos >= ZIP64_LOCATOR_SIZE:
            loc_candidate = buffer[pos - ZIP64_LOCATOR_SIZE : pos]
            if loc_candidate[:4] == ZIP64_EOCD_LOCATOR_SIGNATURE:
                _, _, z64_offset, _ = struct.unpack("<4sIQQ", loc_candidate)
                is_zip64 = True
                z64_eocd_offset = z64_offset

        # Check if 32-bit fields overflowed (0xFFFFFFFF or 0xFFFF)
        if (
            disk_entries == 0xFFFF
            or total_entries == 0xFFFF
            or cd_size == 0xFFFFFFFF
            or cd_offset == 0xFFFFFFFF
        ):
            is_zip64 = True

        return EOCDInfo(
            disk_number=disk_no,
            disk_with_cd=cd_disk,
            disk_entries=disk_entries,
            total_entries=total_entries,
            cd_size=cd_size,
            cd_offset=cd_offset,
            comment_length=comment_len,
            is_zip64=is_zip64,
            zip64_eocd_offset=z64_eocd_offset,
            total_records=total_recs,
        )

    @staticmethod
    def parse_central_directory(buffer: bytes) -> List[CentralDirectoryEntry]:
        """
        Parse all Central Directory file headers in `buffer`.
        Resolves ZIP64 extended information extra fields (0x0001) for >4GB files.
        """
        entries: List[CentralDirectoryEntry] = []
        offset = 0
        buf_len = len(buffer)

        while offset + CD_ENTRY_FIXED_SIZE <= buf_len:
            sig = buffer[offset : offset + 4]
            if sig != CENTRAL_DIRECTORY_SIGNATURE:
                break

            header = buffer[offset : offset + CD_ENTRY_FIXED_SIZE]
            (
                _,
                version_made_by,
                version_needed,
                flags,
                comp_method,
                mod_time,
                mod_date,
                crc,
                comp_size,
                uncomp_size,
                fname_len,
                extra_len,
                comment_len,
                disk_start,
                int_attr,
                ext_attr,
                local_header_offset,
            ) = struct.unpack("<4sHHHHHHIIIHHHHHII", header)

            content_start = offset + CD_ENTRY_FIXED_SIZE
            fname_end = content_start + fname_len
            extra_end = fname_end + extra_len
            comment_end = extra_end + comment_len

            if comment_end > buf_len:
                raise ZipFormatError("Truncated Central Directory entry.")

            raw_fname = buffer[content_start:fname_end]
            # UTF-8 filename flag: bit 11 in general purpose bit flag
            is_utf8 = bool(flags & 0x0800)
            try:
                filename = raw_fname.decode("utf-8" if is_utf8 else "cp437")
            except UnicodeDecodeError:
                filename = raw_fname.decode("utf-8", errors="replace")

            extra_bytes = buffer[fname_end:extra_end]

            # Parse ZIP64 Extended Information Extra Field (tag 0x0001) if present
            if extra_len >= 4:
                e_pos = 0
                while e_pos + 4 <= extra_len:
                    e_tag, e_size = struct.unpack("<HH", extra_bytes[e_pos : e_pos + 4])
                    e_pos += 4
                    if e_tag == 0x0001:  # ZIP64 Extended Information Extra Field
                        z64_data = extra_bytes[e_pos : e_pos + e_size]
                        z_pos = 0
                        if uncomp_size == 0xFFFFFFFF and z_pos + 8 <= e_size:
                            uncomp_size = struct.unpack("<Q", z64_data[z_pos : z_pos + 8])[0]
                            z_pos += 8
                        if comp_size == 0xFFFFFFFF and z_pos + 8 <= e_size:
                            comp_size = struct.unpack("<Q", z64_data[z_pos : z_pos + 8])[0]
                            z_pos += 8
                        if local_header_offset == 0xFFFFFFFF and z_pos + 8 <= e_size:
                            local_header_offset = struct.unpack("<Q", z64_data[z_pos : z_pos + 8])[0]
                            z_pos += 8
                        break
                    e_pos += e_size

            entry = CentralDirectoryEntry(
                version_made_by=version_made_by,
                version_needed=version_needed,
                flags=flags,
                compression_method=comp_method,
                last_mod_time=mod_time,
                last_mod_date=mod_date,
                crc32=crc,
                compressed_size=comp_size,
                uncompressed_size=uncomp_size,
                filename_length=fname_len,
                extra_field_length=extra_len,
                comment_length=comment_len,
                disk_number_start=disk_start,
                internal_attr=int_attr,
                external_attr=ext_attr,
                local_header_offset=local_header_offset,
                filename=filename,
                extra_field=extra_bytes,
            )
            entries.append(entry)
            offset = comment_end

        return entries

    @staticmethod
    def parse_local_header_prefix(buffer: bytes) -> Tuple[int, int]:
        """
        Parse fixed 30-byte Local File Header to extract (filename_length, extra_field_length).
        Enables skipping straight to compressed payload with ZERO roundtrips.
        """
        if len(buffer) < LOCAL_HEADER_MIN_SIZE:
            raise ZipFormatError(f"Buffer too short for Local File Header: {len(buffer)} bytes")

        if buffer[:4] != LOCAL_FILE_HEADER_SIGNATURE:
            raise ZipFormatError(f"Invalid Local File Header signature: {buffer[:4]}")

        _, _, _, _, _, _, _, _, _, fname_len, extra_len = struct.unpack(
            "<4sHHHHHIIIHH", buffer[:LOCAL_HEADER_MIN_SIZE]
        )
        return fname_len, extra_len
