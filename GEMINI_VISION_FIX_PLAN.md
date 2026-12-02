# Gemini Vision OCR Reliability & Error Handling Plan

## 1. Root Cause Summary & Diagnostic Context

**Diagnostic Snapshot:**
- **Timestamp:** `2026-12-02T09:38Z`
- **SDK / Runtime:** `google-genai==3.5.0` (Python 3.14, `.venv`)
- **Configured Model:** `GEMINI_MODEL="gemini-3.8-flash"` (in `.env` and `ocr_service.py` default)

**Findings from running `ocr_screenshot_bytes(..., backend="gemini")`:**

1. **Observed `503 UNAVAILABLE` on configured model:** Live requests to `gemini-3.8-flash` (and `gemini-3.7-flash`) returned `503 UNAVAILABLE` ("This model is currently experiencing high demand"), while `gemini-3.5-flash` and `gemini-3.5-flash-lite` succeeded on the same test image.
   - *Important distinction:* A `503` can reflect model-specific capacity exhaustion, temporary service degradation, or regional/broader service availability issues—and a `429` can reflect either a per-model rate limit or project-wide quota exhaustion. Rotating models helps model-specific issues, not service-wide outages or project-wide quota exhaustion. A single `503` during one diagnostic session must **not** be treated as permanent unhealthiness.
2. **No error classification, retry, or model rotation:** `_run_gemini_vision()` in `ocr_service.py` makes a single `client.models.generate_content()` call without explicit request timeouts, retry logic, or model rotation. Any transient `503`/`429` or deprecated `404` (`gemini-2.5-flash` returned `404 NOT_FOUND`) immediately fails `ocr_screenshot_bytes()`.
3. **Unstructured OCR errors in UI:** `OCRResult` only exposes `error: str | None`, forcing `static/app.js` to infer causes via substring matching (`isGeminiApiKeyError`), which risks misclassifying `403` permission/quota errors as invalid API keys.

---

## 2. Architecture & Design Changes

### A. Dynamic Model Discovery & Preference Hierarchy (`ocr_service.py`)

Replace static fallback lists with **dynamic model discovery** via `client.models.list()`, keeping **discovery metadata** strictly separate from **operational health state**:

1. **Discovery Cache (Metadata Only, 15-minute TTL):**
   - Stores which models exist and are eligible (`"generateContent"` in `supported_actions`, Gemini multimodal/text models).
   - **Specialized exclusions:** Exclude non-OCR models (`embedding`, `-image`, `tts`, `robotics`, `computer-use`, etc.).
   - **Preference Hierarchy (ordered, deduplicated, `models/` prefix stripped):**
     1. **Configured model:** `os.getenv("GEMINI_MODEL", "").strip()` (if set).
     2. **Stable Flash models** (non-preview, non-lite).
     3. **Stable Flash-Lite models** (non-preview).
     4. **Eligible Preview Flash models** (lower priority, not categorically excluded—useful if all stable Flash models are unavailable).
   - **Discovery Failure Recovery (Secondary Fallback):** If `models.list()` fails, fall back to `GEMINI_MODEL` (if set) plus the last-known-good discovered snapshot in memory, or a configurable `GEMINI_FALLBACK_MODELS` env var (never assumed alive—subject to the same error classification and health tracking).

2. **Shared Temporary Model Health State (Separate from Discovery Cache):**
   - Thread-safe in-memory `model_health` map shared across concurrent requests:
     ```python
     # Example structure:
     # model_id -> {"failure_type": str, "consecutive_failures": int, "retry_after": float}
     ```
   - **Threshold & Cooldown (No Hair-Trigger Circuit Breaking):** A single `503` increments `consecutive_failures` without immediately blacklisting the model. Once `consecutive_failures` reaches a threshold (e.g., `2`), the model enters a short cooldown (`retry_after = time.monotonic() + cooldown_sec`) so concurrent placements don't pile onto an overloaded model.
   - **Automatic Recovery Probe:** Once `retry_after` expires, the model becomes eligible again; a successful call resets its health entry. Models are **never** permanently removed for transient failures.

### B. Error Classification by Action (`ocr_service.py`)

Classify exceptions from `google.genai` (inspecting HTTP status codes, `APIError.code`, quota/retry metadata, and message details) into distinct actions and structured `error_code` values:

| Error Condition | Action | Structured `error_code` |
|---|---|---|
| `503 UNAVAILABLE`, connection error, read timeout | **Retry same model once** (bounded jittered/server delay), then **rotate** if budget remains | `"transient_unavailable"` |
| `429 RESOURCE_EXHAUSTED` (model-specific rate limit) | **Respect retry hint** (if within deadline), then **rotate** if appropriate | `"quota_exceeded"` |
| `429 RESOURCE_EXHAUSTED` (project-wide quota exhaustion) | **Stop rotating** immediately (switching models wastes requests) | `"quota_exceeded"` |
| `404 NOT_FOUND` or `400` unsupported/unknown model | **Rotate immediately** (do not retry a dead model ID) | `"model_unavailable"` |
| `400 INVALID_ARGUMENT` (malformed image/request payload) | **Fail immediately** | `"invalid_request"` |
| `401 UNAUTHENTICATED` or missing `GEMINI_API_KEY` | **Fail immediately** | `"authentication_failed"` |
| `403 PERMISSION_DENIED` | **Classify error details** (quota vs. permission/API restriction vs. auth) and **fail immediately** | `"permission_denied"` / `"quota_exceeded"` / `"authentication_failed"` |

- **Server-provided retry hints & deterministic testing:** Respect `Retry-After` / structured `RetryInfo` delay when present, falling back to `random.uniform(0.4, 1.2)` jitter, always clamped to `remaining_deadline`. Inject `sleep_fn`, `rng_fn`, and `monotonic_fn` into the retry helper so unit tests run deterministically with zero real sleeping.

### C. Bounded Total Latency & Concurrency Control (`ocr_service.py`)

Enforce a hard latency ceiling and prevent retry storms under concurrent placement processing:

1. **Monotonic Deadline & Real Request-Level Timeout:**
   - Establish `deadline = time.monotonic() + GEMINI_TOTAL_TIMEOUT_SEC` (e.g., `20.0s`) at the start of `_run_gemini_vision()`.
   - Before every attempt (and before any retry sleep), compute `remaining = deadline - time.monotonic()`; abort cleanly if `remaining <= 0`.
   - Pass an explicit per-request timeout via `types.HttpOptions(timeout=...)` capped to `remaining` (verifying `google-genai==3.5.0` unit/semantics—milliseconds vs. seconds—and disabling/capping SDK internal `retry_options` so SDK retries cannot silently exceed the deadline).
   - Clamp any retry sleep to `min(delay, remaining)` (or skip retry and return/rotate if insufficient time remains).
2. **Request Caps & Gemini-Specific Semaphore:**
   - `GEMINI_MAX_MODELS = 3`, `GEMINI_RETRIES_PER_MODEL = 1`.
   - Add a dedicated `GEMINI_MAX_CONCURRENT_REQUESTS` semaphore (e.g., `3`, configurable via env; separate from `OCR_MAX_CONCURRENCY`) so even if placement concurrency increases, simultaneous failures cannot trigger a retry storm.

### D. Preserve API Failure vs. "No Readable Text" Distinction (`ocr_service.py` → `runner.py` → `static/app.js`)

1. **Empty Extraction Is Not an Error:**
   - A valid HTTP 200 response with empty text (`raw_text.strip() == ""`) must continue returning `OCRResult(texts=[], success=True, error=None, error_code=None)`, which `runner.py` maps to `ocr_status="no_text"`—never `"failed"`.
2. **Structured `error_code` Propagation:**
   - Add `error_code: Optional[str] = None` to `OCRResult`.
   - Propagate `ocr_error_code` in `runner.py` (`_extract_ocr_and_cta()` and creative dicts).
   - Update `static/app.js` to key off `ocr_error_code`:
     - `"authentication_failed"` → show Gemini API key input in `#ocr-error-modal`.
     - `"permission_denied"` → show permission/API-access explanation (do not falsely claim the key format is invalid).
     - `"quota_exceeded"` → show quota/rate-limit explanation.
     - `"transient_unavailable"` → advise retrying or switching OCR to Apple Vision / EasyOCR.
     - Keep `isGeminiApiKeyError()` only as a fallback when `ocr_error_code` is absent.

### E. Configuration Precedence & Test Isolation (`.env`, `tests/test_ocr_service.py`)

1. **`.env`:** Update `GEMINI_MODEL` from `"gemini-3.8-flash"` (or leave unset so dynamic discovery selects the highest-priority healthy Flash model, keeping `GEMINI_MODEL` as an optional override).
2. **Test Isolation:**
   - Use `monkeypatch` in `tests/test_ocr_service.py` to isolate `GEMINI_API_KEY`, `GEMINI_MODEL`, and `GEMINI_FALLBACK_MODELS`, and reset both the discovery cache and `model_health` state between tests.
   - Mock `google.genai.Client` so tests never hit live endpoints or depend on `.env`.

---

## 3. Verification Plan

1. **Unit Tests (`tests/test_ocr_service.py`):**
   - Discovery hierarchy: configured model → stable Flash → stable Flash-Lite → eligible preview Flash; excludes `embedding` / `-image` / `tts`.
   - Discovery failure falls back to `GEMINI_MODEL` + `GEMINI_FALLBACK_MODELS` / last-known snapshot.
   - `503` retries once using injected `sleep_fn` (respecting `Retry-After` or jitter), updates `model_health` on consecutive failures, and rotates to next candidate.
   - `429` model-specific rotates after retry hint; `429` project-wide quota stops rotation immediately with `error_code="quota_exceeded"`.
   - `404` / unsupported-model `400` rotates immediately without retrying the dead model.
   - `401` fails fast with `"authentication_failed"`; `403` distinguishes `"permission_denied"` vs `"quota_exceeded"`; malformed `400` fails fast with `"invalid_request"`.
   - Monotonic deadline caps per-request `HttpOptions.timeout` and retry sleep; expired deadline aborts cleanly.
   - HTTP 200 with empty text returns `OCRResult(texts=[], success=True, error=None, error_code=None)`.
2. **Full Test Suite:** Run `.venv/bin/pytest` and confirm all existing + new tests pass.
3. **Live Smoke Check:** Run `ocr_screenshot_bytes(..., backend="gemini")` on a test banner image with text to verify end-to-end extraction succeeds.
