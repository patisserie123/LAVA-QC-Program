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
from collections import deque
import io
import json
import logging
import os
import random
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import numpy as np
from PIL import Image
from pydantic import BaseModel

logger = logging.getLogger(__name__)

_ocr_reader = None
_ocr_reader_lock = threading.Lock()
_ocr_semaphore: Optional[asyncio.Semaphore] = None
_ocr_semaphore_lock = threading.Lock()

OCR_LANGUAGES = ["vi", "en"]
VISION_LANGUAGES = ["vi-VN", "en-US"]
OCR_CONFIDENCE_THRESHOLD = 0.5
OCR_MAX_CONCURRENCY = 1
UPSCALE_MIN_EDGE_PX = 400

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_DISCOVERY_TTL_SEC = 900.0
GEMINI_HEALTH_COOLDOWN_SEC = 60.0
GEMINI_HEALTH_FAILURE_THRESHOLD = 2
GEMINI_TOTAL_TIMEOUT_SEC = 20.0
GEMINI_MAX_MODELS = 3
GEMINI_RETRIES_PER_MODEL = 1
GEMINI_MAX_RETRY_DELAY_SEC = 5.0
GEMINI_RPM_LIMIT = max(1, int(os.getenv("GEMINI_RPM_LIMIT", "15")))
GEMINI_FLASH_RPM_LIMIT = max(1, int(os.getenv("GEMINI_FLASH_RPM_LIMIT", "5")))
GEMINI_MAX_CONCURRENT_REQUESTS = max(1, int(os.getenv("GEMINI_MAX_CONCURRENT_REQUESTS", "3")))

_gemini_sync_semaphore = threading.Semaphore(GEMINI_MAX_CONCURRENT_REQUESTS)
_discovery_lock = threading.Lock()
_discovery_cache: dict[str, Any] = {"models": [], "expires_at": 0.0}
_last_known_models: list[str] = []
_health_lock = threading.Lock()
_model_health: dict[str, dict[str, Any]] = {}

_EXCLUDED_MODEL_TOKENS = (
    "embedding",
    "-image",
    "tts",
    "robotics",
    "computer-use",
    "aqa",
    "imagen",
    "veo",
    "lyria",
    "nano-banana",
    "-live",
)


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
    error_code: str | None = None


class _GeminiOCRError(RuntimeError):
    def __init__(self, message: str, error_code: str):
        super().__init__(message)
        self.error_code = error_code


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


class _GeminiRateLimiter:
    """Thread-safe per-model 60s sliding-window RPM limiter."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._windows: dict[str, deque[float]] = {}

    @staticmethod
    def limit_for_model(model_name: str) -> int:
        return GEMINI_RPM_LIMIT if "lite" in (model_name or "").lower() else GEMINI_FLASH_RPM_LIMIT

    def reset(self) -> None:
        with self._lock:
            self._windows.clear()

    def try_acquire(
        self,
        model_name: str,
        *,
        remaining: float,
        has_alternative: bool,
        now_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> tuple[bool, float]:
        """Attempt to acquire an RPM slot for model_name.

        Returns (acquired, wait_sec). If pacing would exceed remaining budget or
        an alternative model is available while wait > 2s, returns (False, wait_sec)
        so the caller can rotate immediately.
        """
        limit = self.limit_for_model(model_name)
        while True:
            with self._lock:
                now = now_fn()
                window = self._windows.setdefault(model_name, deque())
                cutoff = now - 60.0
                while window and window[0] <= cutoff:
                    window.popleft()
                if len(window) < limit:
                    window.append(now)
                    return (True, 0.0)
                wait_sec = max(0.05, 60.0 - (now - window[0]) + 0.05)

            if (has_alternative and wait_sec > 2.0) or wait_sec >= remaining:
                return (False, wait_sec)
            sleep_fn(wait_sec)


_rate_limiter = _GeminiRateLimiter()


def _reset_gemini_state() -> None:
    """Clear discovery cache, rate limiter, and temporary model health state (used in tests)."""
    with _discovery_lock:
        _discovery_cache["models"] = []
        _discovery_cache["expires_at"] = 0.0
        _last_known_models.clear()
    with _health_lock:
        _model_health.clear()
    _rate_limiter.reset()


def _normalize_model_name(name: str) -> str:
    name = (name or "").strip()
    return name[7:] if name.startswith("models/") else name


def _is_eligible_ocr_model(model_obj: Any) -> bool:
    name = _normalize_model_name(getattr(model_obj, "name", ""))
    lower = name.lower()
    if "gemini" not in lower:
        return False
    if any(tok in lower for tok in _EXCLUDED_MODEL_TOKENS):
        return False
    actions = getattr(model_obj, "supported_actions", None)
    if actions is not None and "generateContent" not in actions:
        return False
    return True


def _model_priority_key(name: str) -> tuple[int, tuple[int, ...], str]:
    lower = name.lower()
    is_preview = "preview" in lower
    is_flash = "flash" in lower
    is_lite = "lite" in lower

    if is_flash and not is_preview and not is_lite:
        tier = 0  # Stable Flash
    elif is_flash and is_lite and not is_preview:
        tier = 1  # Stable Flash-Lite
    elif is_flash and is_preview:
        tier = 2  # Eligible Preview Flash
    else:
        tier = 3  # Other eligible Gemini multimodal models

    nums = tuple(-int(n) for n in re.findall(r"\d+", lower))
    return (tier, nums, lower)


def _discover_gemini_models(
    client: Any,
    *,
    force_refresh: bool = False,
    now_fn: Callable[[], float] = time.monotonic,
) -> list[str]:
    now = now_fn()
    with _discovery_lock:
        if not force_refresh and _discovery_cache["models"] and now < _discovery_cache["expires_at"]:
            return list(_discovery_cache["models"])

    try:
        raw_models = list(client.models.list())
        eligible = [_normalize_model_name(m.name) for m in raw_models if _is_eligible_ocr_model(m)]
        eligible.sort(key=_model_priority_key)
        with _discovery_lock:
            _discovery_cache["models"] = list(eligible)
            _discovery_cache["expires_at"] = now_fn() + GEMINI_DISCOVERY_TTL_SEC
            if eligible:
                _last_known_models[:] = list(eligible)
        return eligible
    except Exception as exc:
        logger.warning("Gemini model discovery failed: %s", exc)
        with _discovery_lock:
            if _last_known_models:
                return list(_last_known_models)
        env_fallbacks = [
            _normalize_model_name(m)
            for m in os.getenv("GEMINI_FALLBACK_MODELS", "").split(",")
            if m.strip()
        ]
        return env_fallbacks


def _build_candidate_models(
    client: Any,
    *,
    now_fn: Callable[[], float] = time.monotonic,
) -> list[str]:
    configured = _normalize_model_name(os.getenv("GEMINI_MODEL", ""))
    discovered = _discover_gemini_models(client, now_fn=now_fn)

    preferred: list[str] = []
    if configured:
        preferred.append(configured)
    elif not discovered or DEFAULT_GEMINI_MODEL in discovered:
        preferred.append(DEFAULT_GEMINI_MODEL)

    ordered: list[str] = []
    for m in preferred + discovered:
        if m and m not in ordered:
            ordered.append(m)

    now = now_fn()
    healthy: list[str] = []
    cooling: list[str] = []
    with _health_lock:
        for m in ordered:
            info = _model_health.get(m)
            if info and info.get("retry_after", 0.0) > now:
                cooling.append(m)
            else:
                healthy.append(m)

    candidates = healthy if healthy else cooling
    return candidates[:GEMINI_MAX_MODELS]


def _record_model_success(model_name: str) -> None:
    with _health_lock:
        _model_health.pop(model_name, None)


def _record_model_failure(
    model_name: str,
    failure_type: str,
    *,
    now_fn: Callable[[], float] = time.monotonic,
    cooldown_sec: float = GEMINI_HEALTH_COOLDOWN_SEC,
    immediate_cooldown: bool = False,
) -> float:
    with _health_lock:
        entry = _model_health.get(model_name, {"consecutive_failures": 0})
        count = int(entry.get("consecutive_failures", 0)) + 1
        active_cooldown = cooldown_sec if (immediate_cooldown or count >= GEMINI_HEALTH_FAILURE_THRESHOLD) else 0.0
        retry_after = now_fn() + active_cooldown if active_cooldown > 0 else 0.0
        _model_health[model_name] = {
            "failure_type": failure_type,
            "consecutive_failures": count,
            "retry_after": retry_after,
        }
        if active_cooldown > 0:
            logger.warning(
                "Gemini OCR model cooldown: model=%s reason=%s cooldown_sec=%.1f consecutive_failures=%d",
                model_name,
                failure_type,
                active_cooldown,
                count,
            )
        return active_cooldown


def _extract_retry_after_seconds(exc: Exception) -> Optional[float]:
    resp = getattr(exc, "response", None)
    headers = getattr(resp, "headers", None)
    if headers and hasattr(headers, "get"):
        raw = headers.get("retry-after") or headers.get("Retry-After")
        if raw:
            try:
                return max(0.0, float(raw))
            except (TypeError, ValueError):
                pass
    details = getattr(exc, "details", None)
    if isinstance(details, dict):
        err_obj = details.get("error", details)
        for item in err_obj.get("details", []) if isinstance(err_obj, dict) else []:
            if isinstance(item, dict) and "retryDelay" in item:
                m = re.match(r"^(\d+(?:\.\d+)?)s$", str(item["retryDelay"]).strip())
                if m:
                    return max(0.0, float(m.group(1)))
    return None


def _classify_gemini_error(exc: Exception) -> tuple[str, str, Optional[float]]:
    """Classify a Gemini exception into (action, error_code, retry_after_sec).

    action is one of: 'retry', 'rotate', 'fail_fast'.
    """
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    msg = str(exc)
    lower = msg.lower()
    retry_after = _extract_retry_after_seconds(exc)

    if code == 401 or "unauthenticated" in status or "api key not valid" in lower or "api_key_invalid" in lower:
        return ("fail_fast", "authentication_failed", None)

    if code == 403 or "permission_denied" in status:
        if any(tok in lower for tok in ("quota", "rate limit", "resource_exhausted")):
            return ("fail_fast", "quota_exceeded", None)
        if "api key" in lower:
            return ("fail_fast", "authentication_failed", None)
        return ("fail_fast", "permission_denied", None)

    if code == 404 or "not_found" in status:
        return ("rotate", "model_unavailable", None)

    if code == 400 or "invalid_argument" in status:
        if any(tok in lower for tok in ("model", "not supported", "not found", "deprecated")):
            return ("rotate", "model_unavailable", None)
        return ("fail_fast", "invalid_request", None)

    if code == 429 or "resource_exhausted" in status:
        is_account_blocked = any(
            tok in lower for tok in ("billing", "api_key_invalid", "api key not valid")
        )
        if is_account_blocked:
            return ("fail_fast", "quota_exceeded", retry_after)
        is_daily_or_long = (
            "per day" in lower
            or "perday" in lower
            or "daily" in lower
            or retry_after is None
            or retry_after > GEMINI_MAX_RETRY_DELAY_SEC
        )
        if is_daily_or_long:
            return ("rotate", "quota_exceeded", retry_after)
        return ("retry", "quota_exceeded", retry_after)

    if code == 503 or "unavailable" in status or isinstance(exc, (TimeoutError, ConnectionError)) or "timed out" in lower or "timeout" in lower:
        return ("retry", "transient_unavailable", retry_after)

    return ("fail_fast", "ocr_error", None)


class _GeminiOCRPayload(BaseModel):
    lines: list[str]


_GEMINI_OCR_PROMPT = """Transcribe all readable text visible in the provided image.
Requirements:
- Capture every visible text element, including small disclaimers, brand names, slogans, and CTA buttons.
- Preserve the original spelling, Vietnamese diacritics, capitalization, and punctuation.
- Keep each visually distinct text line as a separate entry.
- Do not describe the image or identify text locations.
- Do not replace unreadable text with generic labels such as "text".
- Do not invent or infer text that cannot be read."""

_GENERIC_OCR_PLACEHOLDERS = {"text", "label", "unknown", "none", "n/a"}


def _clean_ocr_lines(raw_lines: list[Any]) -> list[str]:
    out: list[str] = []
    for item in raw_lines:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()
        if not cleaned or cleaned.lower() in _GENERIC_OCR_PLACEHOLDERS:
            continue
        out.append(cleaned)
    return out


def _strip_markdown_fences(raw_text: str) -> str:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _parse_gemini_ocr_response(response: Any) -> list[str]:
    """Parse Gemini OCR response with strict schema priority and legacy fallback."""
    # Priority 1: Structured response.parsed
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, _GeminiOCRPayload):
        return _clean_ocr_lines(parsed.lines)
    if isinstance(parsed, dict) and isinstance(parsed.get("lines"), list):
        if all(isinstance(x, str) for x in parsed["lines"]):
            return _clean_ocr_lines(parsed["lines"])

    raw_text = getattr(response, "text", None) or ""
    cleaned_text = _strip_markdown_fences(raw_text)
    if not cleaned_text:
        return []

    # Priority 1 (JSON text): {"lines": [...]}
    try:
        data = json.loads(cleaned_text)
    except (json.JSONDecodeError, TypeError, ValueError):
        data = None

    if isinstance(data, dict) and isinstance(data.get("lines"), list):
        if all(isinstance(x, str) for x in data["lines"]):
            return _clean_ocr_lines(data["lines"])
        return []

    # Priority 2: Legacy compatibility for [{"box_2d": [...], "label": "..."}] arrays
    if isinstance(data, list) and any(isinstance(item, dict) and "label" in item for item in data):
        logger.warning("Gemini OCR received legacy box_2d/label response format; extracting non-generic labels.")
        legacy_labels = [item.get("label") for item in data if isinstance(item, dict)]
        return _clean_ocr_lines(legacy_labels)

    if data is not None:
        return []

    # Plain-text fallback (never emit raw JSON brackets/fences)
    lines: list[str] = []
    for line in cleaned_text.splitlines():
        s = line.strip()
        if not s or s in {"[", "]", "{", "}"} or s.startswith("```"):
            continue
        if s.lower() in _GENERIC_OCR_PLACEHOLDERS:
            continue
        lines.append(s)
    return lines


def _compute_retry_delay(
    retry_after: Optional[float],
    remaining: float,
    *,
    rng_fn: Callable[[float, float], float] = random.uniform,
) -> float:
    base = retry_after if retry_after is not None else rng_fn(0.4, 1.2)
    return max(0.0, min(base, remaining))


def _run_gemini_vision(
    img: Image.Image,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
    rng_fn: Callable[[float, float], float] = random.uniform,
    monotonic_fn: Callable[[], float] = time.monotonic,
    client_factory: Optional[Callable[[str], Any]] = None,
) -> list[tuple[str, float]]:
    """Run OCR using Gemini Vision (google-genai SDK) with dynamic discovery,
    classified retries/rotation, and bounded monotonic latency.
    """
    api_key = _gemini_api_key()
    if not api_key:
        raise _GeminiOCRError("GEMINI_API_KEY is not configured in environment.", "authentication_failed")

    from google import genai
    from google.genai import types

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    with _gemini_sync_semaphore:
        client = client_factory(api_key) if client_factory else genai.Client(api_key=api_key)
        deadline = monotonic_fn() + GEMINI_TOTAL_TIMEOUT_SEC
        candidates = _build_candidate_models(client, now_fn=monotonic_fn)

        if not candidates:
            raise _GeminiOCRError(
                "No eligible Gemini Vision models available for OCR.",
                "model_unavailable",
            )

        last_err_msg = "Gemini Vision OCR failed."
        last_err_code = "transient_unavailable"

        for idx, model_name in enumerate(candidates):
            has_alternative = idx < len(candidates) - 1
            for attempt in range(1 + GEMINI_RETRIES_PER_MODEL):
                remaining = deadline - monotonic_fn()
                if remaining <= 0:
                    raise _GeminiOCRError(
                        f"Gemini Vision OCR exceeded {GEMINI_TOTAL_TIMEOUT_SEC:.0f}s latency budget. Last error: {last_err_msg}",
                        last_err_code,
                    )

                acquired, rpm_wait = _rate_limiter.try_acquire(
                    model_name,
                    remaining=remaining,
                    has_alternative=has_alternative,
                    now_fn=monotonic_fn,
                    sleep_fn=sleep_fn,
                )
                if not acquired:
                    last_err_code = "quota_exceeded"
                    last_err_msg = f"Local RPM cap reached for {model_name} (retry in {rpm_wait:.1f}s)."
                    logger.warning(
                        "Gemini OCR rotating model: model=%s reason=rpm_cap cooldown_sec=%.1f",
                        model_name,
                        rpm_wait,
                    )
                    _record_model_failure(
                        model_name,
                        "rpm_cap",
                        now_fn=monotonic_fn,
                        cooldown_sec=rpm_wait,
                        immediate_cooldown=True,
                    )
                    break

                remaining = deadline - monotonic_fn()
                if remaining <= 0:
                    raise _GeminiOCRError(
                        f"Gemini Vision OCR exceeded {GEMINI_TOTAL_TIMEOUT_SEC:.0f}s latency budget. Last error: {last_err_msg}",
                        last_err_code,
                    )

                timeout_ms = max(1000, int(remaining * 1000))
                config = types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_GeminiOCRPayload,
                    temperature=0,
                    http_options=types.HttpOptions(
                        timeout=timeout_ms,
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                )

                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=[
                            types.Part.from_bytes(data=png_bytes, mime_type="image/png"),
                            _GEMINI_OCR_PROMPT,
                        ],
                        config=config,
                    )
                    _record_model_success(model_name)
                    lines = _parse_gemini_ocr_response(response)
                    return [(line, 1.0) for line in lines]
                except Exception as exc:
                    action, error_code, retry_after = _classify_gemini_error(exc)
                    last_err_msg = str(exc)
                    last_err_code = error_code

                    if action == "fail_fast":
                        raise _GeminiOCRError(last_err_msg, error_code) from exc

                    cooldown = retry_after if (retry_after is not None and retry_after > 0) else GEMINI_HEALTH_COOLDOWN_SEC
                    _record_model_failure(
                        model_name,
                        error_code,
                        now_fn=monotonic_fn,
                        cooldown_sec=cooldown,
                        immediate_cooldown=(action == "rotate"),
                    )

                    if action == "rotate":
                        logger.warning(
                            "Gemini OCR rotating model: model=%s reason=%s cooldown_sec=%.1f",
                            model_name,
                            error_code,
                            cooldown,
                        )
                        break

                    # action == "retry"
                    if attempt < GEMINI_RETRIES_PER_MODEL:
                        remaining_after = deadline - monotonic_fn()
                        delay = _compute_retry_delay(retry_after, remaining_after, rng_fn=rng_fn)
                        if delay <= 0 or remaining_after <= delay or delay > GEMINI_MAX_RETRY_DELAY_SEC:
                            logger.warning(
                                "Gemini OCR rotating model: model=%s reason=retry_after_exceeds_budget cooldown_sec=%.1f",
                                model_name,
                                cooldown,
                            )
                            break
                        sleep_fn(delay)

        raise _GeminiOCRError(last_err_msg, last_err_code)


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
    except _GeminiOCRError as exc:
        return OCRResult(texts=[], success=False, error=str(exc), error_code=exc.error_code)
    except Exception as exc:
        return OCRResult(texts=[], success=False, error=str(exc), error_code="ocr_error")


async def run_ocr_async(png_bytes: bytes, backend: str = "auto") -> OCRResult:
    """Async entry point. Offloads inference to a thread; limits concurrency."""
    async with _get_semaphore():
        return await asyncio.to_thread(ocr_screenshot_bytes, png_bytes, backend)
