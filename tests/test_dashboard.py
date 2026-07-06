import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("CHARITY_NAME", "TestCharity")
os.environ.setdefault("CURRENCY_MODE", "TEST")

from dashboard import app as dash  # noqa: E402


class FakeWafClient:
    def __init__(self, settlements):
        self.settlements = settlements
        self.calls = 0

    def list_settlement_records(self, **kwargs):
        self.calls += 1
        if kwargs.get("NextMarker"):
            return {"Settlements": []}
        return {"Settlements": self.settlements, "NextMarker": None}


def settlement(amount, day_offset=0, payer="0xPayerAAAAAAAAAAAAAAAAAAAAAA"):
    now = datetime(2026, 7, 6, 12, 0, tzinfo=timezone.utc)
    from datetime import timedelta
    return {
        "Timestamp": now - timedelta(days=day_offset),
        "PayerAddress": payer,
        "WalletAddress": "0xCharityWallet000000000000000",
        "Amount": str(amount),
        "Currency": "USDC",
        "Network": "BASE_SEPOLIA",
        "TransactionId": "0xabc123def456abc123def456abc1",
        "Status": "SETTLED",
    }


def test_collect_impact_aggregates():
    client = FakeWafClient([
        settlement("0.005", 0),
        settlement("0.05", 0, payer="0xPayerBBBBBBBBBBBBBBBBBBBBBB"),
        settlement("0.005", 3),
    ])
    now = datetime(2026, 7, 6, 13, 0, tzinfo=timezone.utc)
    out = dash.collect_impact(client, now=now)
    assert abs(out["total_usdc"] - 0.06) < 1e-9
    assert out["payments"] == 3
    assert out["unique_payers"] == 2
    assert len(out["series"]) == 30
    today = [p for p in out["series"] if p["date"] == "2026-07-06"][0]
    assert abs(today["amount"] - 0.055) < 1e-9
    assert out["recent"][0]["payer"].startswith("0xPaye")
    assert "..." in out["recent"][0]["payer"]  # truncated, never full


def test_handler_serves_page_and_api(monkeypatch):
    monkeypatch.setattr(dash, "wafv2", lambda: FakeWafClient([settlement("0.01")]))
    dash._cache["at"] = 0
    resp = dash.handler({"rawPath": "/"}, None)
    assert resp["statusCode"] == 200
    assert "Crawl for Good" in resp["body"]
    resp = dash.handler({"rawPath": "/api/impact"}, None)
    body = json.loads(resp["body"])
    assert body["charity"]["name"] == "TestCharity"
    assert body["currency_mode"] == "TEST"


def test_handler_degrades_when_stats_unavailable(monkeypatch):
    class Boom:
        def list_settlement_records(self, **k):
            raise RuntimeError("no monetization configured")
    monkeypatch.setattr(dash, "wafv2", lambda: Boom())
    dash._cache["at"] = 0
    resp = dash.handler({"rawPath": "/api/impact"}, None)
    body = json.loads(resp["body"])
    assert resp["statusCode"] == 200
    assert body["total_usdc"] == 0.0
    assert "unavailable" in body["note"]


def test_path_traversal_falls_back_to_index():
    resp = dash.handler({"rawPath": "/../app.py"}, None)
    assert "Crawl for Good" in resp["body"]
