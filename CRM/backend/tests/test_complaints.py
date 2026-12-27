from sqlalchemy import select

from app.core.security import create_access_token
from app.models.status_history import ComplaintStatusHistory
from app.models.user import User


def _admin_headers(db_session) -> dict[str, str]:
    user = User(full_name="Lifecycle Admin", email="lifecycle_admin@example.com", role="admin", is_active=True)
    db_session.add(user)
    db_session.commit()
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.department_id)}"}


def test_create_complaint_validation(client):
    """Verify that too-short descriptions are rejected."""
    response = client.post(
        "/api/v1/complaints",
        json={"description": "short"},
    )
    assert response.status_code == 422


def test_coordinates_must_come_together(client):
    """Latitude without longitude should fail validation."""
    response = client.post(
        "/api/v1/complaints",
        json={
            "description": "A valid long description for testing purposes.",
            "latitude": 17.385,
        },
    )
    assert response.status_code == 422


def test_out_of_range_coordinates_rejected(client):
    response = client.post(
        "/api/v1/complaints",
        json={
            "description": "A valid long description for testing purposes.",
            "latitude": 95.0,
            "longitude": 78.4867,
        },
    )
    assert response.status_code == 422


def test_full_complaint_lifecycle_and_status_history(client, db_session):
    payload = {
        "description": "There is a large pothole on the road near the bus stop.",
        "address_text": "Example Road, Hyderabad",
        "latitude": 17.3850,
        "longitude": 78.4867,
    }
    create_res = client.post("/api/v1/complaints", json=payload)
    assert create_res.status_code == 201
    created = create_res.json()
    public_id = created["public_id"]
    assert public_id.startswith("JAN-")
    assert created["status"] == "submitted"
    assert created["latitude"] == 17.3850
    assert created["longitude"] == 78.4867

    # Read back
    get_res = client.get(f"/api/v1/complaints/{public_id}")
    assert get_res.status_code == 200
    assert get_res.json()["public_id"] == public_id

    # List & filter
    list_all = client.get("/api/v1/complaints")
    assert list_all.status_code == 200
    assert len(list_all.json()) == 1

    list_submitted = client.get("/api/v1/complaints?status=submitted&limit=10&offset=0")
    assert list_submitted.status_code == 200
    assert len(list_submitted.json()) == 1

    list_resolved = client.get("/api/v1/complaints?status=resolved")
    assert list_resolved.status_code == 200
    assert list_resolved.json() == []

    # Invalid status filter
    assert client.get("/api/v1/complaints?status=bogus").status_code == 400

    headers = _admin_headers(db_session)
    # Partial update (address only, description preserved)
    patch_res = client.patch(
        f"/api/v1/complaints/{public_id}",
        headers=headers,
        json={"address_text": "Near Metro Station, Hyderabad"},
    )
    assert patch_res.status_code == 200
    patched = patch_res.json()
    assert patched["address_text"] == "Near Metro Station, Hyderabad"
    assert patched["description"] == payload["description"]

    # Status transitions record history rows
    r1 = client.patch(
        f"/api/v1/complaints/{public_id}/status",
        headers=headers,
        json={"status": "under_review", "note": "Picked up for inspection"},
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "under_review"

    r2 = client.patch(
        f"/api/v1/complaints/{public_id}/status",
        headers=headers,
        json={"status": "in_progress", "note": "Crew dispatched"},
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == "in_progress"

    history_rows = list(
        db_session.scalars(
            select(ComplaintStatusHistory)
            .where(ComplaintStatusHistory.complaint_id == created["id"])
            .order_by(ComplaintStatusHistory.id)
        ).all()
    )
    assert len(history_rows) == 3
    assert (history_rows[0].old_status, history_rows[0].new_status) == (
        None,
        "submitted",
    )
    assert (history_rows[1].old_status, history_rows[1].new_status) == (
        "submitted",
        "under_review",
    )
    assert (history_rows[2].old_status, history_rows[2].new_status) == (
        "under_review",
        "in_progress",
    )

    # Invalid status update rejected
    bad_status = client.patch(
        f"/api/v1/complaints/{public_id}/status",
        headers=headers,
        json={"status": "magic_done"},
    )
    assert bad_status.status_code == 422


def test_missing_complaint_returns_404(client, db_session):
    headers = _admin_headers(db_session)
    assert client.get("/api/v1/complaints/JAN-DOESNOTEXIST").status_code == 404
    assert (
        client.patch(
            "/api/v1/complaints/JAN-DOESNOTEXIST",
            headers=headers,
            json={"address_text": "Nowhere"},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            "/api/v1/complaints/JAN-DOESNOTEXIST/status",
            headers=headers,
            json={"status": "resolved"},
        ).status_code
        == 404
    )
