"""Multi-format document parsing and normalisation."""

from __future__ import annotations

import csv
import io
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings
from app.rag.ocr import OcrUnavailable, ocr_image_bytes, tesseract_available

logger = logging.getLogger("docmind.parser")

SUPPORTED_EXTENSIONS = {"pdf", "docx", "txt", "csv", "xlsx", "png", "jpg", "jpeg"}

CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
HEADING_RE = re.compile(r"^(?:[A-Z][A-Za-z0-9 ,&/()'’-]{2,80})$")
NUMBERED_HEADING_RE = re.compile(r"^(?:\d+(?:\.\d+)*)[.)]?\s+[A-Za-z].{0,80}$")


class ParseError(RuntimeError):
    pass


@dataclass
class ParsedPage:
    page_number: int | None
    text: str
    ocr_applied: bool = False


@dataclass
class ParsedDocument:
    pages: list[ParsedPage]
    doc_metadata: dict = field(default_factory=dict)
    tables: list[list[list[str]]] = field(default_factory=list)
    has_ocr: bool = False
    warnings: list[str] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        return "\n\n".join(page.text for page in self.pages if page.text.strip())

    @property
    def page_count(self) -> int:
        return len(self.pages)


def normalise_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = CONTROL_CHARS_RE.sub("", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{4,}", "\n\n\n", text)
    return text.strip()


def _table_to_markdown(rows: list[list[str]]) -> str:
    cleaned = [[(cell or "").strip().replace("|", "\\|") for cell in row] for row in rows if row]
    if not cleaned:
        return ""
    width = max(len(row) for row in cleaned)
    padded = [row + [""] * (width - len(row)) for row in cleaned]
    header = "| " + " | ".join(padded[0]) + " |"
    divider = "| " + " | ".join(["---"] * width) + " |"
    body = ["| " + " | ".join(row) + " |" for row in padded[1:]]
    return "\n".join([header, divider, *body])


def _mark_headings(text: str) -> str:
    """Heuristically promote short standalone lines to Markdown sections."""
    lines = text.split("\n")
    output: list[str] = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        prev_blank = index == 0 or not lines[index - 1].strip()
        next_blank = index == len(lines) - 1 or not lines[index + 1].strip()
        is_heading = (
            stripped
            and len(stripped) <= 90
            and not stripped.endswith(".")
            and (HEADING_RE.match(stripped) or NUMBERED_HEADING_RE.match(stripped))
            and (prev_blank and next_blank)
            and sum(ch.isalpha() for ch in stripped) >= 3
        )
        output.append(f"# {stripped}" if is_heading else line)
    return "\n".join(output)


def _parse_pdf(path: Path) -> ParsedDocument:
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:  # pragma: no cover
        raise ParseError("PyMuPDF is not installed.") from exc

    try:
        doc = fitz.open(path)
    except Exception as exc:
        raise ParseError(f"Unable to open PDF: {exc}") from exc

    pages: list[ParsedPage] = []
    table_count = 0
    has_ocr = False
    warnings: list[str] = []
    try:
        if doc.needs_pass:
            raise ParseError("Password-protected PDFs are not supported.")
        for index, page in enumerate(doc):
            if index >= settings.max_pages_per_document:
                warnings.append(f"Stopped after {settings.max_pages_per_document} pages.")
                break
            page_no = index + 1
            text = page.get_text("text") or ""
            ocr_applied = False
            if len(text.strip()) < 25 and settings.enable_ocr:
                if tesseract_available():
                    try:
                        pix = page.get_pixmap(dpi=200)
                        result = ocr_image_bytes(pix.tobytes("png"))
                        if result.text.strip():
                            text = result.text
                            ocr_applied = True
                            has_ocr = True
                    except OcrUnavailable as exc:
                        warnings.append(f"Page {page_no}: OCR unavailable ({exc}).")
                else:
                    warnings.append(f"Page {page_no}: scanned page detected but Tesseract is not installed.")
            clean = normalise_text(text)
            if not clean:
                warnings.append(f"Page {page_no}: no extractable text.")
            try:
                tables = page.find_tables()
                for table in tables.tables:
                    rows = table.extract()
                    if rows:
                        table_count += 1
                        clean += "\n\n" + _table_to_markdown(rows)
            except Exception:  # table detection is best-effort
                pass
            pages.append(ParsedPage(page_number=page_no, text=_mark_headings(clean), ocr_applied=ocr_applied))
        meta = {
            "title": doc.metadata.get("title") or "",
            "author": doc.metadata.get("author") or "",
            "producer": doc.metadata.get("producer") or "",
            "subject": doc.metadata.get("subject") or "",
            "page_count": doc.page_count,
            "tables_extracted": table_count,
        }
    finally:
        doc.close()

    if not any(page.text.strip() for page in pages):
        raise ParseError(
            "No text could be extracted. The document may be a scanned PDF and OCR is unavailable."
        )
    return ParsedDocument(pages=pages, doc_metadata=meta, has_ocr=has_ocr, warnings=warnings)


def _parse_docx(path: Path) -> ParsedDocument:
    try:
        import docx
    except ImportError as exc:  # pragma: no cover
        raise ParseError("python-docx is not installed.") from exc
    try:
        document = docx.Document(str(path))
    except Exception as exc:
        raise ParseError(f"Unable to open DOCX: {exc}") from exc

    parts: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style = (paragraph.style.name or "").lower()
        if style.startswith("heading") or style == "title":
            parts.append(f"# {text}")
        else:
            parts.append(text)
    for table in document.tables:
        rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
        if rows:
            parts.append(_table_to_markdown(rows))

    text = normalise_text("\n\n".join(parts))
    if not text:
        raise ParseError("The DOCX contains no extractable text.")
    core = document.core_properties
    meta = {
        "title": core.title or "",
        "author": core.author or "",
        "subject": core.subject or "",
        "created": str(core.created) if core.created else "",
        "modified": str(core.modified) if core.modified else "",
    }
    return ParsedDocument(pages=[ParsedPage(page_number=None, text=text)], doc_metadata=meta)


def _parse_txt(path: Path) -> ParsedDocument:
    raw = path.read_bytes()
    for encoding in ("utf-8", "utf-16", "cp1252", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover - latin-1 always decodes
        raise ParseError("Unable to decode text file.")
    clean = normalise_text(_mark_headings(text))
    if not clean:
        raise ParseError("The text file is empty.")
    return ParsedDocument(pages=[ParsedPage(page_number=None, text=clean)], doc_metadata={"encoding": "text"})


def _parse_csv(path: Path) -> ParsedDocument:
    import pandas as pd

    try:
        frame = pd.read_csv(path, nrows=2000, dtype=str, keep_default_na=False)
    except Exception as exc:
        raise ParseError(f"Unable to read CSV: {exc}") from exc
    frame = frame.fillna("")
    text = f"CSV dataset with {len(frame)} rows and {len(frame.columns)} columns.\n\n"
    text += "Columns: " + ", ".join(str(c) for c in frame.columns) + "\n\n"
    text += _table_to_markdown(
        [list(frame.columns)] + frame.head(300).astype(str).values.tolist()
    )
    return ParsedDocument(
        pages=[ParsedPage(page_number=None, text=text)],
        doc_metadata={"rows": len(frame), "columns": len(frame.columns), "column_names": list(map(str, frame.columns))},
    )


def _parse_xlsx(path: Path) -> ParsedDocument:
    import openpyxl

    workbook = openpyxl.load_workbook(filename=str(path), read_only=True, data_only=True)
    parts: list[str] = []
    sheet_names: list[str] = []
    try:
        for sheet in workbook.worksheets:
            sheet_names.append(sheet.title)
            parts.append(f"# Sheet: {sheet.title}")
            rows: list[list[str]] = []
            for row in sheet.iter_rows(max_row=500, values_only=True):
                if row is None:
                    continue
                cells = ["" if v is None else str(v) for v in row]
                if any(c.strip() for c in cells):
                    rows.append(cells)
            if rows:
                parts.append(_table_to_markdown(rows))
    finally:
        workbook.close()
    text = normalise_text("\n\n".join(parts))
    if not text:
        raise ParseError("The workbook contains no readable cells.")
    return ParsedDocument(
        pages=[ParsedPage(page_number=None, text=text)],
        doc_metadata={"sheets": sheet_names, "sheet_count": len(sheet_names)},
    )


def _parse_image(path: Path) -> ParsedDocument:
    if not settings.enable_ocr:
        raise ParseError("Image documents require OCR, which is disabled (ENABLE_OCR=false).")
    if not tesseract_available():
        raise ParseError("Image documents require the Tesseract binary, which was not found.")
    try:
        result = ocr_image_bytes(path.read_bytes())
    except OcrUnavailable as exc:
        raise ParseError(str(exc)) from exc
    if not result.text.strip():
        raise ParseError("OCR did not detect readable text in the image.")
    return ParsedDocument(
        pages=[ParsedPage(page_number=1, text=normalise_text(result.text), ocr_applied=True)],
        doc_metadata={"ocr_confidence": round(result.mean_confidence, 1)},
        has_ocr=True,
    )


_PARSERS = {
    "pdf": _parse_pdf,
    "docx": _parse_docx,
    "txt": _parse_txt,
    "csv": _parse_csv,
    "xlsx": _parse_xlsx,
    "png": _parse_image,
    "jpg": _parse_image,
    "jpeg": _parse_image,
}


def parse_document(path: Path, extension: str) -> ParsedDocument:
    extension = extension.lower().lstrip(".")
    parser = _PARSERS.get(extension)
    if not parser:
        raise ParseError(f"Unsupported document extension: {extension}")
    if not path.exists():
        raise ParseError("Stored document file is missing.")
    if path.stat().st_size == 0:
        raise ParseError("The uploaded file is empty.")
    parsed = parser(path)
    if not parsed.pages:
        raise ParseError("No pages were extracted from the document.")
    return parsed


def detect_scanned_pdf(path: Path) -> tuple[bool, int]:
    """Return (mostly_scanned, pages_with_little_text) without OCR."""
    try:
        import fitz

        with fitz.open(path) as doc:
            low_text = sum(1 for page in doc if len(page.get_text("text").strip()) < 25)
            return (low_text > 0 and low_text >= max(1, doc.page_count // 2)), low_text
    except Exception:
        return False, 0
