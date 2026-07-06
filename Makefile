.PHONY: test lint local-loop deploy

STACK ?= crawl-for-good

test:
	python3 -m pytest tests/ -q

lint:
	cfn-lint template.yaml

# Run the full x402 loop on localhost: mock seller + buyer agent
local-loop:
	python3 tests/mock_seller.py --pack content-packs/agentic-payments --port 8402 & \
	sleep 1 && python3 buyer/research_agent.py \
	  --catalog http://127.0.0.1:8402/catalog.json \
	  --signer mock --session-cap 0.25 --request-ceiling 0.06 \
	  --out ./downloads; kill %1

deploy:
	sam deploy --stack-name $(STACK) --guided --capabilities CAPABILITY_IAM
