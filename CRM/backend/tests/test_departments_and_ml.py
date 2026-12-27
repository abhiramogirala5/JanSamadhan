import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.analysis import ComplaintAnalysis
from app.models.department import Department
from app.models.user import User


def _admin_headers(db_session) -> dict[str, str]:
    user = User(full_name="ML Admin", email="ml_admin@example.com", role="admin", is_active=True)
    db_session.add(user)
    db_session.commit()
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.department_id)}"}


def test_list_departments_active_and_sorted(client, db_session):
    db_session.add_all(
        [
            Department(name="Water Supply", is_active=True),
            Department(name="Drainage", is_active=True),
            Department(name="Archived Dept", is_active=False),
        ]
    )
    db_session.commit()

    res = client.get("/api/v1/departments")
    assert res.status_code == 200
    names = [d["name"] for d in res.json()]
    assert names == ["Drainage", "Water Supply"]


@pytest.mark.parametrize(
    "analysis_payload",
    [
        {
            "model_name": "rule-router",
            "model_version": "0.1",
            "language": "te",
            "result_json": {
                "cleaned_text": "road damaged near bus stop",
                "entities": [],
                "department_suggestion": "Roads and Infrastructure",
                "cluster_id": 12,
            },
        },
        {
            "model_name": "indicbert-xgboost",
            "model_version": "0.1",
            "category": "roads",
            "priority": "high",
            "confidence": 0.91,
            "result_json": {
                "embedding_reference": "text-embedding-store-key",
                "top_predictions": [
                    {"label": "roads", "score": 0.91},
                    {"label": "drainage", "score": 0.06},
                ],
            },
        },
        {
            "model_name": "clip-image-matcher",
            "model_version": "0.1",
            "result_json": {
                "image_embedding_reference": "image-embedding-store-key",
                "similar_image_ids": [18, 24],
                "image_similarity": 0.88,
                "duplicate_score": 0.84,
            },
        },
    ],
)
def test_save_ml_analysis_contracts(client, db_session, analysis_payload):
    created = client.post(
        "/api/v1/complaints",
        json={"description": "Large pothole near the main signal causing jams."},
    ).json()
    public_id = created["public_id"]

    headers = _admin_headers(db_session)
    res = client.post(f"/api/v1/complaints/{public_id}/analysis", headers=headers, json=analysis_payload)
    assert res.status_code == 201
    body = res.json()
    assert body["saved"] is True
    assert body["complaint_id"] == public_id

    saved = db_session.scalar(
        select(ComplaintAnalysis).where(ComplaintAnalysis.id == body["analysis_id"])
    )
    assert saved is not None
    assert saved.model_name == analysis_payload["model_name"]
    assert saved.result_json == analysis_payload["result_json"]


def test_analysis_validation_and_404(client, db_session):
    headers = _admin_headers(db_session)
    created = client.post(
        "/api/v1/complaints",
        json={"description": "Garbage overflow near community park gate."},
    ).json()
    public_id = created["public_id"]

    # confidence > 1.0 rejected
    bad = client.post(
        f"/api/v1/complaints/{public_id}/analysis",
        headers=headers,
        json={"model_name": "indicbert", "confidence": 1.5},
    )
    assert bad.status_code == 422

    # unknown complaint returns 404
    missing = client.post(
        "/api/v1/complaints/JAN-NOPE/analysis",
        headers=headers,
        json={"model_name": "rule-router"},
    )
    assert missing.status_code == 404
