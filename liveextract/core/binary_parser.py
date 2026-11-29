"""
Binary parser for ZIP and ZIP64 file structures.
Scans and parses:
  - End of Central Directory (EOCD)
  - ZIP64 End of Central Directory Locator & Record
  - Central Directory file headers
  - Local File Header prefixes (for zero-RTT skipping)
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

# Fixed Header Byte Sizes
EOCD_MIN_SIZE = 22
ZIP64_LOCATOR_SIZE = 20
ZIP64_EOCD_MIN_SIZE = 56
CD_HEADER_FIXED_SIZE = 46
LOCAL_HEADER_MIN_SIZE = 30


class CorruptArchiveError(ValueError):
    """Raised when archive binary layout is malformed or corrupted."""
    pass


@dataclass
class EOCDRecord:
    disk_number: int
    cd_start_disk: int
    disk_records: int
    total_records: int
    cd_size: int
    cd_offset: int
    comment_len: int
    is_zip64: bool = False
    zip64_eocd_offset: Optional[int] = None


@dataclass
class CentralDirectoryEntry:
    version_made_by: int
    version_needed: int
    general_purpose_bit_flag: int
    compression_method: int
    last_mod_time: int
    last_mod_date: int
    crc32: int
    compressed_size: int
    uncompressed_size: int
    filename_len: int
    extra_len: int
    comment_len: int
    disk_number_start: int
    internal_attr: int
    external_attr: int
    local_header_offset: int
    filename: str
    is_dir: bool = False

    @property
    def crc32_hex(self) -> str:
        return f"{self.crc32:08X}"


class ZipBinaryParser:
    """Zero-disk binary parser operating directly on in-memory bytes."""

    @staticmethod
    def find_eocd(tail_buffer: bytes, archive_size: int) -> EOCDRecord:
        """
        Locate End of Central Directory record in the last `tail_buffer` bytes of archive.
        Also parses ZIP64 locator if present.
        """
        buf_len = len(tail_buffer)
        if buf_len < EOCD_MIN_SIZE:
            raise CorruptArchiveError("Tail buffer too small to contain ZIP EOCD")

        # Scan backwards for EOCD signature
        eocd_idx = tail_buffer.rfind(EOCD_SIGNATURE)
        if eocd_idx == -1:
            raise CorruptArchiveError("ZIP End of Central Directory (EOCD) signature not found")

        eocd_data = tail_buffer[eocd_idx : eocd_idx + EOCD_MIN_SIZE]
        if len(eocd_data) < EOCD_MIN_SIZE:
            raise CorruptArchiveError("Truncated EOCD record")

        (
            _,
            disk_num,
            cd_disk,
            disk_recs,
            total_recs,
            cd_size,
            cd_offset,
            comment_len,
        ) = struct.unpack("<4sHHHHIIH", eocd_data)

        # Check for ZIP64 EOCD Locator immediately preceding standard EOCD
        is_zip64 = False
        z64_offset: Optional[int] = None

        if eocd_idx >= ZIP64_LOCATOR_SIZE:
            loc_idx = eocd_idx - ZIP64_LOCATOR_SIZE
            loc_data = tail_buffer[loc_idx:eocd_idx]
            if loc_data[:4] == ZIP64_EOCD_LOCATOR_SIGNATURE:
                _, _, z64_eocd_off, _ = struct.unpack("<4sIQQ", loc_data[:20])
                is_zip64 = True
                z64_offset = z64_eocd_off

        # Or if standard 32-bit fields are saturated with 0xFFFFFFFF
        if total_recs == 0xFFFF or cd_size == 0xFFFFFFFF or cd_offset == 0xFFFFFFFF:
            is_zip64 = True

        return EOCDRecord(
            disk_number=disk_num,
            cd_start_disk=cd_disk,
            disk_records=disk_recs,
            total_records=total_recs,
            cd_size=cd_size,
            cd_offset=cd_offset,
            comment_len=comment_len,
            is_zip64=is_zip64,
            zip64_eocd_offset=z64_offset,
        )

    @staticmethod
    def parse_central_directory(cd_buffer: bytes) -> List[CentralDirectoryEntry]:
        """Parse all Central Directory file headers in memory."""
        entries: List[CentralDirectoryEntry] = []
        buf_len = len(cd_buffer)
        offset = 0

        while offset + CD_HEADER_FIXED_SIZE <= buf_len:
            if cd_buffer[offset : offset + 4] != CENTRAL_DIRECTORY_SIGNATURE:
                break

            hdr = cd_buffer[offset : offset + CD_HEADER_FIXED_SIZE]
            (
                _,
                version_made_by,
                version_needed,
                gp_flag,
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
                local_offset,
            ) = struct.unpack("<4sHHHHHHIIIHHHHHII", hdr)

            var_start = offset + CD_HEADER_FIXED_SIZE
            var_end = var_start + fname_len + extra_len + comment_len

            if var_end > buf_len:
                raise CorruptArchiveError("Central Directory entry extends beyond buffer")

            raw_fname = cd_buffer[var_start : var_start + fname_len]
            # UTF-8 flag is bit 11 in general purpose bit flag
            is_utf8 = bool(gp_flag & 0x0800)
            try:
                filename = raw_fname.decode("utf-8" if is_utf8 else "cp437", errors="replace")
            except Exception:
                filename = raw_fname.decode("latin1", errors="replace")

            # Check extra field for ZIP64 extended information (Tag 0x0001)
            extra_buf = cd_buffer[var_start + fname_len : var_start + fname_len + extra_len]
            if extra_len >= 4:
                e_off = 0
                while e_off + 4 <= extra_len:
                    tag, tag_sz = struct.unpack("<HH", extra_buf[e_off : e_off + 4])
                    payload = extra_buf[e_off + 4 : e_off + 4 + tag_sz]
                    if tag == 0x0001:  # ZIP64 Extended Information
                        p_off = 0
                        if uncomp_size == 0xFFFFFFFF and p_off + 8 <= tag_sz:
                            uncomp_size = struct.unpack("<Q", payload[p_off : p_off + 8])[0]
                            p_off += 8
                        if comp_size == 0xFFFFFFFF and p_off + 8 <= tag_sz:
                            comp_size = struct.unpack("<Q", payload[p_off : p_off + 8])[0]
                            p_off += 8
                        if local_offset == 0xFFFFFFFF and p_off + 8 <= tag_sz:
                            local_offset = struct.unpack("<Q", payload[p_off : p_off + 8])[0]
                            p_off += 8
                        break
                    e_off += 4 + tag_sz

            # Directory check: trailing slash or DOS directory attribute (0x10)
            is_dir = filename.endswith("/") or bool(ext_attr & 0x10)

            entries.append(
                CentralDirectoryEntry(
                    version_made_by=version_made_by,
                    version_needed=version_needed,
                    general_purpose_bit_flag=gp_flag,
                    compression_method=comp_method,
                    last_mod_time=mod_time,
                    last_mod_date=mod_date,
                    crc32=crc,
                    compressed_size=comp_size,
                    uncompressed_size=uncomp_size,
                    filename_len=fname_len,
                    extra_len=extra_len,
                    comment_len=comment_len,
                    disk_number_start=disk_start,
                    internal_attr=int_attr,
                    external_attr=ext_attr,
                    local_header_offset=local_offset,
                    filename=filename,
                    is_dir=is_dir,
                )
            )

            offset = var_end

        return entries

    @staticmethod
    def parse_local_header_prefix(header_30_bytes: bytes) -> Tuple[int, int]:
        """
        Parse fixed 30-byte Local File Header to determine exact filename and extra field lengths.
        Allows skipping straight to raw compressed data payload without latency.
        """
        if len(header_30_bytes) < LOCAL_HEADER_MIN_SIZE:
            raise CorruptArchiveError("Local file header prefix buffer too small")

        if header_30_bytes[:4] != LOCAL_FILE_HEADER_SIGNATURE:
            raise CorruptArchiveError(f"Invalid Local File Header signature: {header_30_bytes[:4]}")

        _, _, _, _, _, _, _, _, _, fname_len, extra_len = struct.unpack(
            "<4sHHHHHIIIHH", header_30_bytes[:LOCAL_HEADER_MIN_SIZE]
        )
        return fname_len, extra_len
