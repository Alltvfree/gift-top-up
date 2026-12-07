import json

import httpx
import pytest

from kbt_market.accounts import AccountStore, BinanceTestnet, poll_binance, sign


def test_signature_matches_binance_documentation_vector():
    secret = "NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j"
    q = "symbol=LTCBTC&side=BUY&type=LIMIT&timeInForce=GTC&quantity=1&price=0.1&recvWindow=5000&timestamp=1499827319559"
    assert sign(q, secret) == "c8db56825ae71d6d79447849e617115f4a920fa2acdcab2b053c4b2838bd6b71"


@pytest.mark.parametrize("url", ["https://api.binance.com", "https://api1.binance.com", "https://fapi.binance.com",
                                 "https://testnet.binance.vision.evil.example", "http://testnet.binance.vision/x"])
def test_only_the_spot_testnet_is_allowed(url):
    with pytest.raises(ValueError):
        BinanceTestnet("k", "s", base_url=url)


def test_keys_are_required():
    with pytest.raises(ValueError):
        BinanceTestnet("", "s")


def make(handler):
    seen = []

    def wrapped(req: httpx.Request):
        seen.append(req)
        return handler(req)
    return BinanceTestnet("KEY123", "secret456", transport=httpx.MockTransport(wrapped), clock=lambda: 1700000000.0), seen


async def test_account_is_read_with_a_signed_get_and_only_that():
    body = {"canTrade": True, "accountType": "SPOT", "balances": [
        {"asset": "BTC", "free": "1.00000000", "locked": "0.00000000"},
        {"asset": "USDT", "free": "10000.50000000", "locked": "5.00000000"},
        {"asset": "ETH", "free": "0.00000000", "locked": "0.00000000"}]}
    c, seen = make(lambda r: httpx.Response(200, json=body))
    a = await c.account()
    assert a["can_trade"] and a["environment"] == "demo"
    assert a["balances"] == [{"asset": "BTC", "free": "1", "locked": "0"}, {"asset": "USDT", "free": "10000.5", "locked": "5"}]
    assert len(seen) == 1
    r = seen[0]
    assert r.method == "GET" and r.url.host == "testnet.binance.vision" and r.url.path == "/api/v3/account"
    assert r.headers["X-MBX-APIKEY"] == "KEY123"
    q = str(r.url.query, "ascii") if isinstance(r.url.query, bytes) else r.url.query
    unsigned, _, sig = q.rpartition("&signature=")
    assert sign(unsigned, "secret456") == sig and "secret456" not in str(r.url) and "timestamp=1700000000000" in q
    await c.close()


async def test_disallowed_paths_cannot_be_requested():
    c, seen = make(lambda r: httpx.Response(200, json={}))
    for path in ("/api/v3/order", "/api/v3/order/test", "/sapi/v1/capital/withdraw/apply"):
        with pytest.raises(PermissionError):
            await c._get(path, {})
    assert seen == []
    await c.close()


async def test_http_errors_never_leak_the_secret():
    c, _ = make(lambda r: httpx.Response(401, json={"code": -2015, "msg": "Invalid API-key, IP, or permissions."}))
    with pytest.raises(RuntimeError) as e:
        await c.account()
    assert "401" in str(e.value) and "secret456" not in str(e.value) and "KEY123" not in str(e.value)
    await c.close()


async def test_poller_reports_connected_then_error_without_crashing():
    import asyncio
    calls = {"n": 0}

    def handler(r):
        calls["n"] += 1
        return httpx.Response(200, json={"canTrade": True, "balances": []}) if calls["n"] == 1 else httpx.Response(500)

    c, _ = make(handler)
    store = AccountStore()
    t = asyncio.create_task(poll_binance(c, store, every_s=0.05))
    await asyncio.sleep(0.02)
    assert store.binance["connected"] is True
    await asyncio.sleep(0.2)
    assert store.binance["connected"] is False and "500" in store.binance["error"]
    t.cancel()
    await c.close()
