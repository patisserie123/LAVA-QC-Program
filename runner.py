"""
runner.py
─────────
Playwright Browser Execution Engine.
Features:
  - 1 persistent browser instance, isolated ephemeral BrowserContexts
  - Fixed Sampler: runs 20 impressions per placement
  - pHash Stabilization with 15s safety timeout
  - Per-impression brand safety (fw.adsafe) beacon capture
  - Click redirect simulation / resolution
  - DOM TreeWalker text extraction
  - Conditional DOM snapshotting (only saved on failure)
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import re
import time
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import parse_qs, urlparse

import imagehash
from PIL import Image
from playwright.async_api import Browser, BrowserContext, Page, async_playwright

from catalog import classify_cta_intent, detect_campaign_type, parse_landing_page
from config import (
    ANIMATION_INTERVAL_SEC as ANIMATION_INTERVAL,
    ANIMATION_MAX_TIMEOUT_SEC as ANIMATION_MAX_TIMEOUT,
    ANIMATION_STABLE_FRAMES_REQUIRED,
    ANIMATION_STABLE_THRESHOLD,
    IMPRESSIONS_PER_PLACEMENT,
    OPERATION_TIMEOUT_MS,
    PHASH_THRESHOLD,
    SOFT_PLACEMENT_BUDGET_SEC as SOFT_PLACEMENT_BUDGET,
    STATIC_CHECK_FRAMES_REQUIRED,
)
from ocr_service import run_ocr_async
from models import Creative, Placement

logger = logging.getLogger(__name__)


class BrowserManager:
    """Manages a single shared Playwright browser instance."""
    _playwright = None
    _browser: Optional[Browser] = None
    _lock = asyncio.Lock()

    @classmethod
    async def get_browser(cls) -> Browser:
        async with cls._lock:
            if cls._browser is None or not cls._browser.is_connected():
                cls._playwright = await async_playwright().start()
                cls._browser = await cls._playwright.chromium.launch(
                    headless=True,
                    args=[
                        "--no-sandbox",
                        "--disable-setuid-sandbox",
                        "--disable-dev-shm-usage",
                        "--disable-gpu",
                        "--disable-http-cache",
                        "--disk-cache-size=0",
                    ]
                )
            return cls._browser

    @classmethod
    async def close(cls):
        async with cls._lock:
            if cls._browser:
                await cls._browser.close()
                cls._browser = None
            if cls._playwright:
                await cls._playwright.stop()
                cls._playwright = None


def create_html_wrapper(tag_html: str) -> str:
    """Wraps the ad tag in a clean HTML document."""
    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Banner Ad Impression</title>
  <style>
    html, body {{
      margin: 0;
      padding: 0;
      background: transparent;
      overflow: hidden;
    }}
  </style>
</head>
<body>
{tag_html}
</body>
</html>
"""


def is_blank_or_solid_image(img: Image.Image) -> bool:
    """Checks if an image is completely uniform/solid color or blank."""
    extrema = img.getextrema()
    if isinstance(extrema, tuple) and len(extrema) == 3:
        if all(min_val == max_val for min_val, max_val in extrema):
            return True
    elif isinstance(extrema, tuple) and len(extrema) == 4:
        if all(min_val == max_val for min_val, max_val in extrema[:3]):
            return True
    return False


COMBINED_CREATIVE_SELECTOR = (
    "ins.dcmads img, "
    "ins.dcmads iframe, "
    "ins.dcmads a[href], "
    ".GoogleCreativeContainerClass, "
    "iframe:not([src='about:blank']), "
    "#banner, .banner"
)


async def find_banner_element(page: Page, timeout_ms: int = OPERATION_TIMEOUT_MS):
    """
    Finds the rendered banner element using a single combined selector query.
    Ensures readiness before returning.
    """
    # 1. Combined visible creative element query
    try:
        elem = await page.wait_for_selector(COMBINED_CREATIVE_SELECTOR, state="visible", timeout=timeout_ms)
        if elem:
            # If the creative is inside ins.dcmads, prefer the ins container for complete framing
            ins = await page.query_selector("ins.dcmads")
            if ins:
                box = await ins.bounding_box()
                if box and box["width"] > 10 and box["height"] > 10:
                    return ins
            box = await elem.bounding_box()
            if box and box["width"] > 10 and box["height"] > 10:
                return elem
    except Exception:
        pass

    # 2. Check for ins.dcmads marked processed
    try:
        ins = await page.query_selector("ins.dcmads[data-dcm-processed='y']")
        if ins:
            box = await ins.bounding_box()
            if box and box["width"] > 10 and box["height"] > 10:
                return ins
    except Exception:
        pass

    # 3. Fallback check for any rendered iframe or container
    for selector in ["iframe", "#banner", ".banner"]:
        try:
            elem = await page.query_selector(selector)
            if elem:
                box = await elem.bounding_box()
                if box and box["width"] > 10 and box["height"] > 10:
                    return elem
        except Exception:
            continue

    return None


async def _screenshot_banner(banner_elem, page: Page) -> tuple[Optional[Image.Image], Optional[bytes], bool]:
    """Captures banner_elem, falling back to page-level clip if element screenshot is blank/solid."""
    shot_bytes = await banner_elem.screenshot(type="png")
    img = Image.open(io.BytesIO(shot_bytes)).convert("RGB")
    if is_blank_or_solid_image(img):
        box = await banner_elem.bounding_box()
        if box:
            shot_bytes = await page.screenshot(type="png", clip=box)
            img = Image.open(io.BytesIO(shot_bytes)).convert("RGB")
            if not is_blank_or_solid_image(img):
                return img, shot_bytes, True
    return img, shot_bytes, False


async def capture_creative_frames(
    banner_elem,
    page: Page,
    max_timeout: float = ANIMATION_MAX_TIMEOUT,
    capture_info: Optional[dict] = None,
) -> tuple[Optional[Image.Image], Optional[bytes]]:
    """
    Captures the creative.
    - Takes Frame 1 (initial/static check at t=0).
    - Polls at ANIMATION_INTERVAL:
      - If no frame change is observed for STATIC_CHECK_FRAMES_REQUIRED consecutive
        intervals (Frames 1, 2, ..., STATIC_CHECK_FRAMES_REQUIRED + 1 match),
        the banner is classified as STATIC and returned immediately.
      - Once any frame changes by more than ANIMATION_STABLE_THRESHOLD, the banner
        is ANIMATING and polls until ANIMATION_STABLE_FRAMES_REQUIRED consecutive
        stable intervals (animation has stopped), or until max_timeout is reached.
    """
    start_time = time.time()
    clip_used = False

    # 1. Capture initial frame
    try:
        img, shot_bytes, used_clip = await _screenshot_banner(banner_elem, page)
        clip_used = clip_used or used_clip
        if img is None or is_blank_or_solid_image(img):
            await asyncio.sleep(0.5)
            img, shot_bytes, used_clip = await _screenshot_banner(banner_elem, page)
            clip_used = clip_used or used_clip
            if img is None or is_blank_or_solid_image(img):
                if capture_info is not None:
                    capture_info["clip_fallback_used"] = clip_used
                return None, None
    except Exception:
        return None, None

    h0 = imagehash.phash(img)
    last_img = img
    last_bytes = shot_bytes
    last_hash = h0

    # 2. Poll at ANIMATION_INTERVAL until static early-return, animation settles, or max_timeout
    stable_count = 0
    saw_change = False
    while (time.time() - start_time) < max_timeout:
        await asyncio.sleep(ANIMATION_INTERVAL)
        try:
            img, shot_bytes, used_clip = await _screenshot_banner(banner_elem, page)
            clip_used = clip_used or used_clip
            if img is None or is_blank_or_solid_image(img):
                continue
            curr_hash = imagehash.phash(img)
            if abs(curr_hash - last_hash) <= ANIMATION_STABLE_THRESHOLD:
                stable_count += 1
                if not saw_change and stable_count >= STATIC_CHECK_FRAMES_REQUIRED:
                    if capture_info is not None:
                        capture_info["clip_fallback_used"] = clip_used
                        capture_info["is_static"] = True
                        capture_info["animation_timed_out"] = False
                        capture_info["stabilisation_duration"] = round(time.time() - start_time, 2)
                    return img, shot_bytes
                if saw_change and stable_count >= ANIMATION_STABLE_FRAMES_REQUIRED:
                    if capture_info is not None:
                        capture_info["clip_fallback_used"] = clip_used
                        capture_info["is_static"] = False
                        capture_info["animation_timed_out"] = False
                        capture_info["stabilisation_duration"] = round(time.time() - start_time, 2)
                    return img, shot_bytes
            else:
                saw_change = True
                stable_count = 0
            last_img = img
            last_bytes = shot_bytes
            last_hash = curr_hash
        except Exception:
            break

    if capture_info is not None:
        capture_info["clip_fallback_used"] = clip_used
        capture_info["is_static"] = False
        capture_info["animation_timed_out"] = True
        capture_info["stabilisation_duration"] = round(time.time() - start_time, 2)
    return last_img, last_bytes


def _decode_landing_url(url: str) -> tuple[str, bool]:
    """Decodes DoubleClick adclick wrapper URLs to extract the final adurl parameter."""
    try:
        parsed = urlparse(url)
        if "adclick.g.doubleclick.net" in parsed.netloc:
            qs = parse_qs(parsed.query)
            if "adurl" in qs and qs["adurl"]:
                return qs["adurl"][0], True
    except Exception:
        pass
    return url, False


def _pick_best_link(links: list[str]) -> Optional[str]:
    """Selects and decodes the best landing page URL from a list of anchor hrefs."""
    if not links:
        return None
    for l in links:
        decoded, was_wrapped = _decode_landing_url(l)
        if was_wrapped or "ford.com.vn" in decoded:
            return decoded
    decoded, _ = _decode_landing_url(links[0])
    return decoded


async def inspect_element_links(banner_elem) -> Optional[str]:
    """Fast Tier 1 DOM inspection of links inside banner_elem (<5ms)."""
    if not banner_elem:
        return None
    try:
        elem_links = await banner_elem.evaluate("""el => {
            const anchors = Array.from(el.querySelectorAll('a[href]'));
            return anchors.map(a => a.href).filter(h => h && !h.startsWith('javascript:'));
        }""")
        return _pick_best_link(elem_links or [])
    except Exception:
        pass
    return None


async def resolve_click_target(page: Page, banner_elem, frame=None) -> Optional[str]:
    """
    Tier 2 landing page URL resolution: inspects frame links or simulates click.
    """
    target_frame = frame if frame else page
    try:
        links = await target_frame.evaluate("""() => {
            const anchors = Array.from(document.querySelectorAll('a[href]'));
            return anchors.map(a => a.href).filter(h => h && !h.startsWith('javascript:'));
        }""")
        best = _pick_best_link(links or [])
        if best:
            return best
    except Exception:
        pass

    # Try click simulation
    try:
        async with page.expect_popup(timeout=2500) as popup_info:
            await banner_elem.click(timeout=1500)
        popup = await popup_info.value
        await popup.wait_for_load_state("domcontentloaded", timeout=3000)
        final_url, _ = _decode_landing_url(popup.url)
        await popup.close()
        return final_url
    except Exception:
        pass

    return None


async def _extract_ocr_and_cta(
    image_bytes: Optional[bytes],
) -> tuple[list[str], str, Optional[str], Optional[str], Optional[str], Optional[str]]:
    """Run OCR on creative bytes and extract CTA text/intent."""
    ocr_result = await run_ocr_async(image_bytes) if image_bytes else None
    if ocr_result is None:
        return [], "no_text", None, None, None, None
    if not ocr_result.success:
        return [], "failed", ocr_result.error, getattr(ocr_result, "error_code", None), None, None

    extracted_texts = ocr_result.texts or []
    ocr_status = "success" if extracted_texts else "no_text"
    cta_text = None
    cta_intent = None
    for txt in extracted_texts:
        intent = classify_cta_intent(txt)
        if intent:
            cta_text = txt
            cta_intent = intent
            break
    return extracted_texts, ocr_status, None, None, cta_text, cta_intent


async def audit_single_placement(
    placement_id: int,
    placement_name: str,
    declared_dimension: str,
    tag_html: str,
    placement_dir: Path,
    target_model: str,
    campaign_type: str,
    on_progress: Optional[Callable[[dict], None]] = None,
    metrics_out: Optional[dict[str, Any]] = None,
) -> tuple[list[Creative], Optional[str]]:
    """
    Executes the ad tag through Playwright for a fixed number of impressions.
    Uses 1 persistent BrowserContext & Page per placement, reloading the tab
    like a real user to benefit from warm HTTP connections and browser caching.
    Returns (discovered_creatives, error_message).
    """
    placement_dir.mkdir(parents=True, exist_ok=True)
    tag_file = placement_dir / "tag.html"
    full_html = create_html_wrapper(tag_html)
    tag_file.write_text(full_html, encoding="utf-8")

    browser = await BrowserManager.get_browser()

    discovered: list[dict] = []
    total_impressions = 0
    placement_start = time.time()
    last_discovery_time = placement_start
    last_discovery_imp = 0

    metrics: dict[str, Any] = {
        "total_impressions": 0,
        "navigation_failures": 0,
        "dcm_script_requested": False,
        "ad_requests_sent": 0,
        "ad_requests_failed": 0,
        "adsafe_requests": 0,
        "render_failures": 0,
        "iframe_count": 0,
        "time_to_first_creative": None,
        "time_between_discoveries": [],
        "discovered_creatives": 0,
        "capture_failures": 0,
        "clip_fallback_used": 0,
        "animation_timeouts": 0,
        "static_creatives": 0,
        "stabilisation_durations": [],
        "duplicate_creatives": 0,
        "termination_reason": "completed",
        "outcome": "NO_CREATIVE_DISCOVERED",
    }

    # Dedicated context & page for this placement (Session Isolation)
    context: BrowserContext = await browser.new_context(
        viewport={"width": 1280, "height": 900},
        ignore_https_errors=True,
    )
    page: Page = await context.new_page()

    adsafe_fired_this_impression = False
    _ad_domains = ("googletagservices.com", "doubleclick.net", "googlesyndication.com")

    def on_request(request):
        nonlocal adsafe_fired_this_impression
        url = request.url
        if "fw.adsafe" in url or "adsafe" in url:
            adsafe_fired_this_impression = True
            metrics["adsafe_requests"] += 1
        if "dcmads.js" in url:
            metrics["dcm_script_requested"] = True
        if any(d in url for d in _ad_domains):
            metrics["ad_requests_sent"] += 1

    def on_response(response):
        if response.status >= 400 and any(d in response.url for d in _ad_domains):
            metrics["ad_requests_failed"] += 1

    def on_request_failed(request):
        if any(d in request.url for d in _ad_domains):
            metrics["ad_requests_failed"] += 1

    page.on("request", on_request)
    page.on("response", on_response)
    page.on("requestfailed", on_request_failed)

    try:
        for impression_num in range(1, IMPRESSIONS_PER_PLACEMENT + 1):
            if len(discovered) > 0 and (time.time() - placement_start) >= SOFT_PLACEMENT_BUDGET:
                logger.info(
                    "Placement %s reached soft time budget (%.1fs); returning %d discovered creatives",
                    placement_id,
                    time.time() - placement_start,
                    len(discovered),
                )
                metrics["termination_reason"] = "soft_budget_reached"
                break
            total_impressions += 1
            metrics["total_impressions"] = total_impressions
            adsafe_fired_this_impression = False
            new_creatives_this_impression = 0

            # Stage 1: Navigation / Reload
            try:
                if impression_num == 1:
                    await page.goto(tag_file.as_uri(), wait_until="domcontentloaded", timeout=6000)
                else:
                    await page.reload(wait_until="domcontentloaded", timeout=4000)
            except Exception:
                metrics["navigation_failures"] += 1

            # Stage 3: Detect rendered banner element
            banner_elem = await find_banner_element(page, timeout_ms=OPERATION_TIMEOUT_MS)
            if not banner_elem:
                if impression_num == 1:
                    await asyncio.sleep(1.0)
                    banner_elem = await find_banner_element(page, timeout_ms=OPERATION_TIMEOUT_MS)

                if not banner_elem:
                    metrics["render_failures"] += 1
                    if total_impressions == 1:
                        metrics["termination_reason"] = "first_impression_load_failed"
                        return [], "Check 1 (Load): The banner did not load (no active iframe or container found)."
                    logger.info(
                        "Placement %s | Impression %d/%d | RenderFail | Discovered: %d",
                        placement_id, total_impressions, IMPRESSIONS_PER_PLACEMENT, len(discovered),
                    )
                    continue

            metrics["iframe_count"] = max(metrics["iframe_count"], max(0, len(page.frames) - 1))

            # Rendered dimension from bounding box
            box = await banner_elem.bounding_box()
            rendered_dim = declared_dimension
            if box:
                w = round(box["width"])
                h = round(box["height"])
                if w > 0 and h > 0:
                    rendered_dim = f"{w}x{h}"

            # Stage 5 & 6: Capture creative & stabilise animation
            capture_info: dict[str, Any] = {}
            final_img, final_bytes = await capture_creative_frames(
                banner_elem, page, max_timeout=ANIMATION_MAX_TIMEOUT, capture_info=capture_info
            )
            if capture_info.get("clip_fallback_used"):
                metrics["clip_fallback_used"] += 1
            if capture_info.get("animation_timed_out"):
                metrics["animation_timeouts"] += 1
            if "stabilisation_duration" in capture_info:
                metrics["stabilisation_durations"].append(capture_info["stabilisation_duration"])

            if final_img is None or is_blank_or_solid_image(final_img):
                metrics["capture_failures"] += 1
                logger.info(
                    "Placement %s | Impression %d/%d | CaptureFail | Discovered: %d",
                    placement_id, total_impressions, IMPRESSIONS_PER_PLACEMENT, len(discovered),
                )
                continue

            final_hash = imagehash.phash(final_img)

            # Target frame if any
            target_frame = None
            for f in page.frames:
                if f != page.main_frame:
                    target_frame = f
                    break

            # Tier 1 Link Resolution (<5ms)
            landing_url = await inspect_element_links(banner_elem)

            # Stage 7: Match against previously discovered creatives
            matched_idx = -1
            if final_hash is not None:
                for idx, item in enumerate(discovered):
                    if item.get("landing_page_url") and landing_url:
                        item_b = re.search(r"bannerid=([0-9_]+)", item["landing_page_url"])
                        curr_b = re.search(r"bannerid=([0-9_]+)", landing_url)
                        if item_b and curr_b:
                            if item_b.group(1) == curr_b.group(1):
                                matched_idx = idx
                                break
                            continue

                    if item["hash"] is not None and abs(item["hash"] - final_hash) <= PHASH_THRESHOLD:
                        matched_idx = idx
                        break

            curr_stab = capture_info.get("stabilisation_duration", 0.0)
            curr_timed_out = bool(capture_info.get("animation_timed_out", False))
            curr_is_static = bool(capture_info.get("is_static", False))
            if curr_is_static:
                metrics["static_creatives"] += 1
            if matched_idx >= 0:
                # Existing creative
                metrics["duplicate_creatives"] += 1
                discovered[matched_idx]["impressions_count"] += 1
                prev_timed_out = bool(discovered[matched_idx].get("animation_timed_out", False))
                prev_stab = discovered[matched_idx].get("stabilisation_duration", 0.0)
                better_settled = (prev_timed_out and not curr_timed_out) or (
                    prev_timed_out == curr_timed_out and curr_stab > prev_stab
                )
                screenshot_updated = False
                if better_settled and final_bytes:
                    discovered[matched_idx]["screenshot_bytes"] = final_bytes
                    discovered[matched_idx]["hash"] = final_hash
                    discovered[matched_idx]["stabilisation_duration"] = curr_stab
                    discovered[matched_idx]["animation_timed_out"] = curr_timed_out
                    discovered[matched_idx]["is_static"] = curr_is_static
                    screenshot_updated = True
                if adsafe_fired_this_impression:
                    discovered[matched_idx]["adsafe_hits"] += 1
                if landing_url and not discovered[matched_idx]["landing_page_url"]:
                    discovered[matched_idx]["landing_page_url"] = landing_url
                    discovered[matched_idx]["landing_info"] = parse_landing_page(landing_url)
                if (screenshot_updated or discovered[matched_idx].get("ocr_status") == "failed") and final_bytes:
                    extracted_texts, ocr_status, ocr_error, ocr_error_code, cta_text, cta_intent = await _extract_ocr_and_cta(
                        discovered[matched_idx]["screenshot_bytes"]
                    )
                    if ocr_status != "failed" or discovered[matched_idx].get("ocr_status") == "failed":
                        discovered[matched_idx]["extracted_texts"] = extracted_texts
                        discovered[matched_idx]["ocr_status"] = ocr_status
                        discovered[matched_idx]["ocr_error"] = ocr_error
                        discovered[matched_idx]["ocr_error_code"] = ocr_error_code
                        discovered[matched_idx]["cta_text"] = cta_text
                        discovered[matched_idx]["cta_intent"] = cta_intent
            else:
                # New creative discovered!
                new_creatives_this_impression = 1
                now = time.time()
                if len(discovered) == 0:
                    metrics["time_to_first_creative"] = {
                        "impression": total_impressions,
                        "seconds": round(now - placement_start, 2),
                    }
                else:
                    metrics["time_between_discoveries"].append({
                        "impressions": total_impressions - last_discovery_imp,
                        "seconds": round(now - last_discovery_time, 2),
                    })
                last_discovery_time = now
                last_discovery_imp = total_impressions

                # Tier 2 Click Simulation only if Tier 1 found no link
                if not landing_url:
                    landing_url = await resolve_click_target(page, banner_elem, frame=target_frame)

                landing_info = parse_landing_page(landing_url)

                # Run OCR once per newly discovered creative (offloaded to worker thread)
                extracted_texts, ocr_status, ocr_error, ocr_error_code, cta_text, cta_intent = await _extract_ocr_and_cta(
                    final_bytes
                )
                if ocr_status == "failed":
                    logger.warning("Placement %s | Creative %d | OCR failed (%s): %s", placement_id, len(discovered) + 1, ocr_error_code or "unknown", ocr_error)

                new_id = len(discovered) + 1
                entry = {
                    "hash": final_hash,
                    "creative_id": new_id,
                    "impressions_count": 1,
                    "adsafe_hits": 1 if adsafe_fired_this_impression else 0,
                    "rendered_dimension": rendered_dim,
                    "landing_page_url": landing_url,
                    "landing_info": landing_info,
                    "cta_text": cta_text,
                    "cta_intent": cta_intent,
                    "extracted_texts": extracted_texts,
                    "ocr_status": ocr_status,
                    "ocr_error": ocr_error,
                    "ocr_error_code": ocr_error_code,
                    "screenshot_bytes": final_bytes,
                    "stabilisation_duration": curr_stab,
                    "animation_timed_out": curr_timed_out,
                    "is_static": curr_is_static,
                }
                discovered.append(entry)
                metrics["discovered_creatives"] = len(discovered)

            logger.info(
                "Placement %s | Impression %d/%d | Discovered: %d | New: %d | AdReqs: %d (fail=%d) | RenderFail: %d | CaptureFail: %d",
                placement_id,
                total_impressions,
                IMPRESSIONS_PER_PLACEMENT,
                len(discovered),
                new_creatives_this_impression,
                metrics["ad_requests_sent"],
                metrics["ad_requests_failed"],
                metrics["render_failures"],
                metrics["capture_failures"],
            )

            if on_progress:
                on_progress({
                    "placement_id": placement_id,
                    "impression": impression_num,
                    "total_impressions": IMPRESSIONS_PER_PLACEMENT,
                    "unique_creatives": len(discovered),
                })
    finally:
        if len(discovered) > 0:
            metrics["outcome"] = "SUCCESS"
        elif metrics["capture_failures"] > 0:
            metrics["outcome"] = "CAPTURE_FAILURE"
        else:
            metrics["outcome"] = "NO_CREATIVE_DISCOVERED"
        if metrics_out is not None:
            metrics_out.update(metrics)
        if context is not None:
            try:
                await asyncio.wait_for(asyncio.shield(context.close()), timeout=2.5)
            except Exception:
                pass

    # Construct final Creative dataclasses
    creatives: list[Creative] = []
    total_samples = sum(d["impressions_count"] for d in discovered) or 1

    for d in discovered:
        c_id = d["creative_id"]
        pct = round((d["impressions_count"] / total_samples) * 100, 1)

        # Adsafe observed: True iff 100% of impressions for this creative observed fw.adsafe
        adsafe_observed = (d["adsafe_hits"] == d["impressions_count"])

        # Save screenshot
        png_path = placement_dir / f"creative_{c_id:02d}.png"
        if d["screenshot_bytes"]:
            png_path.write_bytes(d["screenshot_bytes"])
            rel_png = str(png_path)
        else:
            rel_png = None

        lp = d["landing_info"]

        creative_obj = Creative(
            creative_id=c_id,
            rotation_percentage=pct,
            rotation_fraction=f"{d['impressions_count']}/{total_samples}",
            rendered_dimension=d["rendered_dimension"],
            adsafe_observed=adsafe_observed,
            landing_page_url=d["landing_page_url"],
            landing_page_model=lp.get("model") if lp else None,
            landing_page_series=lp.get("series") if lp else None,
            landing_page_type=lp.get("page_type") if lp else None,
            cta_text=d["cta_text"],
            cta_intent=d["cta_intent"],
            screenshot_path=rel_png,
            extracted_texts=d["extracted_texts"],
            ocr_status=d.get("ocr_status", "not_run"),
            ocr_error=d.get("ocr_error"),
            ocr_error_code=d.get("ocr_error_code"),
            is_static=d.get("is_static"),
        )
        creatives.append(creative_obj)

    return creatives, None
