"""
tests/test_ocr_service.py
─────────────────────────
Unit and concurrency tests for ocr_service.py.
Uses mocked _get_ocr_reader for deterministic fast execution.
"""

from __future__ import annotations

import asyncio
import io
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from ocr_service import OCRResult, ocr_screenshot_bytes, run_ocr_async


def _make_png_bytes(width: int = 100, height: int = 50, color=(255, 255, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def test_ocr_clear_english_and_vietnamese_text():
    mock_reader = MagicMock()
    mock_reader.readtext.return_value = [
        ([[0, 0], [10, 0], [10, 10], [0, 10]], "Ford Ranger", 0.96),
        ([[0, 20], [10, 20], [10, 30], [0, 30]], "Yêu Cầu Báo Giá", 0.92),
    ]
    with patch("ocr_service._vision_available", return_value=False), \
         patch("ocr_service._get_ocr_reader", return_value=mock_reader):
        res = ocr_screenshot_bytes(_make_png_bytes())

    assert res.success is True
    assert res.error is None
    assert res.texts == ["Ford Ranger", "Yêu Cầu Báo Giá"]
    assert res.confidences == [0.96, 0.92]


def test_ocr_empty_screenshot_returns_success_empty():
    mock_reader = MagicMock()
    mock_reader.readtext.return_value = []
    with patch("ocr_service._vision_available", return_value=False), \
         patch("ocr_service._get_ocr_reader", return_value=mock_reader):
        res = ocr_screenshot_bytes(_make_png_bytes())

    assert res.success is True
    assert res.texts == []
    assert res.confidences == []


def test_ocr_invalid_png_bytes_returns_error():
    mock_reader = MagicMock()
    with patch("ocr_service._get_ocr_reader", return_value=mock_reader):
        res = ocr_screenshot_bytes(b"not-a-valid-png")

    assert res.success is False
    assert res.error is not None
    assert res.texts == []


def test_ocr_missing_model_returns_error():
    with patch("ocr_service._vision_available", return_value=False), \
         patch("ocr_service._get_ocr_reader", side_effect=RuntimeError("Model download failed")):
        res = ocr_screenshot_bytes(_make_png_bytes())

    assert res.success is False
    assert "Model download failed" in (res.error or "")
    assert res.texts == []


def test_ocr_deduplicates_and_filters_low_confidence():
    mock_reader = MagicMock()
    mock_reader.readtext.return_value = [
        (None, "Yêu Cầu Báo Giá", 0.95),
        (None, "Yêu Cầu Báo Giá", 0.88),  # duplicate
        (None, "blurry noise", 0.25),      # below 0.5 threshold
        (None, "   ", 0.99),               # whitespace only
        (None, "WILDTRAK", 0.78),
    ]
    with patch("ocr_service._vision_available", return_value=False), \
         patch("ocr_service._get_ocr_reader", return_value=mock_reader):
        res = ocr_screenshot_bytes(_make_png_bytes())

    assert res.success is True
    assert res.texts == ["Yêu Cầu Báo Giá", "WILDTRAK"]
    assert res.confidences == [0.95, 0.78]


@pytest.mark.asyncio
async def test_run_ocr_async_non_blocking_and_concurrent():
    mock_reader = MagicMock()
    mock_reader.readtext.return_value = [(None, "Báo Giá Ngay", 0.91)]
    png = _make_png_bytes()

    with patch("ocr_service._vision_available", return_value=False), \
         patch("ocr_service._get_ocr_reader", return_value=mock_reader):
        results = await asyncio.gather(run_ocr_async(png), run_ocr_async(png))

    assert all(isinstance(r, OCRResult) and r.success for r in results)
    assert all(r.texts == ["Báo Giá Ngay"] for r in results)


def test_ocr_explicit_easyocr_bypasses_vision():
    mock_reader = MagicMock()
    mock_reader.readtext.return_value = [(None, "EasyOCR Only", 0.93)]
    with patch("ocr_service._vision_available", return_value=True), \
         patch("ocr_service._run_apple_vision", side_effect=AssertionError("Should not call Vision")), \
         patch("ocr_service._get_ocr_reader", return_value=mock_reader):
        res = ocr_screenshot_bytes(_make_png_bytes(), backend="easyocr")

    assert res.success is True
    assert res.texts == ["EasyOCR Only"]


def test_ocr_explicit_gemini_uses_gemini_vision():
    with patch("ocr_service._run_gemini_vision", return_value=[("Gemini Text", 1.0)]) as mock_gem:
        res = ocr_screenshot_bytes(_make_png_bytes(), backend="gemini")

    mock_gem.assert_called_once()
    assert res.success is True
    assert res.texts == ["Gemini Text"]


def test_ocr_explicit_vision_unavailable_returns_error():
    with patch("ocr_service._vision_available", return_value=False):
        res = ocr_screenshot_bytes(_make_png_bytes(), backend="vision")

    assert res.success is False
    assert "not available" in (res.error or "").lower()


def test_ocr_unknown_backend_returns_error():
    res = ocr_screenshot_bytes(_make_png_bytes(), backend="nonexistent")
    assert res.success is False
    assert "Unknown OCR backend" in (res.error or "")
