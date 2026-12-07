import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch):
    import kbt_market.main as m

    class DeadSource:
        connected, reconnects, last_error = False, 0, None

        async def messages(self):
            if False:
                yield ""
            await __import__("asyncio").sleep(3600)

    class DeadBus:
        connected = False

        async def run_until_ready(self):
            await __import__("asyncio").sleep(3600)

        async def publish(self, *a):
            raise ConnectionError

        async def close(self):
            pass

    monkeypatch.setattr(m, "NatsBus", lambda url: DeadBus())
    monkeypatch.setattr(m, "BinanceWsSource", lambda url, syms: DeadSource())
    with TestClient(m.app) as c:
        yield c


def test_live_ok_ready_503_when_feed_and_bus_down(client):
    assert client.get("/health/live").status_code == 200
    r = client.get("/health/ready")
    assert r.status_code == 503
    for part in ("feed disconnected", "no fresh quote", "event bus disconnected"):
        assert part in r.json()["detail"]


def test_quotes_and_stats_shape(client):
    assert client.get("/quotes").json() == []
    s = client.get("/stats").json()
    assert s["feed"]["connected"] is False and s["bus_connected"] is False and s["accepted"] == 0
