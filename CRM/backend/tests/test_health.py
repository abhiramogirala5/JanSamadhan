def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "Jansamadhan API"
    assert "timestamp" in body


def test_root(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Jansamadhan" in response.json()["message"]
