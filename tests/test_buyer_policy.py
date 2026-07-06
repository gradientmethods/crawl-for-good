import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "buyer"))

from research_agent import (  # noqa: E402
    MockSigner, PaymentPolicy, PolicyViolation, parse_challenge,
)


def challenge_body(amount_atomic="5000", pay_to="0xGOODWALLET000000000000000001"):
    return json.dumps({
        "x402Version": 1,
        "accepts": [{
            "scheme": "exact", "network": "base-sepolia",
            "maxAmountRequired": amount_atomic, "decimals": 6,
            "asset": "USDC", "payTo": pay_to, "resource": "/items/x",
        }],
    }).encode()


def test_parse_challenge_converts_atomic_units():
    _, entry, price, recipient = parse_challenge(challenge_body("5000"))
    assert float(price) == 0.005
    assert recipient.startswith("0xGOOD")


def test_policy_allows_within_limits():
    p = PaymentPolicy("0.25", "0.06")
    p.authorize("0.05", "0xabc")
    p.record("0.05")
    assert float(p.spent) == 0.05


def test_policy_rejects_over_ceiling():
    p = PaymentPolicy("0.25", "0.06")
    with pytest.raises(PolicyViolation, match="ceiling"):
        p.authorize("0.061", "0xabc")


def test_policy_rejects_session_cap_breach():
    p = PaymentPolicy("0.10", "0.06")
    p.authorize("0.05", "0xabc"); p.record("0.05")
    p.authorize("0.05", "0xabc"); p.record("0.05")
    with pytest.raises(PolicyViolation, match="session cap"):
        p.authorize("0.005", "0xabc")


def test_policy_recipient_allowlist():
    p = PaymentPolicy("0.25", "0.06",
                      allowed_recipients=["0xGOODWALLET000000000000000001"])
    p.authorize("0.01", "0xgoodwallet000000000000000001")  # case-insensitive
    with pytest.raises(PolicyViolation, match="allowlisted"):
        p.authorize("0.01", "0xEVILWALLET000000000000000001")


def test_policy_rejects_nonpositive():
    p = PaymentPolicy("0.25", "0.06")
    with pytest.raises(PolicyViolation):
        p.authorize("0", "0xabc")


def test_mock_signer_produces_matching_proof():
    signer = MockSigner()
    signer.open_session("0.25")
    challenge = json.loads(challenge_body("5000"))
    proof = json.loads(signer.pay(challenge))
    assert proof["amount"] == "5000"
    assert proof["payTo"].startswith("0xGOOD")
    assert proof["nonce"]
