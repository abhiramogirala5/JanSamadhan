from app.services.fusion import fuse_classification, fuse_duplicate_score, location_similarity
from app.services.rules import classify_rules, compute_sla_deadline


def test_rules_classify_and_telangana_routing():
    water = classify_rules("No water supply and pipe leak in our street since yesterday")
    assert water["category"] == "water_supply"
    assert water["department_code"] == "HMWSSB"
    assert water["priority"] == "high"

    elec = classify_rules("Emergency live wire sparking near school gate")
    assert elec["category"] == "electricity"
    assert elec["department_code"] == "TSSPDCL"
    assert elec["priority"] == "critical"

    hours, _ = compute_sla_deadline("electricity", "critical")
    assert hours == 4  # min floor of 4h (12 * 0.25 = 3 -> 4)


def test_hybrid_fusion_never_demotes_critical_hazard():
    rule = classify_rules("Emergency bridge collapse and dangerous road")
    assert rule["priority"] == "critical"

    weak_p3 = {
        "available": True,
        "data": {
            "category": "roads",
            "category_confidence": 0.90,
            "priority": "low",
            "priority_confidence": 0.95,
        },
    }
    fused = fuse_classification(rule, p3_result=weak_p3)
    assert fused["priority"] == "critical"


def test_hybrid_fusion_flags_clip_mismatch():
    rule = classify_rules("Huge pothole on main road")
    clip_mismatch = {
        "available": True,
        "data": {
            "top_label": "waste_management",
            "top_score": 0.82,
            "scores": {"roads": 0.15, "waste_management": 0.82},
        },
    }
    fused = fuse_classification(rule, clip_result=clip_mismatch)
    assert fused["requires_manual_review"] is True


def test_duplicate_fusion_with_and_without_image():
    with_img = fuse_duplicate_score(text_similarity=0.80, loc_similarity=0.90, image_similarity=0.85)
    assert with_img["is_duplicate"] is True
    assert with_img["tier"] == "HIGH"
    assert with_img["weights_used"] == {"text": 0.35, "image": 0.40, "location": 0.25}

    no_img = fuse_duplicate_score(text_similarity=0.70, loc_similarity=0.50, image_similarity=None)
    assert no_img["tier"] == "PROBABLE"
    assert no_img["weights_used"] == {"text": 0.60, "image": 0.00, "location": 0.40}

    assert location_similarity(17.385, 78.4867, 17.385, 78.4867) == 1.0
    assert location_similarity(17.385, 78.4867, 17.450, 78.4867) == 0.0


def test_frontend_api_prefix_put_status_and_error_shape(client, db_session):
    from app.core.security import create_access_token
    from app.models.user import User

    admin = User(full_name="Contract Admin", email="contract_admin@example.com", role="admin", is_active=True)
    db_session.add(admin)
    db_session.commit()
    headers = {"Authorization": f"Bearer {create_access_token(admin.id, admin.role, admin.department_id)}"}

    # /api prefix + PUT status parity (valid transition: submitted -> under_review -> in_progress)
    created = client.post(
        "/api/complaints",
        json={"description": "Large pothole on Jubilee Hills road near signal."},
    )
    assert created.status_code == 201
    public_id = created.json()["public_id"]

    assert (
        client.put(
            f"/api/complaints/{public_id}/status",
            headers=headers,
            json={"status": "under_review", "note": "Verified"},
        ).status_code
        == 200
    )
    updated = client.put(
        f"/api/complaints/{public_id}/status",
        headers=headers,
        json={"status": "in_progress", "note": "Team on site"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "in_progress"

    # Global error contract returns "error" field
    missing = client.get("/api/complaints/JAN-NOPE")
    assert missing.status_code == 404
    assert "error" in missing.json()

    bad = client.post("/api/complaints", json={"description": "tiny"})
    assert bad.status_code == 422
    assert bad.json()["error"] == "Validation failed"

    # Delete reasons
    reasons = client.get("/api/complaints/delete-reasons")
    assert reasons.status_code == 200
    assert len(reasons.json()["reasons"]) >= 5


def test_nlp_preview_and_generate_title(client):
    res = client.post(
        "/api/nlp/preview",
        json={
            "text": "Overflowing garbage dump near bus stand causing bad smell",
            "use_ml_service": False,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["category"] == "waste_management"
    assert body["department_code"] == "GHMC"
    assert "suggested_title" in body

    title_res = client.post(
        "/api/nlp/generate-title",
        json={"text": "Overflowing garbage dump near bus stand", "category": "waste_management", "priority": "high"},
    )
    assert title_res.status_code == 200
    assert "[HIGH]" in title_res.json()["title"]
