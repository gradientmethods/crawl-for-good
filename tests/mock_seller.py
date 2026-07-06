"""A local x402 seller for rehearsal and tests.

Serves a published content pack the way CloudFront+WAF would: the
catalog is free, items answer 402 with x402-shaped payment requirements,
and a request bearing an X-PAYMENT header whose proof matches the
challenge (amount + payTo) gets the content. Nonces are single-use so
replay behavior can be tested.

Run standalone for a full local rehearsal:
  python tests/mock_seller.py --pack content-packs/agentic-payments --port 8402
  python buyer/research_agent.py --catalog http://127.0.0.1:8402/catalog.json \
      --signer mock --session-cap 0.25 --request-ceiling 0.06
"""

import base64
import json
import os
import sys
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from shared import pack  # noqa: E402

USDC_DECIMALS = 6
WALLET = "0xC4a11702277Fq00dDEM0000000000000000GOOD1"


def atomic(price_usdc):
    return str(int(Decimal(price_usdc) * (10 ** USDC_DECIMALS)))


class MockSellerState:
    def __init__(self, pack_dir, wallet=WALLET):
        self.pack_dir = pack_dir
        self.manifest = pack.load_manifest(pack_dir)
        self.wallet = wallet
        self.used_nonces = set()
        self.settled = []  # (key, amount_usdc)

    def catalog(self, base_url):
        return pack.build_catalog(self.manifest, base_url)

    def price_for(self, path):
        for item in self.manifest["items"]:
            if "/" + pack.item_key(self.manifest, item) == path:
                return item, pack.item_price_usdc(self.manifest, item)
        return None, None

    def challenge(self, path, price_usdc):
        return {
            "x402Version": 1,
            "error": "payment required",
            "accepts": [{
                "scheme": "exact",
                "network": "base-sepolia",
                "maxAmountRequired": atomic(price_usdc),
                "decimals": USDC_DECIMALS,
                "asset": "USDC",
                "payTo": self.wallet,
                "resource": path,
                "maxTimeoutSeconds": 60,
                "description": "crawl-for-good mock seller",
            }],
        }

    def verify(self, path, price_usdc, header_value):
        """The checks a real verifier performs: decode, amount, recipient,
        nonce single-use."""
        try:
            proof = json.loads(base64.b64decode(header_value))
        except Exception:
            return False, "undecodable proof"
        if proof.get("amount") != atomic(price_usdc):
            return False, "amount mismatch"
        if proof.get("payTo") != self.wallet:
            return False, "recipient mismatch"
        nonce = proof.get("nonce")
        if not nonce or nonce in self.used_nonces:
            return False, "nonce replay"
        self.used_nonces.add(nonce)
        self.settled.append((path, price_usdc))
        return True, "ok"


def make_handler(state, base_url):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path in ("/", "/catalog.json"):
                self._send(200, state.catalog(base_url))
                return
            item, price = state.price_for(self.path)
            if item is None:
                self._send(404, {"error": "not found"})
                return
            header = self.headers.get("X-PAYMENT")
            if not header:
                self._send(402, state.challenge(self.path, price))
                return
            ok, reason = state.verify(self.path, price, header)
            if not ok:
                self._send(402, {"error": reason,
                                 **state.challenge(self.path, price)})
                return
            with open(os.path.join(state.pack_dir, item["file"]), "rb") as f:
                self._send(200, f.read(), item["format"])

    return Handler


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack", required=True)
    ap.add_argument("--port", type=int, default=8402)
    args = ap.parse_args()
    state = MockSellerState(args.pack)
    base = f"http://127.0.0.1:{args.port}"
    print(f"mock seller on {base} (catalog free, items 402-gated)")
    HTTPServer(("127.0.0.1", args.port),
               make_handler(state, base)).serve_forever()


if __name__ == "__main__":
    main()
