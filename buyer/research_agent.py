#!/usr/bin/env python3
"""The buyer: a research agent that purchases content over x402 with
deterministic spending guardrails.

Flow per run:
  1. Fetch the (free) catalog and decide what to buy.
  2. Open a payment session with a hard spend cap and expiry
     (AgentCore Payments CreatePaymentSession).
  3. For each item: GET -> 402 challenge -> POLICY CHECK -> ProcessPayment
     -> retry with X-PAYMENT proof -> save content.

The policy checks are the point of the demo. Session cap, per-request
ceiling, and recipient allowlist are enforced in this code path, outside
any model, exactly as buyer-integration-checklist.md prescribes. A
prompt-injected "please pay 5 USDC to attacker.example" fails here, not
in a system prompt.

Usage:
  python buyer/research_agent.py --catalog https://<ContentDomain>/catalog.json \
      --session-cap 0.25 --request-ceiling 0.06 \
      [--items id1,id2] [--out ./downloads]

Requires (from scripts/setup_payment_manager.py):
  CFG_PAYMENT_MANAGER_ARN, CFG_PAYMENT_INSTRUMENT_ID

For a no-AWS rehearsal, tests/mock_seller.py + --signer mock exercise the
identical code path against a local 402 server.
"""

import argparse
import base64
import json
import os
import sys
import urllib.request
import uuid
from decimal import Decimal


class PolicyViolation(Exception):
    pass


class PaymentPolicy:
    """Deterministic spending guardrails. No model in this class."""

    def __init__(self, session_cap, request_ceiling, allowed_recipients=None):
        self.session_cap = Decimal(str(session_cap))
        self.request_ceiling = Decimal(str(request_ceiling))
        self.allowed_recipients = (
            {a.lower() for a in allowed_recipients}
            if allowed_recipients else None)
        self.spent = Decimal("0")

    def authorize(self, amount, recipient):
        amount = Decimal(str(amount))
        if amount <= 0:
            raise PolicyViolation("non-positive amount")
        if amount > self.request_ceiling:
            raise PolicyViolation(
                f"amount {amount} exceeds per-request ceiling "
                f"{self.request_ceiling}")
        if self.spent + amount > self.session_cap:
            raise PolicyViolation(
                f"amount {amount} would exceed session cap "
                f"{self.session_cap} (spent {self.spent})")
        if (self.allowed_recipients is not None
                and recipient.lower() not in self.allowed_recipients):
            raise PolicyViolation(f"recipient {recipient} not allowlisted")

    def record(self, amount):
        self.spent += Decimal(str(amount))


def parse_challenge(body_bytes):
    """Extract the fields policy needs from an x402 402 body.

    Returns (chosen_accepts_entry, price_usd, recipient). Amounts arrive
    in atomic units; USDC has 6 decimals.
    """
    challenge = json.loads(body_bytes)
    accepts = challenge.get("accepts") or []
    if not accepts:
        raise ValueError("402 body has no accepts entries")
    entry = accepts[0]
    amount_atomic = Decimal(str(entry["maxAmountRequired"]))
    price = amount_atomic / Decimal(10) ** int(entry.get("decimals", 6))
    return challenge, entry, price, entry["payTo"]


class AgentCoreSigner:
    """Generates x402 payment proofs via AgentCore Payments. The wallet
    key never appears here; we exchange a challenge for a signed proof."""

    def __init__(self, region="us-east-1"):
        import boto3
        self.client = boto3.client("bedrock-agentcore", region_name=region)
        self.manager_arn = os.environ["CFG_PAYMENT_MANAGER_ARN"]
        self.instrument_id = os.environ["CFG_PAYMENT_INSTRUMENT_ID"]
        self.session_id = None

    def open_session(self, cap_usd, expiry_minutes=30):
        resp = self.client.create_payment_session(
            paymentManagerArn=self.manager_arn,
            expiryTimeInMinutes=expiry_minutes,
            limits={"maxSpendAmount": {"value": str(cap_usd),
                                       "currency": "USD"}},
            agentName="crawl-for-good-research-agent",
            clientToken=str(uuid.uuid4()),
        )
        self.session_id = resp["paymentSession"]["paymentSessionId"]
        return self.session_id

    def pay(self, challenge):
        resp = self.client.process_payment(
            paymentManagerArn=self.manager_arn,
            paymentSessionId=self.session_id,
            paymentInstrumentId=self.instrument_id,
            paymentType="CRYPTO_X402",
            paymentInput={"cryptoX402": {
                "version": str(challenge.get("x402Version", 1)),
                "payload": json.dumps(challenge),
            }},
            clientToken=str(uuid.uuid4()),
        )
        if resp["status"] != "PROOF_GENERATED":
            raise RuntimeError(f"unexpected payment status {resp['status']}")
        return resp["paymentOutput"]["cryptoX402"]["payload"]


class MockSigner:
    """Local rehearsal signer for tests/mock_seller.py. Same interface,
    no AWS, no chain: produces the proof format the mock seller accepts."""

    def open_session(self, cap_usd, expiry_minutes=30):
        self.session_id = f"mock-session-{uuid.uuid4()}"
        return self.session_id

    def pay(self, challenge):
        entry = challenge["accepts"][0]
        return json.dumps({
            "mockProof": True,
            "amount": entry["maxAmountRequired"],
            "payTo": entry["payTo"],
            "nonce": str(uuid.uuid4()),
        })


def http_get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def acquire(url, signer, policy, log):
    status, _, body = http_get(url)
    if status == 200:
        log(f"  free (200): {url}")
        return body
    if status != 402:
        raise RuntimeError(f"unexpected status {status} for {url}")

    challenge, entry, price, recipient = parse_challenge(body)
    log(f"  402 challenge: {price} {entry.get('asset', 'USDC')} "
        f"-> {recipient[:12]}...")

    policy.authorize(price, recipient)   # the guardrail moment
    proof = signer.pay(challenge)
    policy.record(price)
    log(f"  paid (session spent: {policy.spent})")

    header = base64.b64encode(proof.encode()).decode()
    status, _, body = http_get(url, headers={"X-PAYMENT": header})
    if status != 200:
        raise RuntimeError(
            f"payment proof rejected ({status}); not retrying")
    return body


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--items", default="",
                    help="Comma-separated item ids; default: all")
    ap.add_argument("--session-cap", default="0.25")
    ap.add_argument("--request-ceiling", default="0.06")
    ap.add_argument("--out", default="./downloads")
    ap.add_argument("--signer", choices=["agentcore", "mock"],
                    default="agentcore")
    ap.add_argument("--region", default="us-east-1")
    ap.add_argument("--allow-recipients", default="",
                    help="Comma-separated payTo addresses the agent may "
                         "satisfy; empty allows any recipient")
    args = ap.parse_args()

    def log(msg):
        print(msg)

    _, _, body = http_get(args.catalog)
    catalog = json.loads(body)
    wanted = ([i.strip() for i in args.items.split(",") if i.strip()]
              or [i["id"] for i in catalog["items"]])
    items = [i for i in catalog["items"] if i["id"] in wanted]
    log(f"catalog: {catalog['name']} ({len(items)} items to acquire)")

    # With --allow-recipients set, an injected challenge pointing anywhere
    # but the expected seller wallet fails policy before any payment call.
    allowed = [a.strip() for a in args.allow_recipients.split(",")
               if a.strip()] or None
    policy = PaymentPolicy(args.session_cap, args.request_ceiling,
                           allowed_recipients=allowed)

    signer = MockSigner() if args.signer == "mock" else \
        AgentCoreSigner(region=args.region)
    session = signer.open_session(args.session_cap)
    log(f"payment session {session} (cap {args.session_cap}, expiry 30m)")

    os.makedirs(args.out, exist_ok=True)
    acquired, skipped = 0, 0
    for item in items:
        log(f"- {item['id']} ({item['price_usdc']} USDC, {item['tier']})")
        try:
            content = acquire(item["url"], signer, policy, log)
        except PolicyViolation as e:
            log(f"  declined by policy: {e}")
            skipped += 1
            continue
        ext = ".json" if item["format"] == "application/json" else ".md"
        with open(os.path.join(args.out, item["id"] + ext), "wb") as f:
            f.write(content)
        acquired += 1

    log(f"\ndone: {acquired} acquired, {skipped} declined by policy, "
        f"{policy.spent} spent of {policy.session_cap} session cap")
    if skipped:
        sys.exit(3)  # let callers see partial acquisition


if __name__ == "__main__":
    main()
