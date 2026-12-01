"""Keyset-paginated public catalog scraper for WinningAds.tv."""

import argparse
import csv
import gzip
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from .config import (
    ADS_CSV_PATH,
    ADS_JSON_PATH,
    ADS_JSONL_PATH,
    CATEGORIES_PATH,
    DATA_DIR,
    SUMMARY_PATH,
    USER_AGENT,
    get_env,
)

SITE_URL = "https://winningads.tv"
PAGE_SIZE = 1000

AD_COLUMNS = [
    "id",
    "source",
    "source_ad_id",
    "brand_name",
    "page_id",
    "category_id",
    "headline",
    "primary_text",
    "cta_text",
    "landing_url",
    "video_url",
    "poster_url",
    "thumb_url",
    "started_running_on",
    "last_seen_at",
    "is_active",
    "collation_count",
    "collation_id",
    "publisher_platforms",
    "source_url",
    "status",
    "media_stored",
    "created_at",
    "page_categories",
    "page_like_count",
    "media_type",
    "page_avatar_url",
    "tags",
    "media_width",
    "media_height",
    "tagged_full",
]


def discover_public_config() -> tuple[str, str]:
    """Resolve the public PostgREST base URL and publishable key from env or the public site bundle."""
    env_url = get_env("WINNINGADS_API_BASE")
    env_key = get_env("WINNINGADS_PUBLISHABLE_KEY")
    if env_url and env_key:
        return env_url.rstrip("/"), env_key

    req = urllib.request.Request(f"{SITE_URL}/explore", headers={"User-Agent": USER_AGENT})
    html = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
    chunks = sorted(set(re.findall(r"/_next/static/[^\"]+\.js", html)))
    pattern = re.compile(r'"(https://[a-z0-9]+\.supabase\.co)"\s*,\s*"(sb_publishable_[A-Za-z0-9_\-]+)"')

    for chunk in chunks:
        c_req = urllib.request.Request(f"{SITE_URL}{chunk}", headers={"User-Agent": USER_AGENT})
        js = urllib.request.urlopen(c_req, timeout=20).read().decode("utf-8", "ignore")
        match = pattern.search(js)
        if match:
            return f"{match.group(1)}/rest/v1", match.group(2)

    raise RuntimeError(
        "Could not auto-discover public API config from winningads.tv. "
        "Set WINNINGADS_API_BASE and WINNINGADS_PUBLISHABLE_KEY in your environment."
    )


def fetch_json(url: str, api_key: str, extra_headers: dict | None = None, retries: int = 5):
    headers = {
        "apikey": api_key,
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "User-Agent": USER_AGENT,
    }
    if extra_headers:
        headers.update(extra_headers)

    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode("utf-8")), dict(resp.headers)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
            if attempt == retries:
                raise
            wait = min(2 ** attempt, 15)
            print(f"  [retry {attempt}/{retries}] {exc} — sleeping {wait}s", file=sys.stderr, flush=True)
            time.sleep(wait)


def fetch_total_count(api_base: str, api_key: str) -> int:
    url = f"{api_base}/ads?status=eq.published&select=id&limit=1"
    _, headers = fetch_json(url, api_key, extra_headers={"Prefer": "count=exact"})
    content_range = headers.get("Content-Range") or headers.get("content-range") or ""
    if "/" in content_range:
        return int(content_range.split("/")[-1])
    return 0


def run_scrape(out_dir: Path = DATA_DIR, write_csv: bool = True, write_json: bool = False) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    api_base, api_key = discover_public_config()

    print("Fetching categories...", flush=True)
    categories, _ = fetch_json(f"{api_base}/categories?select=*&order=sort_order.asc", api_key)
    cat_by_id = {c["id"]: c for c in categories}
    (out_dir / CATEGORIES_PATH.name).write_text(
        json.dumps(categories, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    expected_total = fetch_total_count(api_base, api_key)
    print(f"Expected published ads: {expected_total:,}", flush=True)

    select_param = ",".join(AD_COLUMNS)
    ads: list[dict] = []
    seen_ids: set[str] = set()
    last_id: str | None = None
    page = 0
    t0 = time.time()

    jsonl_path = out_dir / ADS_JSONL_PATH.name
    with jsonl_path.open("w", encoding="utf-8") as jf:
        while True:
            page += 1
            params = {
                "status": "eq.published",
                "select": select_param,
                "order": "id.asc",
                "limit": str(PAGE_SIZE),
            }
            if last_id is not None:
                params["id"] = f"gt.{last_id}"
            url = f"{api_base}/ads?{urllib.parse.urlencode(params)}"
            batch, _ = fetch_json(url, api_key)
            if not batch:
                break

            for row in batch:
                ad_id = row["id"]
                if ad_id in seen_ids:
                    continue
                seen_ids.add(ad_id)
                cat = cat_by_id.get(row.get("category_id"))
                row["category_name"] = cat["name"] if cat else None
                row["category_slug"] = cat["slug"] if cat else None
                row["brand_url"] = f"{SITE_URL}/brand/{row['page_id']}" if row.get("page_id") else None
                ads.append(row)
                jf.write(json.dumps(row, ensure_ascii=False) + "\n")

            last_id = batch[-1]["id"]
            if page % 10 == 0 or len(batch) < PAGE_SIZE:
                print(f"  Page {page}: {len(ads):,}/{expected_total:,} ads ({time.time() - t0:.1f}s)", flush=True)
            if len(batch) < PAGE_SIZE:
                break
            time.sleep(0.05)

    files = {"ads.jsonl": os.path.getsize(jsonl_path)}
    if write_json:
        json_path = out_dir / ADS_JSON_PATH.name
        json_path.write_text(json.dumps(ads, ensure_ascii=False), encoding="utf-8")
        files["ads.json"] = os.path.getsize(json_path)

    if write_csv:
        csv_columns = AD_COLUMNS + ["category_name", "category_slug", "brand_url"]
        csv_path = out_dir / ADS_CSV_PATH.name
        with csv_path.open("w", encoding="utf-8", newline="") as cf:
            writer = csv.DictWriter(cf, fieldnames=csv_columns, extrasaction="ignore")
            writer.writeheader()
            for row in ads:
                writer.writerow({
                    col: (" | ".join(str(x) for x in row.get(col)) if isinstance(row.get(col), list) else row.get(col))
                    for col in csv_columns
                })
        files["ads.csv"] = os.path.getsize(csv_path)

    summary = {
        "scraped_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "expected_total": expected_total,
        "scraped_total": len(ads),
        "unique_brands": len({a["page_id"] for a in ads if a.get("page_id")}),
        "media_types": dict(Counter(a.get("media_type") for a in ads)),
        "categories": dict(Counter(a.get("category_name") or "Uncategorized" for a in ads).most_common()),
        "elapsed_seconds": round(time.time() - t0, 2),
        "files": files,
    }
    (out_dir / SUMMARY_PATH.name).write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\nScrape complete!", json.dumps(summary, indent=2), flush=True)
    return summary


def add_parser(subparsers) -> argparse.ArgumentParser:
    p = subparsers.add_parser("scrape", help="Scrape all publicly published ads from WinningAds.tv")
    p.add_argument("--out-dir", type=Path, default=DATA_DIR, help="Output data directory")
    p.add_argument("--no-csv", action="store_true", help="Skip writing ads.csv")
    p.add_argument("--with-json", action="store_true", help="Also write ads.json array")
    p.set_defaults(func=lambda args: run_scrape(args.out_dir, write_csv=not args.no_csv, write_json=args.with_json))
    return p
