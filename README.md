# Crawl for Good

An x402 paywall for AI traffic where all of the money goes to charity.

AI crawlers and agents want your content. Most sites block them. I think the more interesting answer is to hand them a price, and I wanted to prove the whole loop works on AWS with nothing hand-rolled: [AI traffic monetization for AWS WAF](https://aws.amazon.com/blogs/aws/aws-waf-adds-ai-traffic-monetization-capability-to-help-content-owners-charge-ai-bots-for-content-access/) on the seller side, [Amazon Bedrock AgentCore Payments](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/payments.html) on the buyer side, x402 in the middle. Since the demo has to sell something, it sells a dataset about agent payments, and every settled payment lands in a charity's wallet. A public dashboard shows the running total.

![Impact dashboard](docs/impact-light.png)

An earlier generation of this pattern needed a custom Lambda@Edge verifier ([I know because I built one](https://github.com/aws-samples/sample-agentcore-cloudfront-x402-payments)). The edge does the verifying natively now, which shrinks the seller side to a WebACL and some S3 objects. That shrinkage is the story: agentic commerce is becoming infrastructure you configure rather than a system you build.

## The loop

```mermaid
flowchart LR
    subgraph Buyer["Buyer (agent)"]
        A["Research agent\nbuyer/research_agent.py"] --> P["AgentCore Payments\nsession cap · ProcessPayment"]
    end
    subgraph Seller["Seller (this stack)"]
        W["AWS WAF\nMonetize rules + x402 verify"] --> CF["CloudFront"] --> S3["S3 content pack"]
    end
    A -- "GET item, receive 402" --> W
    P -- "X-PAYMENT proof, receive 200" --> W
    W -. "settlement, wallet to wallet" .-> C["Charity wallet"]
    C -.-> D["Public impact dashboard\n(WAF revenue statistics APIs)"]
```

An agent fetches the free `catalog.json` and sees items priced in USDC. Requesting an item returns 402 Payment Required with x402 payment requirements, issued and later verified by WAF at the edge, so the origin contains no payment code at all. The agent's payment layer checks the price against its session spend cap and per-request ceiling, signs a proof, and retries with an `X-PAYMENT` header. Settlement goes straight from the payer's wallet to the charity's. This project never touches the money, and the dashboard reads WAF's settlement records to show what AI traffic has donated so far.

The guardrails are the part I care most about. The buyer agent enforces a session cap, a per-request ceiling, and a recipient allowlist in plain Python, in the payment path, where no amount of prompt injection can argue with them. There is a test where a challenge demands payment to the wrong wallet and the agent refuses. That test is the whole thesis of my [guardrails post](https://gradientmethods.com/pages/blog/testing-agent-guardrails.html) in about fifteen lines.

## What's here

- `content-packs/agentic-payments/`: the default content pack, an original CC-BY-4.0 dataset I'm calling the Agentic Payments Field Guide. Protocol primer, merchant and buyer checklists, machine-readable API maps for AgentCore Payments and WAF monetization, mandate design patterns, a glossary. Data about agent payments, sold via agent payments.
- `template.yaml`: SAM stack for the content origin (private S3 behind CloudFront) and the public dashboard.
- `scripts/configure_monetization.py`: builds the monetizing WebACL. Wallet, chain, base price, currency mode, plus one Monetize rule per pricing tier.
- `scripts/publish_content.py`: publishes any pack to the origin and generates the free catalog.
- `scripts/setup_payment_manager.py`: buyer-side bootstrap. Payment manager, Coinbase CDP connector, embedded wallet, including the step where a human authorizes the wallet. That approval is the delegation moment, not friction.
- `buyer/research_agent.py`: the paying agent with the guardrails described above.
- `tests/mock_seller.py`: a local x402 seller, so the entire loop runs on a laptop with no AWS account.

## The content is a plug-in

The pack directory is the unit of configurability. `manifest.json` declares items, formats, tiers, and prices; the publish script and the WAF pricing rules are both generated from it. To sell your own content (a blog archive, datasets, API docs), copy the directory shape, write your manifest, run the same two scripts. Nothing else in the system knows what the content is.

Pricing works the way WAF wants it to: a base price per payment network, scaled by a per-rule multiplier. Each tier becomes one Monetize rule matching its path prefix, so `/items/standard/` costs 1x and `/items/premium/` costs 10x. The catalog itself is always free, because an agent has to see prices before it can decide to pay.

## Run the loop locally, no AWS account

```bash
pip install -r requirements-dev.txt
make test          # 29 tests, includes the full HTTP loop
make local-loop    # watch the agent shop
```

The local loop starts a mock seller that behaves like the real edge (402 challenges, proof verification, single-use nonces) and runs the actual buyer code path against it. Set `--request-ceiling 0.01` and watch it refuse the premium items. That refusal is the demo.

## Deploy to AWS

You need the SAM CLI, Python 3.12, and an AWS account. Everything defaults to TEST currency mode on the Base Sepolia testnet: the loop is real, the money is not, until you explicitly flip it.

```bash
# 1. The stack (content origin + dashboard)
sam deploy --guided

# 2. Publish the content pack
python scripts/publish_content.py \
  --pack content-packs/agentic-payments \
  --bucket <ContentBucketName> --base-url https://<ContentDomain> \
  --distribution-id <DistributionId>

# 3. Create the monetizing WebACL (TEST mode, testnet)
python scripts/configure_monetization.py \
  --pack content-packs/agentic-payments \
  --wallet <RECEIVING_WALLET> --chain BASE_SEPOLIA --mode TEST

# 4. Attach it (step 3 prints this command with the real ARN)
sam deploy --parameter-overrides WebACLArn=<arn> CurrencyModeDisplay=TEST

# 5. Buyer side, once: payment manager + wallet, then authorize as a human
python scripts/setup_payment_manager.py --name cfg-buyer --role-arn <role>

# 6. Let the agent shop
export CFG_PAYMENT_MANAGER_ARN=... CFG_PAYMENT_INSTRUMENT_ID=...
python buyer/research_agent.py --catalog https://<ContentDomain>/catalog.json \
  --session-cap 0.25 --request-ceiling 0.06
```

Going real means rerunning step 3 with `--chain BASE --mode REAL` and redeploying with `CurrencyModeDisplay=REAL`. Do that only after you have watched TEST settlements appear on the dashboard, and only with a receiving wallet you have verified with the charity. Organizations listed with [The Giving Block](https://thegivingblock.com/) accept USDC directly.

## Honest caveats

Both AWS capabilities are new and AgentCore Payments is in preview. This code is built against the current SDK service definitions and tested end to end against a faithful local mock, but the live-AWS shakedown may surface drift, most likely in `setup_payment_manager.py`. If you hit it, open an issue with the error and I'll fix it.

The prices are micro on purpose. The point is the loop and its guardrails, not the revenue. And the dashboard is public by design; it exposes aggregates and truncated addresses only.

## License

Code is MIT. The default content pack is CC-BY-4.0. Built by [Gradient Methods](https://gradientmethods.com), an applied AI and cloud consultancy. If your platform is deciding what to do about paying (or blocking) AI traffic, [that is literally our beat](https://gradientmethods.com/pages/blog/preparing-for-agentic-commerce.html).
