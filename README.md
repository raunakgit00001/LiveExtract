# LiveExtract

[![License: PolyForm Noncommercial](https://img.shields.io/badge/License-PolyForm%20Noncommercial-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-lightgrey.svg)](https://github.com/raunakgit00001/LiveExtract)
[![Version](https://img.shields.io/badge/Release-v1.3.0-green.svg)](RELEASE_NOTES_v1.3.0.md)

**LiveExtract** is a zero-overhead streaming archive downloader and extractor that streams ZIP, ZIP64, RAR4, RAR5, and 7z archives directly from HTTP/HTTPS endpoints with **0.00 bytes of temporary archive disk overhead**.

Files are decompressed and written straight to their destination directories on disk as byte ranges arrive over persistent HTTP/1.1 Keep-Alive sockets.

---

## ⚡ What Makes LiveExtract Different?

| Feature | Standard Browser + WinRAR / 7-Zip | LiveExtract |
| :--- | :--- | :--- |
| **Temporary Disk Overhead** | **100% of archive size** (e.g. 80 GB `.zip` + 100 GB game = 180 GB needed) | **0.00 bytes** (direct stream straight into final files) |
| **External Folder Repair** | Full re-download required | **Surgically streams ONLY missing/corrupted files (0 B intact re-download)** |
| **Differential Folder Updates** | Re-download entire 60–100 GB patch | **Preserves unchanged files, streams only new/modified bytes** |
| **Integrity Audit Speed** | Minutes to hours | **1–3 GB/s multi-threaded CRC-32 verification engine** |
| **Speed Modes** | Single un-throttled thread | **⚡ Max Speed (8 conns, 1 MB buffer) & 🌿 Optimized (4 conns, low CPU/RAM)** |
| **Resilience & Resuming** | Corrupted download often discards entire file | **Atomic state journal resumes down to the individual missing file** |

---

## 🚀 Key Features

- **0.00 B Archive Disk Footprint**: Never download full `.zip`, `.rar`, or `.7z` files to your drive. Saves 50–100+ GB of SSD space.
- **External Folder Verification & Repair**: Point LiveExtract at any folder downloaded via a browser or third-party tool; it will audit against the remote archive and stream only the missing or corrupted files.
- **Smart Differential Updates**: Patch installed directories against new game/archive releases with zero redundant downloads.
- **1–3 GB/s Parallel Verification Engine**: Multi-threaded 1 MB read buffer CRC-32 audits 80–100 GB game installs in seconds on modern NVMe drives.
- **Contiguous Range Batch Coalescing**: Coalesces adjacent small files into single continuous HTTP streams, completely eliminating per-file latency stalls.
- **Full Codec Support**: Supports ZIP (STORED, DEFLATE, BZIP2, LZMA, ZSTD/93, XZ, ZIP64) alongside native zero-disk RAR4, RAR5, and 7z bridges.
- **Native Windows Shell Icon**: Features custom DIB multi-resolution mipmaps (16, 24, 32, 48, 64, 128 px) and 256 px PNG for razor-sharp rendering on 1080p, 1440p, 4K, and 8K displays.

---

## 🖥️ Desktop GUI Usage

Launch the desktop GUI:
```powershell
python -m gui.app
```
Or run the single-file standalone executable:
```powershell
.\dist\LiveExtract.exe
```

1. **Paste Link**: Paste any direct `.zip`, `.rar`, or `.7z` link (or let LiveExtract auto-detect it from your clipboard).
2. **Review Details**: Inspect detected archive name, total size, and format without downloading the file.
3. **Select Mode**:
   - ⚡ **Max Speed**: 8 parallel Keep-Alive connections, 1 MB streaming buffers, 32 MB batches for gigabit saturation.
   - 🌿 **Optimized**: 4 parallel connections, 256 KB buffers for smooth multitasking while gaming.
4. **Click "Download & Extract"**: Files stream straight into your chosen destination folder.
5. **Verify & Repair**: Use the "Verify Files" or "Repair Folder..." tools to audit any directory and repair missing files on-the-fly.

---

## 💻 CLI Usage

### Stream Extraction
```powershell
liveextract stream "https://example.com/game.zip" -d "D:\Games\MyGame" --speed-mode max
```

### External Folder Verification & Surgical Repair
```powershell
liveextract repair "D:\Games\MyGame" "https://example.com/game.zip"
```

### Smart Differential Update
```powershell
liveextract update "D:\Games\MyGame" "https://example.com/game_v1.1.zip"
```

---

## 📦 Download Portable Distribution

Download pre-built standalone Windows x64 packages:
- [LiveExtract v1.3.0 Release Notes & Hashes](RELEASE_NOTES_v1.3.0.md)

Verify asset integrity:
```powershell
Get-FileHash .\LiveExtract-Portable-Windows-x64.zip -Algorithm SHA256
```
Expected SHA-256 Checksum:
`E92F2DBDDCB641E56AF381108572D9123C5C78986A1EADF48B1E605F8F2CF56B`
