"""OCR support via Tesseract. Optional and hardware-dependent."""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass

from app.core.config import settings

logger = logging.getLogger("docmind.ocr")


class OcrUnavailable(RuntimeError):
    pass


@dataclass
class OcrResult:
    text: str
    mean_confidence: float


def tesseract_available() -> bool:
    if not settings.enable_ocr:
        return False
    if settings.tesseract_cmd:
        return shutil.which(settings.tesseract_cmd) is not None
    return shutil.which("tesseract") is not None


def ocr_image_bytes(image_bytes: bytes, lang: str = "eng") -> OcrResult:
    if not settings.enable_ocr:
        raise OcrUnavailable("OCR is disabled (ENABLE_OCR=false).")
    try:
        import io

        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise OcrUnavailable("pytesseract/Pillow are not installed.") from exc
    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd
    if not tesseract_available():
        raise OcrUnavailable("The tesseract binary was not found on PATH.")
    image = Image.open(io.BytesIO(image_bytes))
    data = pytesseract.image_to_data(image, lang=lang, output_type=pytesseract.Output.DICT)
    words = [w for w in data.get("text", []) if w and w.strip()]
    confidences = [float(c) for c in data.get("conf", []) if str(c) not in ("-1", "")]
    text = " ".join(words)
    mean_conf = sum(confidences) / len(confidences) if confidences else 0.0
    return OcrResult(text=text.strip(), mean_confidence=mean_conf)
