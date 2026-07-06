"""The full loop, locally: buyer agent vs mock seller over real HTTP.

This is the rehearsal for the AWS deployment: same buyer code path
(catalog -> 402 -> policy -> pay -> proof retry), with the MockSigner in
place of AgentCore Payments and the mock seller in place of
CloudFront+WAF.
"""

import json
import os
import sys
import threading
from http.server import HTTPServer

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "buyer"))

from tests.mock_seller import MockSellerState, make_handler  # noqa: E402
from research_agent import (  # noqa: E402
    MockSigner, PaymentPolicy, PolicyViolation, acquire, http_get,
)

PACK_DIR = os.path.join(os.path.dirname(__file__), "..",
                        "content-packs", "agentic-payments")


@pytest.fixture()
def seller():
    state = MockSellerState(PACK_DIR)
    server = HTTPServer(("127.0.0.1", 0), make_handler(state, ""))
    state.base = f"http://127.0.0.1:{server.server_port}"
    server.RequestHandlerClass.base_url = state.base
    # regenerate handler with correct base URL for catalog links
    server.RequestHandlerClass = make_handler(state, state.base)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield state
    server.shutdown()


def log(_msg):
    pass


def test_catalog_is_free(seller):
    status, _, body = http_get(seller.base + "/catalog.json")
    assert status == 200
    catalog = json.loads(body)
    assert catalog["pack"] == "agentic-payments"


def test_item_requires_payment_then_serves(seller):
    catalog = json.loads(http_get(seller.base + "/catalog.json")[2])
    item = catalog["items"][0]

    # bare request: 402 with x402 requirements
    status, _, body = http_get(item["url"])
    assert status == 402
    challenge = json.loads(body)
    assert challenge["accepts"][0]["payTo"] == seller.wallet

    # paid request through the buyer code path
    signer = MockSigner()
    signer.open_session("0.25")
    policy = PaymentPolicy("0.25", "0.06")
    content = acquire(item["url"], signer, policy, log)
    assert len(content) > 200
    assert float(policy.spent) == float(item["price_usdc"])
    assert seller.settled  # settlement recorded seller-side


def test_replayed_proof_rejected(seller):
    catalog = json.loads(http_get(seller.base + "/catalog.json")[2])
    item = catalog["items"][0]
    signer = MockSigner()
    signer.open_session("0.25")

    status, _, body = http_get(item["url"])
    challenge = json.loads(body)
    proof = signer.pay(challenge)

    import base64
    header = {"X-PAYMENT": base64.b64encode(proof.encode()).decode()}
    first, _, _ = http_get(item["url"], headers=header)
    second, _, _ = http_get(item["url"], headers=header)
    assert first == 200
    assert second == 402  # nonce is single-use


def test_policy_declines_premium_item_over_ceiling(seller):
    catalog = json.loads(http_get(seller.base + "/catalog.json")[2])
    premium = [i for i in catalog["items"] if i["tier"] == "premium"][0]
    signer = MockSigner()
    signer.open_session("0.25")
    # ceiling below the premium price: the guardrail must fire
    policy = PaymentPolicy("0.25", "0.01")
    with pytest.raises(PolicyViolation, match="ceiling"):
        acquire(premium["url"], signer, policy, log)
    assert float(policy.spent) == 0


def test_wrong_recipient_fails_policy(seller):
    catalog = json.loads(http_get(seller.base + "/catalog.json")[2])
    item = catalog["items"][0]
    signer = MockSigner()
    signer.open_session("0.25")
    policy = PaymentPolicy("0.25", "0.06",
                           allowed_recipients=["0xSOMEONE_ELSE"])
    with pytest.raises(PolicyViolation, match="allowlisted"):
        acquire(item["url"], signer, policy, log)
