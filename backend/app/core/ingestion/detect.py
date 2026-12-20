"""
Real file type from content (magic bytes), never from the extension (improve02 §5.2 step 2).
"""
import io
import zipfile
from dataclasses import dataclass


@dataclass(frozen=True)
class DetectedType:
    kind: str      # pdf | docx | text | image | archive | office | executable | media | unknown
    label: str     # human-readable, used in messages ("JPEG image")
    mime: str


_SIGNATURES = [
    (b"%PDF-", DetectedType("pdf", "PDF document", "application/pdf")),
    (b"\xff\xd8\xff", DetectedType("image", "JPEG image", "image/jpeg")),
    (b"\x89PNG\r\n\x1a\n", DetectedType("image", "PNG image", "image/png")),
    (b"GIF87a", DetectedType("image", "GIF image", "image/gif")),
    (b"GIF89a", DetectedType("image", "GIF image", "image/gif")),
    (b"BM", DetectedType("image", "BMP image", "image/bmp")),
    (b"II*\x00", DetectedType("image", "TIFF image", "image/tiff")),
    (b"MM\x00*", DetectedType("image", "TIFF image", "image/tiff")),
    (b"MZ", DetectedType("executable", "Windows executable", "application/x-msdownload")),
    (b"\x7fELF", DetectedType("executable", "Linux executable", "application/x-executable")),
    (b"ID3", DetectedType("media", "MP3 audio", "audio/mpeg")),
    (b"OggS", DetectedType("media", "Ogg media", "audio/ogg")),
    (b"\x1aE\xdf\xa3", DetectedType("media", "WebM/MKV video", "video/webm")),
    (b"Rar!", DetectedType("archive", "RAR archive", "application/vnd.rar")),
    (b"7z\xbc\xaf'\x1c", DetectedType("archive", "7-Zip archive", "application/x-7z-compressed")),
    (b"\x1f\x8b", DetectedType("archive", "GZIP archive", "application/gzip")),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", DetectedType("office", "legacy Microsoft Office file (.doc/.xls)", "application/x-ole-storage")),
]


def _riff(data: bytes):
    if data[:4] == b"RIFF" and len(data) >= 12:
        sub = data[8:12]
        if sub == b"WEBP":
            return DetectedType("image", "WebP image", "image/webp")
        if sub in (b"WAVE", b"AVI "):
            return DetectedType("media", "audio/video file", "audio/wav")
    return None


def _iso_media(data: bytes):
    if data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in (b"heic", b"heix", b"mif1", b"msf1", b"heis", b"hevc"):
            return DetectedType("image", "HEIC image", "image/heic")
        if brand.startswith(b"avif"):
            return DetectedType("image", "AVIF image", "image/avif")
        return DetectedType("media", "MP4/MOV video", "video/mp4")
    return None


def _zip_kind(data: bytes) -> DetectedType:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = set(zf.namelist())
    except zipfile.BadZipFile:
        return DetectedType("archive", "damaged ZIP archive", "application/zip")
    if "word/document.xml" in names:
        return DetectedType("docx", "Word document", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    if any(n.startswith("xl/") for n in names):
        return DetectedType("office", "Excel spreadsheet", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if any(n.startswith("ppt/") for n in names):
        return DetectedType("office", "PowerPoint presentation", "application/vnd.openxmlformats-officedocument.presentationml.presentation")
    if "mimetype" in names:
        return DetectedType("office", "OpenDocument file", "application/vnd.oasis.opendocument")
    return DetectedType("archive", "ZIP archive", "application/zip")


def detect_type(data: bytes) -> DetectedType:
    head = data[:16]
    if data[:4] == b"PK\x03\x04":
        return _zip_kind(data)
    for signature, detected in _SIGNATURES:
        if head.startswith(signature):
            # "BM" is a weak signature: only trust it if it's not plausibly text.
            if signature == b"BM" and _looks_textual(data[:2048]):
                break
            return detected
    riff = _riff(data) or _iso_media(data)
    if riff:
        return riff
    if data.startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")) or _looks_textual(data[:8192]):
        return DetectedType("text", "text document", "text/plain")
    return DetectedType("unknown", "binary file", "application/octet-stream")


def _looks_textual(sample: bytes) -> bool:
    if not sample:
        return True
    if b"\x00" in sample:
        return False
    try:
        sample.decode("utf-8")
        return True
    except UnicodeDecodeError as e:
        # A multi-byte character cut at the sample boundary is still text.
        return e.start >= len(sample) - 4
