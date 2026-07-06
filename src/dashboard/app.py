"""Public impact dashboard: how much AI traffic has paid, and to whom.

  GET /            the page (static, no data inside)
  GET /api/impact  totals + daily series + recent settlements

Data comes from the WAF AI traffic monetization reporting APIs
(us-east-1, CLOUDFRONT scope). The endpoint is deliberately public --
transparency is the product -- and returns only aggregate figures plus
truncated payer addresses.
"""

import json
import os
import time
from datetime import datetime, timedelta, timezone

import boto3

CHARITY_NAME = os.environ.get("CHARITY_NAME", "charity")
CHARITY_URL = os.environ.get("CHARITY_URL", "")
WALLET_ADDRESS = os.environ.get("WALLET_ADDRESS", "")
CURRENCY_MODE = os.environ.get("CURRENCY_MODE", "TEST")
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
CACHE_SECONDS = 120

_wafv2 = None
_cache = {"at": 0, "body": None}


def wafv2():
    global _wafv2
    if _wafv2 is None:
        # CLOUDFRONT-scope reporting lives in us-east-1
        _wafv2 = boto3.client("wafv2", region_name="us-east-1")
    return _wafv2


def _truncate_addr(addr):
    if not addr or len(addr) < 12:
        return addr or ""
    return f"{addr[:6]}...{addr[-4:]}"


def collect_impact(client, now=None):
    now = now or datetime.now(timezone.utc)
    window_30 = {"StartTime": now - timedelta(days=30), "EndTime": now}

    total = 0.0
    payments = 0
    payers = set()
    daily = {}
    all_records = []

    marker = None
    while True:
        kwargs = {"TimeWindow": window_30, "Scope": "CLOUDFRONT",
                  "Limit": 100}
        if marker:
            kwargs["NextMarker"] = marker
        resp = client.list_settlement_records(**kwargs)
        for rec in resp.get("Settlements", []):
            amount = float(rec.get("Amount", 0) or 0)
            ts = rec.get("Timestamp")
            day = (ts.strftime("%Y-%m-%d")
                   if hasattr(ts, "strftime") else str(ts)[:10])
            total += amount
            payments += 1
            payers.add(rec.get("PayerAddress", ""))
            daily[day] = daily.get(day, 0.0) + amount
            all_records.append({
                "time": (ts.isoformat()
                         if hasattr(ts, "isoformat") else str(ts)),
                "payer": _truncate_addr(rec.get("PayerAddress", "")),
                "amount": amount,
                "currency": rec.get("Currency", "USDC"),
                "network": rec.get("Network", ""),
                "tx": _truncate_addr(rec.get("TransactionId", "")),
            })
        marker = resp.get("NextMarker")
        if not marker:
            break

    # sort ourselves rather than trusting server-side ordering flags on a
    # preview API surface
    recent = sorted(all_records, key=lambda r: r["time"], reverse=True)[:12]

    series = []
    for i in range(29, -1, -1):
        day = (now - timedelta(days=i)).strftime("%Y-%m-%d")
        series.append({"date": day, "amount": round(daily.get(day, 0.0), 6)})

    return {
        "charity": {"name": CHARITY_NAME, "url": CHARITY_URL},
        "wallet": _truncate_addr(WALLET_ADDRESS),
        "currency_mode": CURRENCY_MODE,
        "window_days": 30,
        "total_usdc": round(total, 6),
        "payments": payments,
        "unique_payers": len(payers),
        "series": series,
        "recent": recent,
        "generated_at": now.isoformat(),
    }


def _json_response(status, body, cache=True):
    headers = {"Content-Type": "application/json"}
    headers["Cache-Control"] = (
        f"public, max-age={CACHE_SECONDS}" if cache else "no-store")
    return {"statusCode": status, "headers": headers,
            "body": json.dumps(body, default=str)}


def _static_response(path):
    name = path.lstrip("/") or "index.html"
    full = os.path.normpath(os.path.join(STATIC_DIR, name))
    if not full.startswith(STATIC_DIR) or not os.path.isfile(full):
        full = os.path.join(STATIC_DIR, "index.html")
    with open(full, "rb") as f:
        body = f.read()
    ctype = "text/html" if full.endswith(".html") else "text/plain"
    return {"statusCode": 200,
            "headers": {"Content-Type": ctype,
                        "Cache-Control": "public, max-age=300"},
            "body": body.decode("utf-8")}


def handler(event, context):
    path = (event.get("rawPath") or
            event.get("requestContext", {}).get("http", {}).get("path", "/"))
    if path == "/api/impact":
        if time.time() - _cache["at"] < CACHE_SECONDS and _cache["body"]:
            return _json_response(200, _cache["body"])
        try:
            body = collect_impact(wafv2())
        except Exception as e:  # revenue APIs unavailable pre-monetization
            body = {
                "charity": {"name": CHARITY_NAME, "url": CHARITY_URL},
                "wallet": _truncate_addr(WALLET_ADDRESS),
                "currency_mode": CURRENCY_MODE,
                "window_days": 30, "total_usdc": 0.0, "payments": 0,
                "unique_payers": 0,
                "series": [], "recent": [],
                "note": f"revenue statistics unavailable: {type(e).__name__}",
                "generated_at": datetime.now(timezone.utc).isoformat(),
            }
        _cache["at"] = time.time()
        _cache["body"] = body
        return _json_response(200, body)
    return _static_response(path)
