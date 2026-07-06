# Merchant-Side x402 Integration Checklist

*Part of the Agentic Payments Field Guide (CC-BY-4.0, Gradient Methods).*

Eighteen decisions to make, in roughly the order they bite.

## Pricing and catalog

1. **Decide what is free.** Your catalog/manifest must be free, or agents
   cannot discover what to buy. Gate items, never the index.
2. **Price in tiers, not per item.** Managed monetization layers price via
   a base amount and per-rule multipliers; design your URL structure so a
   path prefix implies a tier (e.g. `/items/standard/`, `/items/premium/`).
3. **Set prices in atomic sanity ranges.** Micro-pricing works because
   retries are cheap: an agent that pays $0.005 for the wrong item shrugs;
   one that pays $5 files a dispute you have no process for.
4. **Version your content.** Agents cache. Include a version or date field
   in every item so a buyer can tell stale from current without re-buying.

## Networks and settlement

5. **Choose chains deliberately.** USDC on Base and Solana are the
   defaults in current tooling; testnets (Base Sepolia, Solana Devnet)
   exist for rehearsal. Support at least one testnet in every environment.
6. **Control the receiving wallet.** The `payTo` address is where the money
   goes. Treat its configuration like a production secret: reviewed,
   access-controlled, and monitored. (In this project it is a deploy-time
   parameter; the reference deployment routes it to a charity.)
7. **Decide custody.** Funds settle wallet-to-wallet; there is no
   marketplace holding your balance. Who holds the key to the receiving
   wallet, and what is the sweep procedure?

## Edge behavior

8. **Distinguish agent traffic from human traffic.** Humans should never
   see a 402 they cannot act on. Scope monetization rules to AI/bot
   traffic signals or to machine-only paths.
9. **Keep verification at the edge.** Managed options (WAF AI traffic
   monetization) verify proof-of-payment before the request reaches your
   origin; your origin then needs no payment logic at all.
10. **Start in test currency mode.** Run the full challenge/pay/verify loop
    with test settlement before flipping to real. The flip should be a
    one-line configuration change, verified in a canary window.
11. **Plan the block-vs-price transition.** You likely block bots today.
    Decide which bot categories move from Block to Monetize, and in what
    order (verified crawlers first, unverified agents later).

## Operations

12. **Instrument revenue from day one.** Use the platform's revenue
    statistics and settlement records as the source of truth; reconcile
    against on-chain balance periodically.
13. **Alert on anomalies in both directions.** Zero revenue when traffic
    exists means the payment path broke. Revenue spikes mean a pricing bug
    or an agent loop; both deserve a page.
14. **Log the challenge rate.** 402-issued vs 402-satisfied is your
    conversion funnel. A collapse in satisfaction rate usually means your
    prices drifted above agents' policy caps.
15. **Publish terms machines can read.** License, usage rights, and rate
    limits belong in the catalog metadata, not a PDF.

## Governance

16. **Decide refund posture up front.** On-chain settlement has no
    chargeback. Your realistic options are re-serve, credit, or nothing;
    document which.
17. **Review tax and revenue recognition.** Crypto-denominated micro
    revenue is still revenue. Loop in whoever files your taxes before the
    first real dollar, not after.
18. **Keep a kill switch.** One action should return your rules to Block
    (or Allow) if the payment layer misbehaves. Rehearse it.
