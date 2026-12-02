# Implementation Plan: Fixing 429 Model Rotation, Setting Gemini 3.5 Flash Lite as Default, and Enforcing RPM Limits

## 1. Why Quality Control Failed to Resolve the 429 Error

From the AI Studio quota screenshot (`2026-12-02`) and inspection of `ocr_service.py`:

1. **Discovery sorted `gemini-3.6-flash` ahead of `gemini-3.5-flash-lite`:**
   - `.env` had `GEMINI_MODEL="gemini-3.5-flash"`, and `_model_priority_key()` ranked `Stable Flash` (`tier = 0`, newest version first: `3.8`, `3.6`, `3.5`) above `Stable Flash-Lite` (`tier = 1`).
   - `Gemini 3.6 Flash` only allows **5 RPM** (and ~20–25 RPD), whereas `Gemini 3.5 Flash Lite` allows **15 RPM** and **500 RPD**.
2. **`_classify_gemini_error()` misclassified per-model `429` as project-wide `fail_fast`:**
   - In `ocr_service.py`, `429 RESOURCE_EXHAUSTED` checks:
     ```python
     is_project_wide = any(
         tok in lower
         for tok in ("project", "daily", "billing", "free_tier", "limit: 0", "per day")
     )
     ```
   - Gemini's **model-specific** free-tier RPM/RPD error messages include `"free_tier"` (e.g. `generate_content_free_tier_requests`), `"per day"`, and `"project"`. Matching those substrings caused `_classify_gemini_error()` to return `fail_fast` and **abort immediately**, never rotating to `gemini-3.5-flash-lite`.
3. **Long `Retry-After` / `retryDelay` aborted instead of rotating:**
   - In `_run_gemini_vision()`, if a `429` returned `action == "retry"` with a server `retryDelay` (e.g. `35s`) larger than `remaining_after` (`20s` deadline), the loop raised `_GeminiOCRError("...exceeded latency budget during retry")` instead of rotating to the next candidate model.
4. **Concurrency limit ≠ RPM rate limit:**
   - `GEMINI_MAX_CONCURRENT_REQUESTS = 3` only bounds *simultaneous* in-flight calls. If 3 requests complete in 1 second each, the pipeline still fires at ~180 RPM and immediately trips the 5 RPM / 15 RPM ceiling.

---

## 2. How to Guarantee We Never Exceed Requests Per Minute (RPM)

Add a **thread-safe sliding-window rate limiter** (`_GeminiRateLimiter`) in `ocr_service.py` keyed per model:

1. **Per-Model 60-Second Sliding Window:**
   - Maintain a `collections.deque[float]` of monotonic request timestamps per `model_name` over the last `60.0` seconds (protected by a lock).
   - **Default RPM budgets (configurable via env, set to actual limits):**
     - `GEMINI_RPM_LIMIT` (default `15` for `gemini-3.5-flash-lite`, matching its actual `15 RPM` limit).
     - `GEMINI_FLASH_RPM_LIMIT` (default `5` for `5 RPM` models like `3.6`/`3.8` if rotated to).
2. **Pre-Request Gate (Wait or Rotate):**
   - Before calling `client.models.generate_content(model=model_name, ...)`:
     - Prune timestamps older than `now - 60.0`.
     - If `len(window) < rpm_limit`: record `now` and proceed immediately.
     - If `len(window) >= rpm_limit`: compute `wait_sec = 60.0 - (now - window[0]) + 0.05`.
       - If another candidate model in `candidates` has available RPM capacity **and** `wait_sec > 2.0`, **rotate immediately** to that model instead of stalling.
       - Otherwise, if `wait_sec < remaining_deadline`, `sleep_fn(wait_sec)` and then record & proceed.
       - If `wait_sec >= remaining_deadline`, rotate to the next model (or fail with `quota_exceeded` if all candidates are rate-limited beyond the deadline).
3. **Why This Works Under Concurrent Audits:**
   - Because the rate limiter is shared across all worker threads in the process, even if `DEFAULT_CONCURRENCY=8` placements run in parallel, total Gemini requests to `gemini-3.5-flash-lite` are strictly capped below 15 RPM.

---

## 3. Code & Configuration Changes

1. **Set `gemini-3.5-flash-lite` as Default (`.env` & `ocr_service.py`):**
   - Update `.env`: set `GEMINI_MODEL="gemini-3.5-flash-lite"`.
   - Update `_model_priority_key()` or `DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"` so when `GEMINI_MODEL` is unset, `gemini-3.5-flash-lite` (15 RPM / 500 RPD) is prioritized first, or `GEMINI_MODEL` is always tried first.
2. **Fix `429` Classification & Rotation (`ocr_service.py`):**
   - In `_classify_gemini_error()`, only treat `429` as `fail_fast` when it is unmistakably a hard account/billing block (`"billing"`, `"limit: 0"` with no `model` in quota details, or `"api_key"`).
   - For model-scoped `429` (including `"free_tier"`, `"per day"`, RPM/RPD limits mentioning a model or `GenerateRequestsPerMinutePerProjectPerModel` / `GenerateRequestsPerDayPerProjectPerModel`):
     - Return `("rotate", "quota_exceeded", retry_after)` when `retry_after` is `None` or exceeds a short threshold (e.g. `> 5.0s`), and record a cooldown in `_model_health` using `retry_after` (e.g. `60s` for RPD or `retry_after` for RPM) so subsequent placements immediately skip the exhausted model.
     - Only retry the *same* model on `429` if `retry_after` is short (`<= 5.0s` and fits within `remaining_after`); otherwise **rotate** to the next candidate model immediately instead of raising a deadline error.
3. **Add `_GeminiRateLimiter` & Transition Logging (`ocr_service.py`):**
   - Integrate the sliding-window rate limiter into `_run_gemini_vision()`, injecting `monotonic_fn` and `sleep_fn` so unit tests remain deterministic.
   - Log every model rotation and cooldown transition with `model_name`, `reason` (`rpm_cap`, `quota_exceeded`, `retry_after_exceeds_budget`, `model_unavailable`, `transient_unavailable`), and `cooldown_sec` so future quota issues are easy to debug from logs alone.
   - Reset the rate limiter in `_reset_gemini_state()`.
4. **Unit Tests (`tests/test_ocr_service.py`):**
   - Test that a `429` with `"GenerateRequestsPerDayPerProjectPerModel-FreeTier"` (free-tier per-model RPD/RPM) **rotates** from `gemini-3.6-flash` to `gemini-3.5-flash-lite` and succeeds.
   - Test that a `429` with a `35s` `retryDelay` (> `20s` deadline) **rotates** to the next model instead of aborting.
   - Test that `_GeminiRateLimiter` blocks/paces or rotates once `rpm_limit` is reached within 60 seconds, and never exceeds `rpm_limit` calls in any 60-second window.

---

## 4. Verification Plan

1. Run `.venv/bin/pytest` to verify all unit and integration tests pass.
2. Run a live smoke test of `ocr_screenshot_bytes(..., backend="gemini")` to confirm `gemini-3.5-flash-lite` is used by default and succeeds.
