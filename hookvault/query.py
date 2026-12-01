"""CLI query, stats, and export tool backed directly by HookVault's SQLite FTS5 database."""

import argparse
import csv
import json
import sqlite3
from collections import Counter
from pathlib import Path

from .config import DB_PATH
from .server import build_where_clause


def run_query(args):
    if not args.db.exists():
        raise FileNotFoundError(f"Database not found at {args.db}. Run `python3 -m hookvault build-db` first.")

    params = {
        "scope": "all" if args.all else "classified",
        "q": args.search or "",
        "category": args.category or "",
        "media_type": args.media_type or "",
        "target_gender": args.gender or "",
        "business_model": args.model or "",
        "vertical": args.vertical or "",
        "sub_niche": args.sub_niche or "",
        "creative_format": args.format or "",
        "hook_type": args.hook or "",
        "awareness_stage": args.awareness or "",
        "offer_type": args.offer or "",
        "min_quality": str(args.min_quality) if args.min_quality is not None else "",
        "min_hook": str(args.min_hook_score) if args.min_hook_score is not None else "",
    }
    joins, where_sql, sql_args = build_where_clause(params)
    sort_map = {
        "winner": "ads.winner_score DESC",
        "quality": "COALESCE(ads.overall_creative_quality, -1) DESC",
        "hook": "COALESCE(ads.hook_strength, -1) DESC",
        "running_days": "ads.running_days DESC",
        "variants": "ads.collation_count DESC",
    }
    order_by = sort_map[args.sort]

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    total = conn.execute(f"SELECT COUNT(*) FROM ads {joins} {where_sql}", sql_args).fetchone()[0]
    rows = conn.execute(
        f"SELECT ads.* FROM ads {joins} {where_sql} ORDER BY {order_by} LIMIT ?",
        sql_args + [args.limit if not args.export else 100000],
    ).fetchall()
    conn.close()

    print(f"Matched {total:,} ads")

    if args.stats and rows:
        for col in ["sub_niche", "target_gender", "business_model", "creative_format", "hook_type"]:
            c = Counter(r[col] for r in rows if r[col])
            print(f"  {col}: {dict(c.most_common(8))}")

    if args.export:
        cols = [
            "id", "brand_name", "vertical", "sub_niche", "target_gender", "business_model",
            "price_tier", "psych_angle", "script_archetype", "media_type", "winner_score", "tier",
            "running_days", "collation_count", "creative_format", "hook_type", "awareness_stage",
            "offer_type", "hook_strength", "overall_creative_quality", "hook_first_5s",
            "headline", "video_url", "thumb_url", "landing_url",
        ]
        if args.export.suffix == ".csv":
            with args.export.open("w", encoding="utf-8", newline="") as cf:
                w = csv.DictWriter(cf, fieldnames=cols)
                w.writeheader()
                for r in rows:
                    w.writerow({c: r[c] for c in cols})
        else:
            args.export.write_text(
                json.dumps([{c: r[c] for c in cols} for r in rows], indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        print(f"Exported {len(rows):,} rows to {args.export}")
        return

    for idx, r in enumerate(rows[: args.limit], 1):
        print(
            f"\n{idx}. [{r['tier']} {r['winner_score']}] [{r['media_type']}] {r['brand_name']} — "
            f"{r['sub_niche'] or r['category_name']} ({r['running_days']}d, {r['collation_count']}x)"
        )
        if r["is_classified"]:
            print(
                f"   gender={r['target_gender']} | model={r['business_model']} | "
                f"format={r['creative_format']} | hook={r['hook_type']} | "
                f"hook_score={r['hook_strength']}/3 | quality={r['overall_creative_quality']}/3"
            )
        if r["hook_first_5s"]:
            print(f"   5s hook: \"{r['hook_first_5s'][:180]}\"")
        elif r["headline"]:
            print(f"   headline: \"{r['headline'][:140]}\"")
        print(f"   media: {r['video_url']}")


def add_parser(subparsers) -> argparse.ArgumentParser:
    p = subparsers.add_parser("query", help="Search, rank, and export ads from the CLI")
    p.add_argument("--db", type=Path, default=DB_PATH)
    p.add_argument("--all", action="store_true", help="Include unclassified ads")
    p.add_argument("--search", "-q", default=None)
    p.add_argument("--gender", default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--vertical", default=None)
    p.add_argument("--sub-niche", default=None)
    p.add_argument("--category", default=None)
    p.add_argument("--media-type", choices=["video", "image"], default=None)
    p.add_argument("--format", default=None)
    p.add_argument("--hook", default=None)
    p.add_argument("--awareness", default=None)
    p.add_argument("--offer", default=None)
    p.add_argument("--min-quality", type=float, default=None)
    p.add_argument("--min-hook-score", type=float, default=None)
    p.add_argument("--sort", choices=["winner", "quality", "hook", "running_days", "variants"], default="winner")
    p.add_argument("--limit", type=int, default=15)
    p.add_argument("--stats", action="store_true")
    p.add_argument("--export", type=Path, default=None)
    p.set_defaults(func=run_query)
    return p
