"""Content pack loading, validation, and catalog generation.

A content pack is a directory containing manifest.json plus the item
files it references. The pack is the unit of configurability: point the
publish script at a different directory and you are selling different
content. Nothing else in the system knows what the content is.
"""

import json
import os
from decimal import Decimal

REQUIRED_MANIFEST_FIELDS = (
    "pack", "name", "version", "content_license",
    "base_price_usdc", "tiers", "items",
)
REQUIRED_ITEM_FIELDS = ("id", "title", "file", "format", "tier", "summary")

# WAF PriceAmount allows up to 3 decimal places
PRICE_QUANTUM = Decimal("0.001")


class PackError(ValueError):
    pass


def load_manifest(pack_dir):
    path = os.path.join(pack_dir, "manifest.json")
    if not os.path.isfile(path):
        raise PackError(f"no manifest.json in {pack_dir}")
    with open(path) as f:
        try:
            manifest = json.load(f)
        except ValueError as e:
            raise PackError(f"manifest.json is not valid JSON: {e}")
    validate_manifest(manifest, pack_dir)
    return manifest


def validate_manifest(manifest, pack_dir=None):
    for field in REQUIRED_MANIFEST_FIELDS:
        if field not in manifest:
            raise PackError(f"manifest missing required field '{field}'")

    base = Decimal(str(manifest["base_price_usdc"]))
    if base <= 0 or base != base.quantize(PRICE_QUANTUM):
        raise PackError(
            "base_price_usdc must be positive with at most 3 decimal places "
            "(WAF PriceAmount constraint)")

    tiers = manifest["tiers"]
    if not tiers:
        raise PackError("at least one tier is required")
    seen_prefixes = set()
    for name, tier in tiers.items():
        prefix = tier.get("path_prefix", "")
        mult = tier.get("price_multiplier")
        if not prefix.startswith("/") or not prefix.endswith("/"):
            raise PackError(
                f"tier '{name}' path_prefix must start and end with '/'")
        if prefix in seen_prefixes:
            raise PackError(f"duplicate tier path_prefix '{prefix}'")
        seen_prefixes.add(prefix)
        if not isinstance(mult, int) or not 1 <= mult <= 100:
            raise PackError(
                f"tier '{name}' price_multiplier must be an integer 1-100 "
                "(WAF PriceMultiplier constraint)")

    ids = set()
    for item in manifest["items"]:
        for field in REQUIRED_ITEM_FIELDS:
            if field not in item:
                raise PackError(
                    f"item {item.get('id', '?')} missing field '{field}'")
        if item["id"] in ids:
            raise PackError(f"duplicate item id '{item['id']}'")
        ids.add(item["id"])
        if item["tier"] not in tiers:
            raise PackError(
                f"item '{item['id']}' references unknown tier '{item['tier']}'")
        if pack_dir is not None:
            fp = os.path.join(pack_dir, item["file"])
            if not os.path.isfile(fp):
                raise PackError(f"item '{item['id']}' file not found: {fp}")


def item_price_usdc(manifest, item):
    base = Decimal(str(manifest["base_price_usdc"]))
    mult = manifest["tiers"][item["tier"]]["price_multiplier"]
    return str((base * mult).quantize(PRICE_QUANTUM).normalize())


def item_key(manifest, item):
    """S3 key / URL path for an item: <tier_prefix><id>.<ext>."""
    prefix = manifest["tiers"][item["tier"]]["path_prefix"]
    ext = ".json" if item["format"] == "application/json" else ".md"
    return f"{prefix.lstrip('/')}{item['id']}{ext}"


def build_catalog(manifest, base_url=""):
    """The free, machine-readable index agents fetch before buying."""
    return {
        "pack": manifest["pack"],
        "name": manifest["name"],
        "version": manifest["version"],
        "description": manifest.get("description", ""),
        "publisher": manifest.get("publisher", ""),
        "publisher_url": manifest.get("publisher_url", ""),
        "content_license": manifest["content_license"],
        "beneficiary_note": manifest.get("beneficiary_note", ""),
        "payment": {
            "protocol": "x402",
            "note": ("Item requests return HTTP 402 with payment "
                     "requirements. Pay and retry with the X-PAYMENT "
                     "header. The catalog is always free."),
        },
        "items": [
            {
                "id": item["id"],
                "title": item["title"],
                "summary": item["summary"],
                "format": item["format"],
                "tier": item["tier"],
                "price_usdc": item_price_usdc(manifest, item),
                "url": f"{base_url}/{item_key(manifest, item)}",
            }
            for item in manifest["items"]
        ],
    }


def build_monetize_rules(manifest, starting_priority=10):
    """WAF rules implementing the pack's tier pricing: one Monetize rule
    per tier, matching its path prefix, with the tier's multiplier."""
    rules = []
    priority = starting_priority
    for name, tier in sorted(manifest["tiers"].items()):
        rules.append({
            "Name": f"monetize-{manifest['pack']}-{name}"[:128],
            "Priority": priority,
            "Statement": {
                "ByteMatchStatement": {
                    "SearchString": tier["path_prefix"].encode(),
                    "FieldToMatch": {"UriPath": {}},
                    "TextTransformations": [
                        {"Priority": 0, "Type": "LOWERCASE"}],
                    "PositionalConstraint": "STARTS_WITH",
                },
            },
            "Action": {
                "Monetize": {
                    "PriceMultiplier": str(tier["price_multiplier"]),
                },
            },
            "VisibilityConfig": {
                "SampledRequestsEnabled": True,
                "CloudWatchMetricsEnabled": True,
                "MetricName": f"monetize_{name}"[:128],
            },
        })
        priority += 1
    return rules
