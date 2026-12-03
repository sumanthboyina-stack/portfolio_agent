"""
Upload validation (requirement 18): <= 10 MiB, allow-listed extension, MAGIC BYTES that agree with it, XLSX zip-bomb guard, row cap.

The bytes stay in memory (nothing is written to disk by us, so there is nothing to clean up and nothing to serve back); an uploaded file is
parsed and dropped, only its parsed rows are kept (in a draft) and never returned verbatim. The filename is used only to pick the parser and
is never used as a path.
"""

from __future__ import annotations

import io
import zipfile

from fastapi import UploadFile

from api.errors import ProblemException

MAX_BYTES = 10 * 1024 * 1024
MAX_ZIP_ENTRIES = 200
MAX_ZIP_UNCOMPRESSED = 50 * 1024 * 1024
MAX_ZIP_RATIO = 100
MAX_ROWS = 5000


class PayloadTooLarge(ProblemException):
    status = 413
    type_ = "urn:apex:problem:payload-too-large"


class UnsupportedMedia(ProblemException):
    status = 415
    type_ = "urn:apex:problem:unsupported-media"


class BadUpload(ProblemException):
    status = 422
    type_ = "urn:apex:problem:bad-upload"


def _ext(name: str | None) -> str:
    n = (name or "").strip().lower()
    return n.rsplit(".", 1)[-1] if "." in n else ""


async def read_capped(file: UploadFile) -> bytes:
    """Read at most MAX_BYTES (+1 to detect overflow) so a huge part can never be pulled into memory."""
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise PayloadTooLarge("The file is larger than 10 MB.")
    if not data:
        raise BadUpload("The file is empty.")
    return data


def _check_zip(data: bytes) -> None:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UnsupportedMedia("The file is not a valid spreadsheet.") from None
    infos = z.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise BadUpload("The spreadsheet has too many parts.")
    total = 0
    for i in infos:
        total += i.file_size
        if i.file_size > MAX_ZIP_UNCOMPRESSED or total > MAX_ZIP_UNCOMPRESSED:
            raise BadUpload("The spreadsheet expands to too much data.")
        if i.compress_size and i.file_size / max(i.compress_size, 1) > MAX_ZIP_RATIO and i.file_size > 1024 * 1024:
            raise BadUpload("The spreadsheet is compressed suspiciously.")
        if i.filename.startswith(("/", "..")) or ".." in i.filename.split("/"):
            raise BadUpload("The spreadsheet has an unsafe part name.")
    names = {i.filename for i in infos}
    if "[Content_Types].xml" not in names or not any(n.startswith("xl/") for n in names):
        raise UnsupportedMedia("The file is not an Excel workbook.")


def validate(data: bytes, filename: str | None, allowed: tuple[str, ...]) -> str:
    """Returns the verified kind ('csv' | 'xlsx' | 'pdf'). The extension must be allow-listed AND the content must be that kind."""
    ext = _ext(filename)
    if ext not in allowed:
        raise UnsupportedMedia(f"Only {', '.join(a.upper() for a in allowed)} files are accepted.")
    head = data[:8]
    is_zip, is_pdf = head.startswith(b"PK\x03\x04"), data[:5] == b"%PDF-"
    if ext == "xlsx":
        if not is_zip:
            raise UnsupportedMedia("The file is not an Excel workbook.")
        _check_zip(data)
    elif ext == "pdf":
        if not is_pdf:
            raise UnsupportedMedia("The file is not a PDF.")
    elif ext == "csv":
        if is_zip or is_pdf or b"\x00" in data[:4096]:
            raise UnsupportedMedia("The file is not a CSV text file.")
        try:
            data[:65536].decode("utf-8")
        except UnicodeDecodeError:
            try:
                data[:65536].decode("latin-1")
            except UnicodeDecodeError:
                raise UnsupportedMedia("The file is not a CSV text file.") from None
    return ext
