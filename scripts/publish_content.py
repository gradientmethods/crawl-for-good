#!/usr/bin/env python3
"""Publish a content pack to the content bucket.

Generates catalog.json from the pack manifest, uploads it plus every item
to S3 under the tier path prefixes the WAF pricing rules match, and
invalidates the CloudFront cache.

  python scripts/publish_content.py \
      --pack content-packs/agentic-payments \
      --bucket <ContentBucketName> \
      --base-url https://<ContentDomain> \
      [--distribution-id <DistributionId>] [--dry-run]

Swapping what you sell = pointing --pack at a different directory. The
manifest defines items, tiers, and prices; nothing else changes.
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from shared import pack  # noqa: E402


def upload_plan(pack_dir, manifest, base_url):
    """[(s3_key, content_type, body_bytes)] for the whole pack."""
    plan = []
    catalog = pack.build_catalog(manifest, base_url=base_url.rstrip("/"))
    plan.append(("catalog.json", "application/json",
                 json.dumps(catalog, indent=2).encode()))
    for item in manifest["items"]:
        with open(os.path.join(pack_dir, item["file"]), "rb") as f:
            body = f.read()
        plan.append((pack.item_key(manifest, item), item["format"], body))
    return plan


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack", required=True)
    ap.add_argument("--bucket", required=True)
    ap.add_argument("--base-url", default="",
                    help="Public base URL written into catalog item links")
    ap.add_argument("--distribution-id", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    manifest = pack.load_manifest(args.pack)
    plan = upload_plan(args.pack, manifest, args.base_url)

    print(f"pack '{manifest['pack']}' v{manifest['version']}: "
          f"{len(plan) - 1} items + catalog")
    for key, ctype, body in plan:
        print(f"  s3://{args.bucket}/{key}  ({ctype}, {len(body)} bytes)")
    if args.dry_run:
        return

    import boto3
    s3 = boto3.client("s3")
    for key, ctype, body in plan:
        s3.put_object(Bucket=args.bucket, Key=key, Body=body,
                      ContentType=ctype,
                      CacheControl="public, max-age=300")
    print("uploaded.")

    if args.distribution_id:
        cf = boto3.client("cloudfront")
        cf.create_invalidation(
            DistributionId=args.distribution_id,
            InvalidationBatch={
                "Paths": {"Quantity": 1, "Items": ["/*"]},
                "CallerReference": str(time.time()),
            })
        print("cache invalidated.")


if __name__ == "__main__":
    main()
