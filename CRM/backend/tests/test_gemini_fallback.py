import httpx

from app.core.config import settings
from app.services import gemini_validator


class _FakeResp:
    def __init__(self, payload: dict, status_code: int = 200, text: str = ""):
        self._payload = payload
        self.status_code = status_code
        self.text = text

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class _FakeClient:
    def __init__(self, response=None, exc=None):
        self._response = response
        self._exc = exc

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, *args, **kwargs):
        if self._exc:
            raise self._exc
        return self._response


def test_gemini_disabled_by_default_zero_llm_mode(client, monkeypatch):
    monkeypatch.setattr(settings, "enable_gemini_fallback", False)
    monkeypatch.setattr(settings, "gemini_api_key", None)
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Must not call Gemini when disabled")),
    )

    res = client.post(
        "/api/nlp/preview",
        json={"text": "Large pothole on main road near bus stand", "use_ml_service": False},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["category"] == "roads"
    assert body["gemini_validation"] is None


def test_gemini_enabled_normalizes_category_and_protects_critical(client, monkeypatch):
    monkeypatch.setattr(settings, "enable_gemini_fallback", True)
    monkeypatch.setattr(settings, "gemini_api_key", "fake-test-key")

    fake_json = (
        '```json\n'
        '{"category": "roads and infrastructure", "priority": "low", '
        '"title": "Emergency road collapse", "confidence": 0.94}\n'
        '```'
    )
    resp = _FakeResp({"candidates": [{"content": {"parts": [{"text": fake_json}]}}]})
    monkeypatch.setattr(httpx, "Client", lambda *a, **kw: _FakeClient(response=resp))

    res = client.post(
        "/api/nlp/preview",
        json={"text": "Emergency bridge collapse and dangerous road", "use_ml_service": False},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["category"] == "roads"
    assert body["priority"] == "critical"  # never demoted by Gemini
    assert body["suggested_title"] == "Emergency road collapse"
    assert body["gemini_validation"]["available"] is True


def test_gemini_timeout_and_bad_json_fall_back_gracefully(client, monkeypatch):
    monkeypatch.setattr(settings, "enable_gemini_fallback", True)
    monkeypatch.setattr(settings, "gemini_api_key", "fake-test-key")

    # Malformed JSON
    bad_resp = _FakeResp({"candidates": [{"content": {"parts": [{"text": "not json at all"}]}}]})
    monkeypatch.setattr(httpx, "Client", lambda *a, **kw: _FakeClient(response=bad_resp))
    r1 = client.post(
        "/api/nlp/preview",
        json={"text": "Garbage dump overflowing near park", "use_ml_service": False},
    )
    assert r1.status_code == 200
    assert r1.json()["category"] == "waste_management"
    assert r1.json()["gemini_validation"]["error"] == "invalid_json"

    # Timeout
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda *a, **kw: _FakeClient(exc=httpx.ReadTimeout("timed out")),
    )
    r2 = client.post(
        "/api/nlp/preview",
        json={"text": "Garbage dump overflowing near park", "use_ml_service": False},
    )
    assert r2.status_code == 200
    assert r2.json()["category"] == "waste_management"
    assert r2.json()["gemini_validation"]["available"] is False


def test_image_analyze_with_gemini_enabled(client, monkeypatch):
    monkeypatch.setattr(settings, "enable_gemini_fallback", True)
    monkeypatch.setattr(settings, "gemini_api_key", "fake-test-key")
    monkeypatch.setattr(
        "app.api.routes.image.call_clip_relevance",
        lambda _d: {"model_name": "clip-vit-b32", "available": False, "latency_ms": 1, "data": None, "error": "offline"},
    )
    fake_json = '{"match": "mismatch", "confidence": 0.87, "detected_category": "garbage", "reason": "Shows trash"}'
    resp = _FakeResp({"candidates": [{"content": {"parts": [{"text": fake_json}]}}]})
    monkeypatch.setattr(httpx, "Client", lambda *a, **kw: _FakeClient(response=resp))

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    res = client.post(
        "/api/image/analyze",
        files={"image": ("test.png", png, "image/png")},
        data={"category": "roads"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["image_analysis"]["match"] == "mismatch"
    assert body["image_analysis"]["requires_review"] is True
    assert body["gemini_analysis"]["data"]["detected_category"] == "waste_management"
    assert body["status"] == "REVIEW_REQUIRED"


def test_normalize_category_helpers():
    assert gemini_validator.normalize_category("Roads and Infrastructure") == "roads"
    assert gemini_validator.normalize_category("garbage") == "waste_management"
    assert gemini_validator.normalize_category("water_supply") == "water_supply"
    assert gemini_validator.normalize_category("unknown_xyz") is None
