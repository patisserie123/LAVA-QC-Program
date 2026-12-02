# Implementation Plan: Structured Gemini Vision OCR Output & Strict Response Parsing

## 1. Root Cause Analysis (Check 53)

In Check 53, all three placements used `gemini-3.5-flash-lite` with the unconstrained prompt `"Extract all visible text from the image. Return each line as a separate string."` and `splitlines()` parsing:

| Placement | Dimensions | Aspect Ratio | Observed Output |
|---|---|---|---|
| `457098865` | `300x600` | `0.50` | Markdown-fenced `[{"box_2d": [...], "label": "..."}]` JSON; real text was inside `"label"`, so CTA matched via substring, but `extracted_texts` and `cta_text` contained raw JSON. |
| `457251226` | `728x90` | `8.09` | Clean plain-text lines; passed. |
| `457251229` | `635x100` | `6.35` | Markdown-fenced `[{"box_2d": [...], "label": "text"}]` JSON with generic `"text"` labels; no real copy extracted, causing Check 4 to fail. |

**Key takeaway:** `457251226` (`8.09`) is actually *more* panoramic than `457251229` (`6.35`), so the failure cannot be attributed to wide/short aspect ratios generally. Rather, without `response_mime_type` / `response_schema` or `temperature=0`, `gemini-3.5-flash-lite` exhibits non-deterministic mode switching between plain-text transcription and 2D spatial `box_2d` detection (which can vary by creative content, preprocessing, or request-level model variability).

---

## 2. Proposed Changes (`ocr_service.py`)

### Fix 1: Enforce Structured JSON Output & Focused Transcription Prompt

1. **Pydantic Response Schema:**
   - Define `_GeminiOCRPayload(BaseModel)` (distinct from the existing `OCRResult` dataclass in `ocr_service.py`):
     ```python
     class _GeminiOCRPayload(BaseModel):
         lines: list[str]
     ```
2. **Generation Config:**
   - Update `types.GenerateContentConfig(...)` in `_run_gemini_vision()` to include:
     - `response_mime_type="application/json"`
     - `response_schema=_GeminiOCRPayload`
     - `temperature=0` (reduces sampling variability)
     - Existing `http_options=types.HttpOptions(timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1))`
3. **Prompt (Focused on Transcription, Not Duplicating Schema):**
   - Replace the vague 1-line prompt with a clear transcription-only instruction:
     ```text
     Transcribe all readable text visible in the provided image.
     Requirements:
     - Capture every visible text element, including small disclaimers, brand names, slogans, and CTA buttons.
     - Preserve the original spelling, Vietnamese diacritics, capitalization, and punctuation.
     - Keep each visually distinct text line as a separate entry.
     - Do not describe the image or identify text locations.
     - Do not replace unreadable text with generic labels such as "text".
     - Do not invent or infer text that cannot be read.
     ```

### Fix 2: Strict Parsing Hierarchy (`_parse_gemini_ocr_response`)

Because `response_schema` guarantees JSON *shape* (`{"lines": [...]}`) but not semantic quality (the model could still return `{"lines": ["text", "text"]}`), implement a strict two-tier parser:

1. **Priority 1 — Expected Schema:**
   - Prefer `response.parsed` when present and valid (`_GeminiOCRPayload` or `dict` with `"lines"`), otherwise parse `response.text` with `json.loads()`.
   - Validate that the parsed payload is a `dict` (or `_GeminiOCRPayload`) containing `"lines"` as a `list` where every element is a `str`.
   - Trim each string, drop empty entries, and filter out generic placeholder tokens (e.g., `"text"` case-insensitive).
2. **Priority 2 — Legacy Compatibility Fallback (Only When Schema Parsing Does Not Apply):**
   - If a response arrives as a JSON array of `{"box_2d": ..., "label": ...}` objects (including inside ` ```json ` fences):
     - Log a warning (`logger.warning("Gemini OCR received legacy box_2d/label response format")`).
     - Extract `"label"` values **only** if they are non-empty strings and not generic placeholders (`"text"`, `"label"`, etc.).
     - Never copy `box_2d` coordinates or JSON brackets/fences into `extracted_texts`.
   - If the response is plain text (non-JSON fallback for unexpected/mocked responses), strip markdown fences and ignore raw JSON/bracket lines.

---

## 3. Verification Plan

1. **Unit Tests (`tests/test_ocr_service.py`):**
   - Verify `GenerateContentConfig` is constructed with `response_mime_type="application/json"`, `response_schema=_GeminiOCRPayload`, and `temperature=0`.
   - Verify Priority 1 parsing for `response.parsed` and JSON `response.text` (`{"lines": [...]}`), including trimming and filtering generic `"text"` placeholders.
   - Verify Priority 2 legacy `box_2d`/`label` array parsing logs a warning, extracts real labels, and drops `"label": "text"` placeholders without leaking JSON syntax.
2. **Full Test Suite:** Run `.venv/bin/pytest` and confirm all tests pass.
3. **Live Smoke Check on Check 53 Screenshots:**
   - Run `ocr_screenshot_bytes(..., backend="gemini")` against:
     - `output/36796573/checks/53/457098865/creative_01.png`
     - `output/36796573/checks/53/457251229/creative_01.png`
   - Confirm both return clean `extracted_texts` without JSON/fences or `"label": "text"` artifacts.
