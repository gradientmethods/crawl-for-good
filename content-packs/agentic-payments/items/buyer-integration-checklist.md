# Buyer-Side Agent Payment Checklist

*Part of the Agentic Payments Field Guide (CC-BY-4.0, Gradient Methods).*

Before an agent holds spending power, work through this list. Every entry
maps to a real failure mode.

## Authority

1. **Explicit delegation, never ambient.** A human (or a system acting for
   one) grants spending authority with an explicit scope: amount, duration,
   purpose. An agent that "has the wallet key" has not been delegated to;
   it has been handed a loaded credential.
2. **Session-scoped spending.** Open a payment session with a hard cap and
   an expiry for each task (AgentCore Payments models this directly:
   `CreatePaymentSession` takes `maxSpendAmount` and
   `expiryTimeInMinutes`). When the session dies, so does the authority.
3. **Per-request ceilings.** Refuse any single challenge above a threshold
   regardless of remaining session budget. A $4.90 challenge against a $5
   session cap should fail policy even though it fits.

## Enforcement placement

4. **Caps live in the payment layer, not the prompt.** Policy enforced in
   the model's instructions is a suggestion. Policy enforced by the payment
   infrastructure holds even against prompt injection, because the model is
   not consulted.
5. **Keys never enter the context window.** The agent should request
   payments against a vaulted instrument and receive short-lived proofs.
   If a private key or long-lived token can appear in model context, it
   eventually will.
6. **Deny-by-default recipients.** Where the workload allows it, restrict
   which `payTo` addresses or domains the agent may satisfy. A research
   agent has no business paying a recipient that appeared for the first
   time in the content it just read.

## Observability

7. **Every payment links to its cause.** Log request, challenge, decision,
   and proof with the task or prompt identifier that motivated it. "Why did
   the agent spend this?" must be answerable from logs alone.
8. **Budget telemetry, not just logs.** Remaining session budget is a
   metric; burn-rate anomalies are alerts. An agent that spends its daily
   budget in ninety seconds is a bug you want paged on, not discovered in
   settlement records.
9. **Reconcile independently.** Periodically compare the agent's own
   accounting against wallet balance and the seller-side settlement
   records. Disagreement means a bug or an incident; both are urgent.

## Failure handling

10. **Treat 402 as a negotiation, not an order.** Policy may decline. The
    agent needs a graceful "could not acquire, here is why" path that the
    calling workflow can handle, or it will loop and retry itself broke.
11. **Idempotency on retries.** Use client tokens so a network timeout
    cannot double-pay (the AgentCore APIs accept `clientToken` for exactly
    this reason).
12. **Rehearse revocation.** Killing an agent's spending power mid-task
    should take one action and less than a minute. If revocation requires
    a deploy, it is not a control.
