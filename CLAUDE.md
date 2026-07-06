# crawl-for-good

x402 paywall for AI traffic (AWS WAF AI traffic monetization) + paying
buyer agent (Amazon Bedrock AgentCore Payments). Revenue goes to a
charity wallet; a public dashboard proves it.

## Layout

- `content-packs/<pack>/`: pluggable content: manifest.json + items.
  The manifest drives catalog generation AND WAF pricing rules.
- `src/shared/pack.py`: manifest validation, catalog, Monetize rules.
  Pure logic; keep AWS calls out.
- `src/dashboard/`: public impact page + /api/impact (WAF revenue APIs).
- `buyer/research_agent.py`: the paying agent. PaymentPolicy is the
  deterministic guardrail layer; never move its checks into a prompt.
- `scripts/`: publish content, configure the WebACL, bootstrap the
  payment manager. The WebACL lives in a script (not CFN) because the
  monetization surface is newer than CloudFormation coverage.
- `tests/mock_seller.py`: local x402 seller; the end-to-end tests run
  the real buyer code path against it over HTTP.

## Conventions

- TEST currency mode / testnet chains are the default everywhere; REAL
  requires explicit flags and refuses testnet chains.
- Prices: WAF PriceAmount allows max 3 decimals; multipliers 1-100.
  `pack.py` enforces both; keep validation there.
- Both AWS services are preview-era: verify API fields against botocore
  service definitions before extending calls.
- Run `make test` and `make lint` before committing.
