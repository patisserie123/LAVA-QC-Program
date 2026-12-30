"""
tests/test_runner.py
────────────────────
Unit tests for fixed 20-impression placement sampling in runner.py.
"""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

import runner


@pytest.mark.asyncio
async def test_audit_single_placement_runs_20_impressions(tmp_path: Path):
    assert runner.IMPRESSIONS_PER_PLACEMENT == 20

    mock_page = MagicMock()
    mock_page.goto = AsyncMock()
    mock_page.reload = AsyncMock()
    mock_page.frames = [MagicMock()]
    mock_page.on = MagicMock()

    mock_context = MagicMock()
    mock_context.new_page = AsyncMock(return_value=mock_page)
    mock_context.close = AsyncMock()

    mock_browser = MagicMock()
    mock_browser.new_context = AsyncMock(return_value=mock_context)

    mock_elem = MagicMock()
    mock_elem.bounding_box = AsyncMock(return_value={"width": 300, "height": 250})

    sample_img = Image.new("RGB", (300, 250), color=(20, 120, 220))
    ocr_mock = MagicMock(success=True, texts=["Buy Now"], error=None)
    progress_events = []
    metrics = {}

    with (
        patch.object(runner.BrowserManager, "get_browser", AsyncMock(return_value=mock_browser)),
        patch.object(runner, "find_banner_element", AsyncMock(return_value=mock_elem)),
        patch.object(runner, "capture_creative_frames", AsyncMock(return_value=(sample_img, b"pngbytes"))),
        patch.object(runner, "is_blank_or_solid_image", return_value=False),
        patch.object(runner, "inspect_element_links", AsyncMock(return_value="https://www.ford.co.th/test")),
        patch.object(runner, "run_ocr_async", AsyncMock(return_value=ocr_mock)),
    ):
        creatives, err = await runner.audit_single_placement(
            placement_id=12345,
            placement_name="Test Placement",
            declared_dimension="300x250",
            tag_html="<div>ad</div>",
            placement_dir=tmp_path / "12345",
            target_model="ranger",
            campaign_type="awareness",
            on_progress=progress_events.append,
            metrics_out=metrics,
        )

    assert err is None
    assert len(creatives) == 1
    assert creatives[0].rotation_fraction == "20/20"
    assert metrics["total_impressions"] == 20
    assert metrics["termination_reason"] == "completed"
    assert len(progress_events) == 20
    assert progress_events[-1]["impression"] == 20
    assert progress_events[-1]["total_impressions"] == 20


@pytest.mark.asyncio
async def test_better_settled_duplicate_updates_ocr_and_cta(tmp_path: Path):
    import audit_service

    assert runner.SOFT_PLACEMENT_BUDGET == 250.0
    assert audit_service.PLACEMENT_TIMEOUT == 300.0
    assert runner.ANIMATION_STABLE_THRESHOLD < runner.PHASH_THRESHOLD

    mock_page = MagicMock()
    mock_page.goto = AsyncMock()
    mock_page.reload = AsyncMock()
    mock_page.frames = [MagicMock()]
    mock_page.on = MagicMock()

    mock_context = MagicMock()
    mock_context.new_page = AsyncMock(return_value=mock_page)
    mock_context.close = AsyncMock()

    mock_browser = MagicMock()
    mock_browser.new_context = AsyncMock(return_value=mock_context)

    mock_elem = MagicMock()
    mock_elem.bounding_box = AsyncMock(return_value={"width": 300, "height": 250})

    sample_img = Image.new("RGB", (300, 250), color=(20, 120, 220))

    call_idx = 0

    async def fake_capture(banner_elem, page, max_timeout=20.0, capture_info=None):
        nonlocal call_idx
        call_idx += 1
        if capture_info is not None:
            if call_idx == 1:
                capture_info["animation_timed_out"] = True
                capture_info["stabilisation_duration"] = 20.0
                return sample_img, b"early_frame"
            capture_info["animation_timed_out"] = False
            capture_info["stabilisation_duration"] = 14.0
        return sample_img, b"final_frame"

    async def fake_ocr(image_bytes, backend="auto"):
        if image_bytes == b"early_frame":
            return MagicMock(success=True, texts=["RANGER XLS"], error=None)
        return MagicMock(success=True, texts=["RANGER XLS", "Nhận Báo Giá"], error=None)

    with (
        patch.object(runner.BrowserManager, "get_browser", AsyncMock(return_value=mock_browser)),
        patch.object(runner, "find_banner_element", AsyncMock(return_value=mock_elem)),
        patch.object(runner, "capture_creative_frames", side_effect=fake_capture),
        patch.object(runner, "is_blank_or_solid_image", return_value=False),
        patch.object(runner, "inspect_element_links", AsyncMock(return_value="https://www.ford.com.vn/request-a-quote/")),
        patch.object(runner, "run_ocr_async", side_effect=fake_ocr),
    ):
        creatives, err = await runner.audit_single_placement(
            placement_id=457100074,
            placement_name="Test Animation",
            declared_dimension="300x250",
            tag_html="<div>ad</div>",
            placement_dir=tmp_path / "457100074",
            target_model="ranger",
            campaign_type="RAQ",
        )

    assert err is None
    assert len(creatives) == 1
    assert creatives[0].cta_text == "Nhận Báo Giá"
    assert creatives[0].cta_intent == "RAQ"
    assert Path(creatives[0].screenshot_path).read_bytes() == b"final_frame"


def test_decode_landing_url_preserves_dclid_macro():
    from catalog import decode_landing_url, parse_landing_page

    wrapped_url = (
        "https://adclick.g.doubleclick.net/pcs/click?xai=abc&urlfix=1&adurl="
        "https://www.ford.com.vn/request-a-quote/%3Fmodel%3DTransit%26fcid%3D701Ph00001OhjTNIAZ"
        "%26bannerid%3D8803572_36968867_5021622_458053423_270755005_652523546"
        "%26dclid%3D%25edclid!%26gad_source%3D7%26gad_campaignid%3D24305707337"
    )
    expected_url = (
        "https://www.ford.com.vn/request-a-quote/?model=Transit&fcid=701Ph00001OhjTNIAZ"
        "&bannerid=8803572_36968867_5021622_458053423_270755005_652523546"
        "&dclid=%edclid!&gad_source=7&gad_campaignid=24305707337"
    )

    decoded_runner, was_wrapped_runner = runner._decode_landing_url(wrapped_url)
    assert was_wrapped_runner is True
    assert decoded_runner == expected_url
    assert "\ufffd" not in decoded_runner

    decoded_catalog, was_wrapped_catalog = decode_landing_url(wrapped_url)
    assert was_wrapped_catalog is True
    assert decoded_catalog == expected_url

    parsed_info = parse_landing_page(wrapped_url)
    assert parsed_info["url"] == expected_url
    assert parsed_info["model"] == "Transit"
    assert parsed_info["page_type"] == "RAQ"


@pytest.mark.asyncio
async def test_audit_single_placement_closes_context_on_cancellation(tmp_path: Path):
    import asyncio
    import time

    mock_page = MagicMock()
    mock_page.on = MagicMock()

    async def slow_goto(*args, **kwargs):
        await asyncio.sleep(10.0)

    mock_page.goto = slow_goto

    mock_context = MagicMock()
    mock_context.new_page = AsyncMock(return_value=mock_page)
    mock_context.close = AsyncMock()

    mock_browser = MagicMock()
    mock_browser.new_context = AsyncMock(return_value=mock_context)

    with patch.object(runner.BrowserManager, "get_browser", AsyncMock(return_value=mock_browser)):
        task = asyncio.create_task(
            runner.audit_single_placement(
                placement_id=999001,
                placement_name="Cancel Cleanup Test",
                declared_dimension="300x250",
                tag_html="<div>ad</div>",
                placement_dir=tmp_path / "999001",
                target_model="ranger",
                campaign_type="RAQ",
            )
        )
        await asyncio.sleep(0.05)
        start = time.time()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        elapsed = time.time() - start

    assert elapsed < 3.0
    mock_context.close.assert_awaited_once()


class _FakeHash:
    def __init__(self, value: int):
        self.value = value

    def __sub__(self, other: "_FakeHash") -> int:
        return abs(self.value - other.value)


@pytest.mark.asyncio
async def test_capture_creative_frames_static_returns_early():
    sample_img = Image.new("RGB", (300, 250), color=(20, 120, 220))
    screenshot_mock = AsyncMock(return_value=(sample_img, b"pngbytes", False))
    hashes = [_FakeHash(0), _FakeHash(0), _FakeHash(0), _FakeHash(0)]
    capture_info = {}

    with (
        patch.object(runner, "_screenshot_banner", screenshot_mock),
        patch.object(runner, "is_blank_or_solid_image", return_value=False),
        patch.object(runner.asyncio, "sleep", AsyncMock()),
        patch.object(runner.imagehash, "phash", side_effect=hashes),
    ):
        img, shot_bytes = await runner.capture_creative_frames(
            MagicMock(), MagicMock(), max_timeout=20.0, capture_info=capture_info
        )

    assert img is sample_img
    assert shot_bytes == b"pngbytes"
    assert screenshot_mock.await_count == runner.STATIC_CHECK_FRAMES_REQUIRED + 1
    assert capture_info["is_static"] is True
    assert capture_info["animation_timed_out"] is False


@pytest.mark.asyncio
async def test_capture_creative_frames_animated_waits_for_stability():
    sample_img = Image.new("RGB", (300, 250), color=(20, 120, 220))
    screenshot_mock = AsyncMock(return_value=(sample_img, b"pngbytes", False))
    hashes = [
        _FakeHash(0),   # Frame 1
        _FakeHash(10),  # Frame 2 (changed -> animated)
        _FakeHash(10),  # stable_count = 1
        _FakeHash(10),  # stable_count = 2
        _FakeHash(10),  # stable_count = 3
        _FakeHash(10),  # stable_count = 4 == ANIMATION_STABLE_FRAMES_REQUIRED
    ]
    capture_info = {}

    with (
        patch.object(runner, "_screenshot_banner", screenshot_mock),
        patch.object(runner, "is_blank_or_solid_image", return_value=False),
        patch.object(runner.asyncio, "sleep", AsyncMock()),
        patch.object(runner.imagehash, "phash", side_effect=hashes),
    ):
        img, shot_bytes = await runner.capture_creative_frames(
            MagicMock(), MagicMock(), max_timeout=20.0, capture_info=capture_info
        )

    assert img is sample_img
    assert shot_bytes == b"pngbytes"
    assert screenshot_mock.await_count == 2 + runner.ANIMATION_STABLE_FRAMES_REQUIRED
    assert capture_info["is_static"] is False
    assert capture_info["animation_timed_out"] is False


@pytest.mark.asyncio
async def test_capture_creative_frames_timeout_sets_flags():
    sample_img = Image.new("RGB", (300, 250), color=(20, 120, 220))
    screenshot_mock = AsyncMock(return_value=(sample_img, b"pngbytes", False))
    hash_val = 0

    def next_hash(_img):
        nonlocal hash_val
        hash_val += 10
        return _FakeHash(hash_val)

    times = [0.0, 0.5, 1.5, 2.5]
    capture_info = {}

    with (
        patch.object(runner, "_screenshot_banner", screenshot_mock),
        patch.object(runner, "is_blank_or_solid_image", return_value=False),
        patch.object(runner.asyncio, "sleep", AsyncMock()),
        patch.object(runner.imagehash, "phash", side_effect=next_hash),
        patch.object(runner.time, "time", side_effect=times),
    ):
        img, shot_bytes = await runner.capture_creative_frames(
            MagicMock(), MagicMock(), max_timeout=1.0, capture_info=capture_info
        )

    assert img is sample_img
    assert shot_bytes == b"pngbytes"
    assert capture_info["is_static"] is False
    assert capture_info["animation_timed_out"] is True


