#!/usr/bin/env python3
"""Create or update the WebACL that turns AI traffic into charity revenue.

Builds a CLOUDFRONT-scope WebACL (us-east-1) whose MonetizationConfig
quotes prices in USDC to the configured wallet, with one Monetize rule
per pack tier (path-prefix match, tier price multiplier). The catalog
and everything else stay on the default Allow.

  python scripts/configure_monetization.py \
      --pack content-packs/agentic-payments \
      --wallet <RECEIVING_WALLET_ADDRESS> \
      [--chain BASE_SEPOLIA] [--mode TEST] [--acl-name crawl-for-good]

Defaults are deliberately safe: TEST currency mode on the Base Sepolia
testnet. Rehearse the full loop there, then rerun with
--chain BASE --mode REAL when you mean it.

After it prints the WebACL ARN, attach it to the distribution:
  sam deploy --parameter-overrides WebACLArn=<arn> ...

This lives in a script rather than the SAM template because the
monetization API surface is newer than CloudFormation's WAFv2 coverage;
the script is idempotent (create-or-update by name).

Managed via boto3; requires wafv2 Create/Get/Update/ListWebACLs in
us-east-1.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from shared import pack  # noqa: E402

SCOPE = "CLOUDFRONT"  # CloudFront WebACLs live in us-east-1
CHAINS = ["BASE", "SOLANA", "BASE_SEPOLIA", "SOLANA_DEVNET"]


def build_web_acl_definition(manifest, wallet, chain, mode, acl_name):
    """The full WebACL spec: monetization config + tier pricing rules."""
    return {
        "Name": acl_name,
        "Scope": SCOPE,
        "DefaultAction": {"Allow": {}},
        "Description": (
            f"x402 monetization for pack '{manifest['pack']}'; "
            f"revenue -> {wallet[:10]}... ({mode})"),
        "Rules": pack.build_monetize_rules(manifest),
        "VisibilityConfig": {
            "SampledRequestsEnabled": True,
            "CloudWatchMetricsEnabled": True,
            "MetricName": acl_name.replace("-", "_")[:128],
        },
        "MonetizationConfig": {
            "CurrencyMode": mode,
            "CryptoConfig": {
                "PaymentNetworks": [{
                    "Chain": chain,
                    "WalletAddress": wallet,
                    "Prices": [{
                        "Amount": str(manifest["base_price_usdc"]),
                        "Currency": "USDC",
                    }],
                }],
            },
        },
    }


def find_existing(client, acl_name):
    resp = client.list_web_acls(Scope=SCOPE)
    for acl in resp.get("WebACLs", []):
        if acl["Name"] == acl_name:
            return acl
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack", required=True)
    ap.add_argument("--wallet", required=True,
                    help="Receiving wallet address (the charity's, ideally)")
    ap.add_argument("--chain", default="BASE_SEPOLIA", choices=CHAINS)
    ap.add_argument("--mode", default="TEST", choices=["TEST", "REAL"])
    ap.add_argument("--acl-name", default="crawl-for-good")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.mode == "REAL" and args.chain.endswith(("SEPOLIA", "DEVNET")):
        ap.error("REAL currency mode on a testnet chain makes no sense; "
                 "use --chain BASE or --chain SOLANA")

    manifest = pack.load_manifest(args.pack)
    definition = build_web_acl_definition(
        manifest, args.wallet, args.chain, args.mode, args.acl_name)

    if args.dry_run:
        import json
        print(json.dumps(definition, default=str, indent=2))
        return

    import boto3
    client = boto3.client("wafv2", region_name="us-east-1")
    existing = find_existing(client, args.acl_name)
    if existing:
        current = client.get_web_acl(Name=args.acl_name, Scope=SCOPE,
                                     Id=existing["Id"])
        client.update_web_acl(Id=existing["Id"],
                              LockToken=current["LockToken"], **definition)
        arn = existing["ARN"]
        print(f"updated WebACL {args.acl_name}")
    else:
        resp = client.create_web_acl(**definition)
        arn = resp["Summary"]["ARN"]
        print(f"created WebACL {args.acl_name}")

    print(f"\nWebACL ARN: {arn}")
    print(f"currency mode: {args.mode} | chain: {args.chain} "
          f"| base price: {manifest['base_price_usdc']} USDC")
    print("\nAttach it to the distribution:\n"
          f"  sam deploy --parameter-overrides WebACLArn={arn} "
          f"CurrencyModeDisplay={args.mode}")


if __name__ == "__main__":
    main()
