"""
tests/test_server.py
────────────────────
FastAPI integration tests for QC Engine server.
"""

from fastapi.testclient import TestClient
import pytest
from server import app

client = TestClient(app)


def test_index_route():
    response = client.get("/")
    assert response.status_code == 200
    assert "LAVA DIGITAL GROUP — BANNER QC ENGINE" in response.text


def test_campaigns_list_route():
    response = client.get("/api/campaigns")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_single_tag_precheck_failure():
    # Tag missing DCM required attributes
    bad_tag = "<div>not a tag</div>"
    response = client.post(
        "/api/test-tag",
        json={
            "tag_html": bad_tag,
            "declared_dimension": "300x250",
            "target_model": "Ranger",
            "campaign_type": "RAQ",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["verdict"] == "FAIL"
    assert data["pre_check_passed"] is False
    assert any("Pre-Check Error" in f for f in data["failures"])


def test_single_tag_dimension_mismatch():
    tag_with_diff_dim = (
        "<ins class='dcmads' style='display:inline-block;width:970px;height:250px' "
        "data-dcm-placement='N1234/B5678' data-dcm-rendering-mode='script' data-dcm-https-only>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>"
    )
    response = client.post(
        "/api/test-tag",
        json={
            "tag_html": tag_with_diff_dim,
            "declared_dimension": "300x250",  # Declared 300x250, tag style is 970x250
            "target_model": "Ranger",
            "campaign_type": "RAQ",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["verdict"] == "FAIL"
    assert data["pre_check_passed"] is False
    assert data["pre_check_excel_dimension"] == "300x250"
    assert data["pre_check_tag_dimension"] == "970x250"


def test_chat_without_api_key():
    response = client.post(
        "/api/chat",
        json={
            "message": "Which Everest placements had size discrepancies?",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert "Gemini API key is not configured" in data["reply"]
