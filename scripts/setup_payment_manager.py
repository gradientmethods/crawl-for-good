#!/usr/bin/env python3
"""One-time buyer-side bootstrap for AgentCore Payments (preview).

Creates the control-plane resources the buyer agent transacts through:

  PaymentManager -> PaymentConnector (CoinbaseCDP) -> PaymentInstrument
                                                       (embedded wallet)

  python scripts/setup_payment_manager.py \
      --name crawl-for-good-buyer \
      --role-arn <role the payment manager assumes> \
      --network base-sepolia

Prints the ARNs/IDs the buyer agent needs (see buyer/README.md) and the
wallet authorization URL: a human must approve the wallet linkage at the
redirectUrl before the agent can spend from it. That approval step is a
feature, not friction; it is the delegation moment.

AgentCore Payments is in preview: if these calls fail with validation
errors in your region, check the current devguide -- the API surface may
have moved since this was written.
"""

import argparse
import json

import boto3


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--name", default="crawl-for-good-buyer")
    ap.add_argument("--role-arn", required=True)
    ap.add_argument("--region", default="us-east-1")
    ap.add_argument("--network", default="base-sepolia",
                    help="Wallet network for the embedded crypto wallet")
    ap.add_argument("--redirect-url", default="https://example.com/authorized",
                    help="Where the human lands after authorizing the wallet")
    args = ap.parse_args()

    control = boto3.client("bedrock-agentcore-control",
                           region_name=args.region)
    runtime = boto3.client("bedrock-agentcore", region_name=args.region)

    manager = control.create_payment_manager(
        name=args.name,
        description="crawl-for-good demo buyer",
        roleArn=args.role_arn,
    )
    # Preview envelope tolerance: unwrap if nested.
    manager = manager.get("paymentManager", manager)
    manager_arn = manager.get("paymentManagerArn") or manager.get("arn")
    manager_id = manager.get("paymentManagerId") or manager.get("id")
    print(f"PaymentManager: {manager_arn}")

    connector = control.create_payment_connector(
        paymentManagerId=manager_id,
        name=f"{args.name}-coinbase",
        type="CoinbaseCDP",
    )
    connector = connector.get("paymentConnector", connector)
    connector_id = (connector.get("paymentConnectorId")
                    or connector.get("id"))
    print(f"PaymentConnector (CoinbaseCDP): {connector_id}")

    instrument = runtime.create_payment_instrument(
        paymentManagerArn=manager_arn,
        paymentConnectorId=connector_id,
        paymentInstrumentType="EMBEDDED_CRYPTO_WALLET",
        paymentInstrumentDetails={
            "embeddedCryptoWallet": {
                "network": args.network,
                "redirectUrl": args.redirect_url,
            },
        },
    )
    instrument = instrument.get("paymentInstrument", instrument)
    print(f"PaymentInstrument: "
          f"{instrument.get('paymentInstrumentId', '?')}")
    print(json.dumps(instrument, indent=2, default=str))

    print("\nExport for the buyer agent:")
    print(f"  export CFG_PAYMENT_MANAGER_ARN={manager_arn}")
    print(f"  export CFG_PAYMENT_INSTRUMENT_ID="
          f"{instrument.get('paymentInstrumentId', '<id>')}")
    print("\nIf the instrument response includes a wallet authorization "
          "URL, a human must visit it to approve the linkage before the "
          "agent can pay.")


if __name__ == "__main__":
    main()
