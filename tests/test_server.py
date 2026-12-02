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


def test_index_excludes_ai_chat():
    response = client.get("/")
    assert response.status_code == 200
    assert 'id="btn-toggle-chat"' not in response.text
    assert 'id="chat-drawer"' not in response.text
    assert "Ad Ops QC Assistant" not in response.text
    assert "Powered by Gemini" not in response.text
    assert 'id="gemini-prompt-modal"' not in response.text


def test_chat_endpoint_removed():
    response = client.post("/api/chat", json={"message": "hello"})
    assert response.status_code == 404


def test_set_gemini_key_endpoint(tmp_path, monkeypatch):
    import server
    monkeypatch.setattr(server, "BASE_DIR", tmp_path)
    (tmp_path / ".env").write_text('GEMINI_API_KEY=""\nGEMINI_MODEL="gemini-3.8-flash"\n', encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    bad_resp = client.post("/api/config/gemini-key", json={"api_key": "   "})
    assert bad_resp.status_code == 400

    resp = client.post("/api/config/gemini-key", json={"api_key": "test-key-123"})
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "configured": True}
    assert server.os.environ["GEMINI_API_KEY"] == "test-key-123"
    env_text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert 'GEMINI_API_KEY="test-key-123"' in env_text
    assert 'GEMINI_MODEL="gemini-3.8-flash"' in env_text


def test_index_contains_ocr_error_modal():
    response = client.get("/")
    assert response.status_code == 200
    assert 'id="ocr-error-modal"' in response.text
    assert 'id="btn-ignore-ocr-error"' in response.text
    assert 'id="ocr-gemini-key-input"' in response.text


def test_index_contains_gemini_api_key_button_and_modal():
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    btn_pos = html.find('id="btn-gemini-api-key"')
    ocr_pos = html.find('id="ocr-backend-select"')
    assert btn_pos != -1
    assert ocr_pos != -1
    assert btn_pos < ocr_pos
    assert 'id="gemini-api-key-modal"' in html
    assert 'id="current-gemini-key-display"' in html
    assert 'id="btn-delete-gemini-key"' in html
    assert 'id="new-gemini-key-input"' in html


def test_get_gemini_key_and_device_prompt_lifecycle(tmp_path, monkeypatch):
    import database
    import server

    test_db = tmp_path / "test_qc.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)
    monkeypatch.setattr(server, "BASE_DIR", tmp_path)
    (tmp_path / ".env").write_text('GEMINI_API_KEY="initial-key-9999"\n', encoding="utf-8")
    monkeypatch.setenv("GEMINI_API_KEY", "initial-key-9999")

    # First open on device-A: should report is_new_device=True and needs_prompt=True
    res1 = client.get("/api/config/gemini-key", params={"device_id": "device-A"})
    assert res1.status_code == 200
    d1 = res1.json()
    assert d1["configured"] is True
    assert d1["api_key"] == "initial-key-9999"
    assert d1["is_new_device"] is True
    assert d1["needs_prompt"] is True

    # Saving a new key from device-A persists it and registers device-A
    save_res = client.post(
        "/api/config/gemini-key",
        json={"api_key": "updated-key-5678", "device_id": "device-A"},
    )
    assert save_res.status_code == 200
    assert "updated-key-5678" in (tmp_path / ".env").read_text(encoding="utf-8")

    # Subsequent open on device-A: no longer prompts, returns updated key
    res2 = client.get("/api/config/gemini-key", params={"device_id": "device-A"})
    assert res2.status_code == 200
    d2 = res2.json()
    assert d2["api_key"] == "updated-key-5678"
    assert d2["is_new_device"] is False
    assert d2["needs_prompt"] is False

    # First open on a new device-B: reprompts even though key is already configured
    res3 = client.get("/api/config/gemini-key", params={"device_id": "device-B"})
    assert res3.status_code == 200
    d3 = res3.json()
    assert d3["configured"] is True
    assert d3["is_new_device"] is True
    assert d3["needs_prompt"] is True

    # Acknowledging device-B (e.g., clicking Keep Current / Close) stops future reprompts
    ack_res = client.post("/api/config/device-ack", json={"device_id": "device-B"})
    assert ack_res.status_code == 200

    res4 = client.get("/api/config/gemini-key", params={"device_id": "device-B"})
    assert res4.status_code == 200
    d4 = res4.json()
    assert d4["is_new_device"] is False
    assert d4["needs_prompt"] is False

    # Deleting the key removes it from environment and .env
    del_res = client.delete("/api/config/gemini-key")
    assert del_res.status_code == 200
    assert del_res.json() == {"status": "ok", "configured": False}
    assert "GEMINI_API_KEY" not in server.os.environ
    assert "GEMINI_API_KEY=" not in (tmp_path / ".env").read_text(encoding="utf-8")

    res5 = client.get("/api/config/gemini-key", params={"device_id": "device-B"})
    assert res5.status_code == 200
    d5 = res5.json()
    assert d5["configured"] is False
    assert d5["api_key"] == ""
    assert d5["needs_prompt"] is True
