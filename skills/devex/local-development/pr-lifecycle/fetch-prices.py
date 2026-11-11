#!/usr/bin/env python3
"""Build a Claude-on-Bedrock rate card from the public AWS Price List (no auth).

Usage: fetch-prices.py [region]   (default us-east-1)
Prints markdown-fenced-free JSON to stdout:
  {"as_of": <AWS publicationDate>, "fetched_at": ..., "region": ..., "source": ...,
   "unit": "USD per 1M tokens",
   "models": {"claude-sonnet-5-5": {"standard": {"input":..,"output":..,"cache_read":..,
              "cache_write_5m":..,"cache_write_1h":..}, "global": {...}}, ...}}
Model keys are slugs of the AWS service name ("Claude Sonnet 5.5" -> claude-sonnet-5-5);
look up a full model id (e.g. claude-haiku-4-5-20251001) by longest slug prefix.
Exit non-zero on any fetch/parse problem; callers must fall back, never guess.
"""
import json, re, sys, urllib.request
from datetime import datetime, timezone

URL = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrockFoundationModels/current/index.json"
DIMS = {  # usagetype fragment -> (tier, key)
    "cache_write_tokens_1h": "cache_write_1h", "cache_write_tokens": "cache_write_5m",
    "cache_read_tokens": "cache_read", "input_tokens": "input", "output_tokens": "output",
}

def slug(service):
    name = re.sub(r"\s*\(Amazon Bedrock Edition\)", "", service).strip().lower()
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-")

def build_card(offer, region="us-east-1"):
    """Turn an AWS Price List offer document into the rate card dict (raises SystemExit if no Claude rates)."""
    usd = {}
    for sku, terms in offer["terms"]["OnDemand"].items():
        for t in terms.values():
            for d in t["priceDimensions"].values():
                usd[sku] = d["pricePerUnit"].get("USD")
                if d.get("unit") != "1M tokens":
                    usd[sku] = None
    models = {}
    for sku, p in offer["products"].items():
        a = p["attributes"]
        svc = a.get("servicename", "")
        if not svc.startswith("Claude") or a.get("regionCode") != region or usd.get(sku) in (None, ""):
            continue
        ut = a.get("usagetype", "")
        # usagetype looks like "USE2-MP:USE2_input_tokens_standard-Units"; the USE1_ pattern is the
        # us-east-1 fast path, the second pattern matches any other region prefix (verified for us-west-2).
        m = re.search(r"USE1_(.+?)(_global)?_standard-Units$", ut) or re.search(r"_(.+?)(_global)?_standard-Units$", ut)
        if not m:
            continue
        key = DIMS.get(m.group(1))
        if not key:
            continue
        tier = "global" if m.group(2) else "standard"
        models.setdefault(slug(svc), {}).setdefault(tier, {})[key] = float(usd[sku])
    if not models:
        sys.exit("no Claude rates found in price list")
    return {
        "as_of": offer.get("publicationDate"),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "region": region, "provider": "bedrock", "source": URL,
        "unit": "USD per 1M tokens", "models": models,
    }

def main():
    region = sys.argv[1] if len(sys.argv) > 1 else "us-east-1"
    with urllib.request.urlopen(URL, timeout=60) as r:
        offer = json.load(r)
    json.dump(build_card(offer, region), sys.stdout, indent=1, sort_keys=True)

if __name__ == "__main__":
    main()
