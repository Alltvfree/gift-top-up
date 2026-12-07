def test_liveness(client):
    r = client.get("/health/live")
    assert r.status_code == 200 and r.json()["status"] == "alive"


def test_ready_reports_503_when_redis_down(client, monkeypatch):
    import app.main as m
    monkeypatch.setattr(m.settings, "redis_url", "redis://127.0.0.1:1/0")
    assert client.get("/health/ready").status_code == 503
