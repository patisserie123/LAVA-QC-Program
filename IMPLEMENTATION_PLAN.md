# QC Antigravity Pipeline — Improved Implementation Plan

## 1. Root Cause of the `checks/6` Regression (Verified from `checks/6/report.json`)

Every one of the 20 failed placements in `checks/6/report.json` failed with:
> `"Check 1 (Load): Placement exceeded maximum runtime limit of 90s."`

### Why 8 impressions was NOT the problem (and why 50 impressions was)
1. **The `len(discovered) > 0` early-exit was accidentally replaced:** In `runner.py:535`, the original adaptive stop condition:
   ```python
   if len(discovered) > 0 and impressions_without_new_creative >= MAX_ADAPTIVE_CONSECUTIVE:
       break
   ```
   was replaced with:
   ```python
   if len(discovered) == 0 and total_impressions >= MAX_ADAPTIVE_CONSECUTIVE:
       break
   ```
2. **Placements *did* get an ad on impression 1:** Because `len(discovered)` became `>= 1` on the first impression, `len(discovered) == 0` evaluated to `False`. The loop **never exited early** and attempted to run all `HARD_CAP_IMPRESSIONS` (**50** impressions).
3. **50 animated impressions exceed the 90s `PLACEMENT_TIMEOUT`:** With `ANIMATION_INTERVAL = 1.0` and `stable_count >= 3`, each animated impression takes ~4–10s. Running 50 impressions takes ~200–500s, so `asyncio.wait_for(..., timeout=90)` in `audit_service.py:298-311` killed all 20 placements and discarded their discovered creatives.
4. **Why `457251220` was the sole exception:** In `checks/6/summary.md`, `457251220` served static creatives (88% rotation on Creative 1). Static creatives exit `capture_creative_frames` after 1.0s, allowing all 50 impressions to finish just under the 90s timeout.

### Secondary capture bug in `capture_creative_frames`
In `runner.py:223-227`, the `page.screenshot(type="png", clip=box)` fallback for cross-origin iframes was only applied to **Frame 1**. **Frame 2** (`runner.py:245`) and **Frames 3+** (`runner.py:264`) still called `banner_elem.screenshot()` alone, which returns blank for transparent `ins.dcmads` wrappers over cross-origin iframes.

---

## 2. Pipeline Failure Stages & Balanced Instrumentation

Because returning `[]` conflates distinct failure modes, every stage of the pipeline must be instrumented:

| Stage | Pipeline Step | Signals / Metrics Tracked |
| --- | --- | --- |
| **1. Navigation / Init** | `page.goto` / `page.reload` | `navigation_failures`: count of goto/reload exceptions or timeouts |
| **2. Ad Request Execution** | `dcmads.js` & ad-server network calls | `dcm_script_requested`, `ad_requests_sent`, `ad_requests_failed` (HTTP `>= 400` or `requestfailed` for `googletagservices.com`, `doubleclick.net`, `googlesyndication.com`), `adsafe_requests` |
| **3. Banner / Iframe Rendering** | `find_banner_element` & frame creation | `render_failures` (`find_banner_element` returned `None`), `iframe_count` observed on page |
| **4. Creative Discovery** | `discovered` matching | `time_to_first_creative` (impression index & elapsed seconds), `discovered_creatives`, `time_between_discoveries` |
| **5. Creative Capture** | `_screenshot_banner` & blank check | `capture_failures` (element found, screenshot `None` or blank/solid), `clip_fallback_used` count |
| **6. Animation Stabilisation** | `ANIMATION_INTERVAL = 1.0`, `stable_count >= 3` | `animation_timeouts` (hit `max_timeout=10s` before 3 stable frames), `stabilisation_durations` |
| **7. Deduplication & Storage** | `PHASH_THRESHOLD = 10`, URL decoding | `duplicate_creatives`, `adurl_decoded_count`, `termination_reason` |

---

## 3. Code Changes

### 3.1 Fix `capture_creative_frames` (`runner.py`)
- Extract a shared helper `_screenshot_banner(banner_elem, page) -> tuple[Optional[Image.Image], Optional[bytes], bool]`:
  - Attempt `banner_elem.screenshot(type="png")`.
  - If `is_blank_or_solid_image(img)` is `True`, fetch `box = await banner_elem.bounding_box()` and fall back to `await page.screenshot(type="png", clip=box)` (recording `clip_fallback_used = True`).
- Use `_screenshot_banner(banner_elem, page)` consistently across **Frame 1**, **Frame 2** (static check), and **Frames 3+** (animation stabilisation loop).
- Keep `PHASH_THRESHOLD = 10`, `ANIMATION_INTERVAL = 1.0`, and `stable_count >= 3`.

### 3.2 Restore Adaptive Exit & Bound Initial Discovery (`runner.py`)
Do **not** blindly bump `MAX_INITIAL_DISCOVERY_IMPRESSIONS` to 30 as a permanent fix—30 failed impressions (at ~3s+ each for `find_banner_element` timeouts) would consume ~90s and push placements directly into `PLACEMENT_TIMEOUT` while masking upstream network/render issues.

Instead:
- Keep `MAX_INITIAL_DISCOVERY_IMPRESSIONS = 8` (or `10` max) as a bounded initial discovery ceiling, and **restore** the `len(discovered) > 0` adaptive exit:
```python
if len(discovered) == 0:
    if total_impressions >= MAX_INITIAL_DISCOVERY_IMPRESSIONS:
        logger.warning(
            "Placement %s failed initial discovery after %d impressions (nav_err=%d, ad_req_fail=%d, render_fail=%d, capture_fail=%d)",
            placement_id,
            total_impressions,
            metrics["navigation_failures"],
            metrics["ad_requests_failed"],
            metrics["render_failures"],
            metrics["capture_failures"],
        )
        metrics["termination_reason"] = "initial_discovery_exhausted"
        break
else:
    if impressions_without_new_creative >= MAX_ADAPTIVE_CONSECUTIVE:
        logger.info(
            "Placement %s completed adaptive sampling: %d creatives discovered in %d impressions",
            placement_id,
            len(discovered),
            total_impressions,
        )
        metrics["termination_reason"] = "adaptive_sampling_completed"
        break
```
- Apply the same `len(discovered) == 0` guard in the early `not banner_elem` (`runner.py:414`) and `final_img is None` (`runner.py:431`) branches so a non-rendering placement exits cleanly at `MAX_INITIAL_DISCOVERY_IMPRESSIONS` instead of burning all 50 impressions or hitting the 90s timeout.
- **Diagnostic rule:** Only if structured logs show `ad_requests_sent > 0`, `ad_requests_failed == 0`, and slow-loading placements legitimately needing > 8 impressions should `MAX_INITIAL_DISCOVERY_IMPRESSIONS` be tuned upward.

### 3.3 DoubleClick URL Decoding (`runner.py`)
- Extract a shared `_decode_landing_url(url: str) -> str` helper that unquotes `adurl=` when `adclick.g.doubleclick.net` is in `urlparse(url).netloc`.
- Use it in both `inspect_element_links` (Tier 1) and `resolve_click_target` (Tier 2).

---

## 4. Structured Logging (`runner.py`)

Add `logging` (`logger = logging.getLogger(__name__)`) and log each impression:

```python
logger.info(
    "Placement %s | Impression %d | Discovered: %d | New: %d | Streak: %d | AdReqs: %d (fail=%d) | RenderFail: %d | CaptureFail: %d",
    placement_id,
    total_impressions,
    len(discovered),
    new_creatives_this_impression,
    impressions_without_new_creative,
    metrics["ad_requests_sent"],
    metrics["ad_requests_failed"],
    metrics["render_failures"],
    metrics["capture_failures"],
)
```

---

## 5. Distinguish Failure from Exhaustion (`reporter/template.py`, `runner.py`, `audit_service.py`)

Add an explicit `outcome` field to `Placement` (defaulting to `"SUCCESS"` / `"FAIL"` compatible values so existing report consumers are unaffected):

| Outcome | Meaning |
| --- | --- |
| `SUCCESS` | At least one creative was discovered and captured, and sampling completed cleanly |
| `NO_CREATIVE_DISCOVERED` | Initial discovery ceiling reached without detecting/discovering any creative (`render_failures` / `ad_requests_failed` indicate where it stopped) |
| `CAPTURE_FAILURE` | Banner element(s) were detected, but capture/validation failed (`capture_failures > 0` and `len(discovered) == 0`) |
| `TIMEOUT` | Placement exceeded the 90s `PLACEMENT_TIMEOUT` execution budget |
| `PARTIAL_SUCCESS` | Some creatives were captured, but subsequent processing or sampling hit an error/timeout |

---

## 6. Verification Plan

1. **Apply the fixes** in `runner.py`, `reporter/template.py`, and `audit_service.py`.
2. **Run a targeted check** on `457251220`, `457251214`, and the `300x600` placements.
3. **Verify in logs & `report.json`**:
   - Placements exit cleanly via `adaptive_sampling_completed` (~9–15 impressions, well under 90s) instead of hitting 50 impressions / `PLACEMENT_TIMEOUT`.
   - Stage 2 (`ad_requests_sent`, `ad_requests_failed`) vs. Stage 3 (`render_failures`) vs. Stage 5 (`capture_failures`) are clearly separated.
   - Animated ads capture the final stabilized frame and decoded landing page URL.
4. **Run the test suite** (`pytest -q`) to confirm no regressions.
