"""
ocr_service.py
──────────────
OCR backend for banner screenshot text extraction.
Uses macOS Apple Vision (VNRecognizeTextRequest) when available for high-accuracy,
low-latency Vietnamese + English recognition, with EasyOCR as cross-platform fallback.
Wraps inference with asyncio offloading, concurrency limiting, and structured result reporting.
"""

from __future__ import annotations

import asyncio
import io
import os
import threading
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from PIL import Image

_ocr_reader = None
_ocr_reader_lock = threading.Lock()
_ocr_semaphore: Optional[asyncio.Semaphore] = None
_ocr_semaphore_lock = threading.Lock()

OCR_LANGUAGES = ["vi", "en"]
VISION_LANGUAGES = ["vi-VN", "en-US"]
OCR_CONFIDENCE_THRESHOLD = 0.5
OCR_MAX_CONCURRENCY = 1
UPSCALE_MIN_EDGE_PX = 400


def _vision_available() -> bool:
    try:
        import Vision  # noqa: F401
        import Quartz  # noqa: F401
        from Foundation import NSData  # noqa: F401
        return True
    except ImportError:
        return False

def _gemini_api_key() -> str:
    return (os.getenv("GEMINI_API_KEY") or os.getenv("GENAI_API_KEY") or "").strip()


def _gemini_available() -> bool:
    """Return True if the Gemini Vision service can be used."""
    try:
        from google import genai  # noqa: F401
        return bool(_gemini_api_key())
    except Exception:
        return False


def _get_ocr_reader():
    global _ocr_reader
    with _ocr_reader_lock:
        if _ocr_reader is None:
            try:
                import certifi
                os.environ.setdefault("SSL_CERT_FILE", certifi.where())
            except ImportError:
                pass
            import easyocr

            _ocr_reader = easyocr.Reader(OCR_LANGUAGES, gpu=False, verbose=False)
        return _ocr_reader


def _get_semaphore() -> asyncio.Semaphore:
    global _ocr_semaphore
    with _ocr_semaphore_lock:
        if _ocr_semaphore is None:
            _ocr_semaphore = asyncio.Semaphore(OCR_MAX_CONCURRENCY)
        return _ocr_semaphore


@dataclass
class OCRResult:
    texts: list[str]
    success: bool
    error: str | None = None
    confidences: list[float] = field(default_factory=list)


def _prepare_image(png_bytes: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    if min(img.width, img.height) < UPSCALE_MIN_EDGE_PX:
        img = img.resize((img.width * 2, img.height * 2), Image.Resampling.LANCZOS)
    return img


def _run_apple_vision(img: Image.Image) -> list[tuple[str, float]]:
    import Vision
    import Quartz
    from Foundation import NSData

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    raw = buf.getvalue()

    data = NSData.dataWithBytes_length_(raw, len(raw))
    source = Quartz.CGImageSourceCreateWithData(data, None)
    if source is None:
        raise ValueError("Quartz failed to create image source from PNG bytes.")
    cg_image = Quartz.CGImageSourceCreateImageAtIndex(source, 0, None)
    if cg_image is None:
        raise ValueError("Quartz failed to decode CGImage from PNG bytes.")

    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    req.setRecognitionLanguages_(VISION_LANGUAGES)
    req.setUsesLanguageCorrection_(True)

    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg_image, None)
    ok, err = handler.performRequests_error_([req], None)
    if not ok:
        raise RuntimeError(f"Apple Vision OCR failed: {err}")

    out: list[tuple[str, float]] = []
    for obs in (req.results() or []):
        cands = obs.topCandidates_(1)
        if cands:
            out.append((str(cands[0].string()), float(cands[0].confidence())))
    return out


def _run_easyocr(img: Image.Image) -> list[tuple[str, float]]:
    reader = _get_ocr_reader()
    arr = np.array(img)
    results = reader.readtext(arr, detail=1, paragraph=False)
    return [(str(text), float(conf)) for (_, text, conf) in results]


def _run_gemini_vision(img: Image.Image) -> list[tuple[str, float]]:
    """Run OCR using Gemini Vision (google-genai SDK).
    Returns a list of (text, confidence) tuples.
    """
    api_key = _gemini_api_key()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured in environment.")

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    response = client.models.generate_content(
        model=model_name,
        contents=[
            types.Part.from_bytes(data=png_bytes, mime_type="image/png"),
            "Extract all visible text from the image. Return each line as a separate string.",
        ],
    )
    raw_text = response.text or ""
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    return [(line, 1.0) for line in lines]


def ocr_screenshot_bytes(png_bytes: bytes, backend: str = "auto") -> OCRResult:
    """Synchronous OCR. Call via run_ocr_async() from async contexts."""
    if not png_bytes:
        return OCRResult(texts=[], success=False, error="Empty PNG bytes provided.")
    selected = (backend or "auto").strip().lower()
    try:
        img = _prepare_image(png_bytes)
        if selected == "auto":
            if _vision_available():
                raw_items = _run_apple_vision(img)
            elif _gemini_available():
                raw_items = _run_gemini_vision(img)
            else:
                raw_items = _run_easyocr(img)
        elif selected in ("vision", "apple_vision"):
            if not _vision_available():
                return OCRResult(texts=[], success=False, error="Apple Vision OCR is not available on this system.")
            raw_items = _run_apple_vision(img)
        elif selected == "gemini":
            raw_items = _run_gemini_vision(img)
        elif selected == "easyocr":
            raw_items = _run_easyocr(img)
        else:
            return OCRResult(texts=[], success=False, error=f"Unknown OCR backend: {backend}")

        seen: set[str] = set()
        texts: list[str] = []
        confidences: list[float] = []
        for text, conf in raw_items:
            text = text.strip()
            if text and conf >= OCR_CONFIDENCE_THRESHOLD and text not in seen:
                seen.add(text)
                texts.append(text)
                confidences.append(round(float(conf), 3))
        return OCRResult(texts=texts, success=True, confidences=confidences)
    except Exception as exc:
        return OCRResult(texts=[], success=False, error=str(exc))


async def run_ocr_async(png_bytes: bytes, backend: str = "auto") -> OCRResult:
    """Async entry point. Offloads inference to a thread; limits concurrency."""
    async with _get_semaphore():
        return await asyncio.to_thread(ocr_screenshot_bytes, png_bytes, backend)
