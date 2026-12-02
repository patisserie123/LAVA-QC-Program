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
         patch("ocr_service._gemini_available", return_value=False), \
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
         patch("ocr_service._gemini_available", return_value=False), \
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
         patch("ocr_service._gemini_available", return_value=False), \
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
         patch("ocr_service._gemini_available", return_value=False), \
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
         patch("ocr_service._gemini_available", return_value=False), \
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


# ─────────────────────────────────────────────────────────────
# Gemini Vision OCR Resilience & Error Classification Tests
# ─────────────────────────────────────────────────────────────

class _FakeModel:
    def __init__(self, name: str, supported_actions=None):
        self.name = name
        self.supported_actions = supported_actions


class _FakeAPIError(Exception):
    def __init__(self, code: int, status: str, message: str, details=None, headers=None):
        super().__init__(f"{code} {status}. {message}")
        self.code = code
        self.status = status
        self.details = details or {}
        self.response = MagicMock(headers=headers or {})


@pytest.fixture(autouse=True)
def _isolate_gemini_state(monkeypatch):
    import ocr_service
    ocr_service._reset_gemini_state()
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_FALLBACK_MODELS", raising=False)
    yield
    ocr_service._reset_gemini_state()


def test_gemini_discovery_hierarchy_and_exclusions(monkeypatch):
    import ocr_service

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "custom-configured-flash")

    fake_models = [
        _FakeModel("models/gemini-embedding-001", ["embedContent"]),
        _FakeModel("models/gemini-3.5-flash-image", ["generateContent"]),
        _FakeModel("models/gemini-3.5-flash-lite", ["generateContent"]),
        _FakeModel("models/gemini-3.6-flash-preview", ["generateContent"]),
        _FakeModel("models/gemini-3.5-flash", ["generateContent"]),
        _FakeModel("models/gemini-2.5-pro", ["generateContent"]),
    ]
    fake_client = MagicMock()
    fake_client.models.list.return_value = fake_models

    candidates = ocr_service._build_candidate_models(fake_client, now_fn=lambda: 100.0)
    assert candidates == [
        "custom-configured-flash",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
    ]

    # Without configured model, preview flash is tier 3 (lower priority, not excluded)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    ocr_service._reset_gemini_state()
    fake_client.models.list.return_value = [
        _FakeModel("models/gemini-3.6-flash-preview", ["generateContent"]),
        _FakeModel("models/gemini-3.5-flash-lite", ["generateContent"]),
    ]
    candidates_no_cfg = ocr_service._build_candidate_models(fake_client, now_fn=lambda: 100.0)
    assert candidates_no_cfg == ["gemini-3.5-flash-lite", "gemini-3.6-flash-preview"]


def test_gemini_discovery_failure_uses_fallback_models(monkeypatch):
    import ocr_service

    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "gemini-3.5-flash,gemini-3.5-flash-lite")
    fake_client = MagicMock()
    fake_client.models.list.side_effect = RuntimeError("discovery down")

    candidates = ocr_service._build_candidate_models(fake_client, now_fn=lambda: 100.0)
    assert candidates == ["gemini-3.5-flash-lite", "gemini-3.5-flash"]


def test_gemini_503_retries_once_then_rotates(monkeypatch):
    import ocr_service

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-overloaded")

    fake_client = MagicMock()
    fake_client.models.list.return_value = [
        _FakeModel("models/gemini-healthy", ["generateContent"]),
    ]

    calls = []
    sleeps = []

    def fake_generate(model, contents, config=None):
        calls.append(model)
        if model == "gemini-overloaded":
            raise _FakeAPIError(503, "UNAVAILABLE", "High demand", headers={"retry-after": "0.5"})
        return MagicMock(text="LEARN MORE")

    fake_client.models.generate_content.side_effect = fake_generate

    res = ocr_service._run_gemini_vision(
        Image.new("RGB", (50, 50), "white"),
        sleep_fn=sleeps.append,
        rng_fn=lambda a, b: 0.5,
        monotonic_fn=lambda: 100.0,
        client_factory=lambda _k: fake_client,
    )
    assert res == [("LEARN MORE", 1.0)]
    # Retried gemini-overloaded once (2 calls), then rotated to gemini-healthy
    assert calls == ["gemini-overloaded", "gemini-overloaded", "gemini-healthy"]
    assert sleeps == [0.5]


def test_gemini_404_rotates_immediately_without_retry(monkeypatch):
    import ocr_service

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-deprecated")

    fake_client = MagicMock()
    fake_client.models.list.return_value = [
        _FakeModel("models/gemini-active", ["generateContent"]),
    ]

    calls = []
    sleeps = []

    def fake_generate(model, contents, config=None):
        calls.append(model)
        if model == "gemini-deprecated":
            raise _FakeAPIError(404, "NOT_FOUND", "Model not found")
        return MagicMock(text="SHOP NOW")

    fake_client.models.generate_content.side_effect = fake_generate

    res = ocr_service._run_gemini_vision(
        Image.new("RGB", (50, 50), "white"),
        sleep_fn=sleeps.append,
        monotonic_fn=lambda: 100.0,
        client_factory=lambda _k: fake_client,
    )
    assert res == [("SHOP NOW", 1.0)]
    assert calls == ["gemini-deprecated", "gemini-active"]
    assert sleeps == []


def test_gemini_429_billing_quota_stops_rotation(monkeypatch):
    import ocr_service

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    fake_client = MagicMock()
    fake_client.models.list.return_value = [
        _FakeModel("models/gemini-a", ["generateContent"]),
        _FakeModel("models/gemini-b", ["generateContent"]),
    ]
    fake_client.models.generate_content.side_effect = _FakeAPIError(
        429, "RESOURCE_EXHAUSTED", "Billing quota exceeded for account"
    )

    with pytest.raises(ocr_service._GeminiOCRError) as exc_info:
        ocr_service._run_gemini_vision(
            Image.new("RGB", (50, 50), "white"),
            monotonic_fn=lambda: 100.0,
            client_factory=lambda _k: fake_client,
        )

    assert exc_info.value.error_code == "quota_exceeded"
    assert fake_client.models.generate_content.call_count == 1


def test_gemini_429_free_tier_per_model_rotates_to_flash_lite(monkeypatch):
    import ocr_service

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.6-flash")
    fake_client = MagicMock()
    fake_client.models.list.return_value = [
        _FakeModel("models/gemini-3.5-flash-lite", ["generateContent"]),
    ]

    calls = []

    def fake_generate(model, contents, config=None):
        calls.append(model)
        if model == "gemini-3.6-flash":
            raise _FakeAPIError(
                429,
                "RESOURCE_EXHAUSTED",
                "Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, GenerateRequestsPerDayPerProjectPerModel-FreeTier",
            )
        return MagicMock(text="SIGN UP")

    fake_client.models.generate_content.side_effect = fake_generate

    res = ocr_service._run_gemini_vision(
        Image.new("RGB", (50, 50), "white"),
        monotonic_fn=lambda: 100.0,
        client_factory=lambda _k: fake_client,
    )
    assert res == [("SIGN UP", 1.0)]
    assert calls == ["gemini-3.6-flash", "gemini-3.5-flash-lite"]


def test_gemini_429_long_retry_delay_rotates_instead_of_aborting(monkeypatch):
    import ocr_service

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.6-flash")
    fake_client = MagicMock()
    fake_client.models.list.return_value = [
        _FakeModel("models/gemini-3.5-flash-lite", ["generateContent"]),
    ]

    calls = []

    def fake_generate(model, contents, config=None):
        calls.append(model)
        if model == "gemini-3.6-flash":
            raise _FakeAPIError(
                429,
                "RESOURCE_EXHAUSTED",
                "Rate limit exceeded",
                details={"error": {"details": [{"retryDelay": "35s"}]}},
            )
        return MagicMock(text="BOOK NOW")

    fake_client.models.generate_content.side_effect = fake_generate

    res = ocr_service._run_gemini_vision(
        Image.new("RGB", (50, 50), "white"),
        monotonic_fn=lambda: 100.0,
        client_factory=lambda _k: fake_client,
    )
    assert res == [("BOOK NOW", 1.0)]
    assert calls == ["gemini-3.6-flash", "gemini-3.5-flash-lite"]


def test_gemini_rpm_limiter_rotates_when_model_hits_rpm_cap(monkeypatch):
    import ocr_service

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.6-flash")
    fake_client = MagicMock()
    fake_client.models.list.return_value = [
        _FakeModel("models/gemini-3.5-flash-lite", ["generateContent"]),
    ]

    calls = []

    def fake_generate(model, contents, config=None):
        calls.append(model)
        return MagicMock(text="OK")

    fake_client.models.generate_content.side_effect = fake_generate

    # gemini-3.6-flash has a 5 RPM limit; 5 calls succeed on it, 6th rotates to gemini-3.5-flash-lite
    for _ in range(6):
        ocr_service._run_gemini_vision(
            Image.new("RGB", (50, 50), "white"),
            monotonic_fn=lambda: 100.0,
            client_factory=lambda _k: fake_client,
        )

    assert calls[:5] == ["gemini-3.6-flash"] * 5
    assert calls[5] == "gemini-3.5-flash-lite"


def test_gemini_uses_structured_json_config(monkeypatch):
    import ocr_service

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    fake_client = MagicMock()
    fake_client.models.list.return_value = [_FakeModel("models/gemini-3.5-flash-lite", ["generateContent"])]

    captured_configs = []

    def fake_generate(model, contents, config=None):
        captured_configs.append(config)
        return MagicMock(parsed=ocr_service._GeminiOCRPayload(lines=["RAPTOR", "Nhận Báo Giá"]), text=None)

    fake_client.models.generate_content.side_effect = fake_generate

    res = ocr_service._run_gemini_vision(
        Image.new("RGB", (50, 50), "white"),
        monotonic_fn=lambda: 100.0,
        client_factory=lambda _k: fake_client,
    )
    assert res == [("RAPTOR", 1.0), ("Nhận Báo Giá", 1.0)]
    cfg = captured_configs[0]
    assert cfg.response_mime_type == "application/json"
    assert cfg.response_schema is ocr_service._GeminiOCRPayload
    assert cfg.temperature == 0


def test_parse_gemini_ocr_response_priority_and_legacy_fallback(caplog):
    import ocr_service

    # Priority 1: JSON text with generic placeholder filtered out
    resp_json = MagicMock(parsed=None, text='{"lines": ["  WILDTRAK  ", "text", "", "Nhận Báo Giá"]}')
    assert ocr_service._parse_gemini_ocr_response(resp_json) == ["WILDTRAK", "Nhận Báo Giá"]

    # Priority 1: All generic placeholders -> empty list
    resp_generic = MagicMock(parsed=None, text='{"lines": ["text", "Text"]}')
    assert ocr_service._parse_gemini_ocr_response(resp_generic) == []

    # Priority 2: Legacy box_2d/label array logs warning and drops generic "text"
    legacy_payload = (
        '```json\n[\n'
        '{"box_2d": [10, 20, 30, 40], "label": "text"},\n'
        '{"box_2d": [50, 60, 70, 80], "label": "Nhận Báo Giá"}\n'
        ']\n```'
    )
    resp_legacy = MagicMock(parsed=None, text=legacy_payload)
    with caplog.at_level("WARNING"):
        parsed_legacy = ocr_service._parse_gemini_ocr_response(resp_legacy)
    assert parsed_legacy == ["Nhận Báo Giá"]
    assert "legacy box_2d/label" in caplog.text


def test_gemini_401_and_403_error_codes_fail_fast(monkeypatch):
    import ocr_service

    monkeypatch.setenv("GEMINI_API_KEY", "bad-key")
    fake_client = MagicMock()
    fake_client.models.list.return_value = [_FakeModel("models/gemini-a", ["generateContent"])]

    fake_client.models.generate_content.side_effect = _FakeAPIError(401, "UNAUTHENTICATED", "API key not valid")
    with pytest.raises(ocr_service._GeminiOCRError) as exc_401:
        ocr_service._run_gemini_vision(
            Image.new("RGB", (50, 50), "white"),
            monotonic_fn=lambda: 100.0,
            client_factory=lambda _k: fake_client,
        )
    assert exc_401.value.error_code == "authentication_failed"

    fake_client.models.generate_content.side_effect = _FakeAPIError(403, "PERMISSION_DENIED", "Caller does not have permission")
    with pytest.raises(ocr_service._GeminiOCRError) as exc_403:
        ocr_service._run_gemini_vision(
            Image.new("RGB", (50, 50), "white"),
            monotonic_fn=lambda: 100.0,
            client_factory=lambda _k: fake_client,
        )
    assert exc_403.value.error_code == "permission_denied"


def test_gemini_empty_text_returns_success_no_error(monkeypatch):
    import ocr_service

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    fake_client = MagicMock()
    fake_client.models.list.return_value = [_FakeModel("models/gemini-a", ["generateContent"])]
    fake_client.models.generate_content.return_value = MagicMock(text="   \n  ")

    with patch("ocr_service._run_gemini_vision", return_value=[]):
        res = ocr_screenshot_bytes(_make_png_bytes(), backend="gemini")

    assert res.success is True
    assert res.texts == []
    assert res.error is None
    assert res.error_code is None
