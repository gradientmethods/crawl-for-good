# The x402 Protocol, Explained for Implementers

*Part of the Agentic Payments Field Guide (CC-BY-4.0, Gradient Methods).*

x402 revives HTTP status code 402 ("Payment Required", reserved since 1997)
as a working payment negotiation between two machines. The core idea: a
server quotes a price inside a 402 response, the client pays on a blockchain
rail (typically USDC), and retries the same request carrying proof of
payment. No accounts, no API keys, no invoices.

## The wire flow

1. **Request.** The client requests a protected resource normally:
   `GET /items/premium/dataset.json`.

2. **Challenge.** The server responds `402 Payment Required` with a
   machine-readable body listing one or more `accepts` entries. Each entry
   specifies: `scheme` (e.g. `exact`), `network` (e.g. `base`,
   `base-sepolia`), `maxAmountRequired` (in the asset's atomic units),
   `asset` (the token contract address), `payTo` (the recipient wallet),
   `resource` (the URL being purchased), `maxTimeoutSeconds`, and a
   human-readable `description`.

3. **Payment.** The client selects an entry it can satisfy, constructs a
   payment authorization for exactly that amount to exactly that recipient,
   and signs it with its wallet key. Under the `exact` scheme on EVM chains
   this is an EIP-3009 `transferWithAuthorization` signature: the client
   authorizes the transfer without broadcasting a transaction itself.

4. **Proof and retry.** The client retries the request with an `X-PAYMENT`
   header containing the base64-encoded payment payload (version, scheme,
   network, and the signed authorization).

5. **Verification and settlement.** The server (or a facilitator service
   acting for it) verifies the signature, amount, recipient, and freshness,
   settles the transfer on-chain, and serves the resource with an
   `X-PAYMENT-RESPONSE` header carrying the settlement details.

The full round trip completes in a single retry cycle. Sub-cent payments
are economical because settlement happens on low-fee rails and
verification is a signature check, not a card authorization.

## Roles

- **Resource server**: prices the content, issues challenges, gates access.
- **Facilitator**: verifies payment payloads and executes settlement so the
  resource server never touches keys or chains directly. Managed offerings
  (CloudFront/WAF AI traffic monetization, commercial facilitators) play
  this role at the edge.
- **Client/agent**: holds (or borrows) a wallet, applies its spending
  policy, signs authorizations. Managed offerings (Amazon Bedrock AgentCore
  Payments) wrap this role with sessions, spend caps, and audit trails.

## What implementers get wrong

- **Trusting the challenge blindly.** A compromised or misconfigured server
  can quote any price. Buyer-side policy (per-request and per-session caps)
  must be enforced *outside* the code path that reads the challenge.
- **Replaying proofs.** Authorizations carry nonces and validity windows;
  servers must reject reuse. If you build your own verifier, this is the
  bug you will ship first.
- **Ignoring test mode.** Both sides support testnets (e.g. Base Sepolia)
  and test currency modes. Wire the full loop with worthless tokens before
  a single real cent moves.
- **Conflating pricing with authorization.** 402 says "pay to read this
  once." It is not authentication, not a license, and not a session. Treat
  each as its own layer.
