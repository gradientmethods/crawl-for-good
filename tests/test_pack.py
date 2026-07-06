import copy
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shared import pack  # noqa: E402

PACK_DIR = os.path.join(os.path.dirname(__file__), "..",
                        "content-packs", "agentic-payments")


def manifest():
    return pack.load_manifest(PACK_DIR)


def test_default_pack_is_valid():
    m = manifest()
    assert m["pack"] == "agentic-payments"
    assert len(m["items"]) >= 6


def test_item_prices_follow_tiers():
    m = manifest()
    std = [i for i in m["items"] if i["tier"] == "standard"][0]
    prem = [i for i in m["items"] if i["tier"] == "premium"][0]
    assert pack.item_price_usdc(m, std) == "0.005"
    assert pack.item_price_usdc(m, prem) == "0.05"


def test_item_keys_land_under_tier_prefixes():
    m = manifest()
    for item in m["items"]:
        key = pack.item_key(m, item)
        prefix = m["tiers"][item["tier"]]["path_prefix"].lstrip("/")
        assert key.startswith(prefix)
        assert key.endswith(".json" if item["format"] == "application/json"
                            else ".md")


def test_catalog_is_complete_and_priced():
    m = manifest()
    cat = pack.build_catalog(m, base_url="https://example.cloudfront.net")
    assert cat["payment"]["protocol"] == "x402"
    assert len(cat["items"]) == len(m["items"])
    for entry in cat["items"]:
        assert entry["url"].startswith("https://example.cloudfront.net/items/")
        assert float(entry["price_usdc"]) > 0


def test_monetize_rules_match_tiers():
    m = manifest()
    rules = pack.build_monetize_rules(m)
    assert len(rules) == len(m["tiers"])
    by_name = {r["Name"]: r for r in rules}
    std = by_name["monetize-agentic-payments-standard"]
    prem = by_name["monetize-agentic-payments-premium"]
    assert std["Action"]["Monetize"]["PriceMultiplier"] == "1"
    assert prem["Action"]["Monetize"]["PriceMultiplier"] == "10"
    assert std["Statement"]["ByteMatchStatement"]["SearchString"] == \
        b"/items/standard/"
    assert std["Statement"]["ByteMatchStatement"]["PositionalConstraint"] == \
        "STARTS_WITH"
    # priorities must be unique
    priorities = [r["Priority"] for r in rules]
    assert len(set(priorities)) == len(priorities)


@pytest.mark.parametrize("mutate,fragment", [
    (lambda m: m.pop("base_price_usdc"), "base_price_usdc"),
    (lambda m: m.update(base_price_usdc="0.0001"), "decimal"),
    (lambda m: m["tiers"]["standard"].update(price_multiplier=101),
     "price_multiplier"),
    (lambda m: m["tiers"]["standard"].update(path_prefix="items/"),
     "path_prefix"),
    (lambda m: m["items"][0].update(tier="nonexistent"), "unknown tier"),
    (lambda m: m["items"].append(dict(m["items"][0])), "duplicate item id"),
])
def test_manifest_validation_rejects(mutate, fragment):
    m = copy.deepcopy(manifest())
    mutate(m)
    with pytest.raises(pack.PackError) as e:
        pack.validate_manifest(m)
    assert fragment.split()[0] in str(e.value)


def test_missing_item_file_rejected(tmp_path):
    m = copy.deepcopy(manifest())
    m["items"][0]["file"] = "items/does-not-exist.md"
    (tmp_path / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(pack.PackError, match="not found"):
        pack.load_manifest(str(tmp_path))


def test_all_item_files_are_valid_payloads():
    m = manifest()
    for item in m["items"]:
        path = os.path.join(PACK_DIR, item["file"])
        with open(path, "rb") as f:
            body = f.read()
        assert len(body) > 200, item["id"]
        if item["format"] == "application/json":
            json.loads(body)
