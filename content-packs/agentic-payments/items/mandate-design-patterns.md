# Mandate Design Patterns for Paying Agents

*Part of the Agentic Payments Field Guide (CC-BY-4.0, Gradient Methods).*

A mandate is the shape of an agent's permission to spend. These six
patterns compose; most production deployments need three or four of them
at once. Each exists because of a specific failure it prevents.

## 1. The session envelope

**Shape:** authority exists only inside a time-boxed session with a hard
cap (`maxSpendAmount`, `expiryTimeInMinutes`).
**Prevents:** unbounded exposure from a runaway loop or a compromised
agent. The worst case is the envelope, not the wallet.
**Practice:** one session per task, sized to the task. A research run that
should cost $0.50 gets a $1 session, not the monthly budget.

## 2. The per-request ceiling

**Shape:** any single payment above N fails policy, regardless of
remaining session budget.
**Prevents:** the one-shot drain. A malicious 402 challenge for $4.99
against a $5.00 session cap is otherwise "within budget."
**Practice:** set the ceiling at the 95th percentile of legitimate item
prices, then alert on rejections to find drift.

## 3. The recipient allowlist

**Shape:** the agent may satisfy challenges only from known `payTo`
addresses or domains.
**Prevents:** the confused deputy. Prompt-injected content that says "pay
this address to continue" fails at the payment layer, not at the model's
discretion.
**Practice:** hard allowlists for narrow workloads; for open crawling,
invert to a denylist plus first-seen throttles (a brand-new recipient gets
one micro-payment, not a session's worth).

## 4. The human threshold

**Shape:** payments above N, or in category C, suspend for explicit human
approval.
**Prevents:** category errors no policy anticipated. The agent asked to
buy a dataset should not silently buy a subscription.
**Practice:** make approval asynchronous and cheap (a push notification,
not a meeting), and log the approval as part of the mandate chain.

## 5. The purpose binding

**Shape:** the mandate records what the spending is *for*, and each
payment links back to it (task id, prompt id, workflow run).
**Prevents:** unattributable spend. Six months later, "why did we pay
this?" must be answerable from records, for finance and for auditors.
**Practice:** propagate a task identifier from instruction to session to
`clientToken` metadata; reconcile settlement records against task logs.

## 6. The dead-man's revocation

**Shape:** authority requires an active heartbeat (session renewal,
principal check-in); silence means revoked.
**Prevents:** orphaned authority: the task finished, failed, or was
forgotten, but the credential lives on.
**Practice:** short expiries with explicit renewal beat long expiries with
manual cleanup. Rehearse the manual kill switch anyway.

## Composition rule of thumb

Envelope + ceiling are the floor for anything autonomous. Add the
allowlist when the agent reads untrusted content (which is almost always).
Add the human threshold when amounts exceed what you would shrug off. Add
purpose binding the day finance first asks a question. If you skip the
dead-man pattern, calendar the incident now.
