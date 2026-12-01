"""SQLite + FTS5 indexer combining scraped ads, transcripts, Jev classifications, and swipe boards."""

import argparse
import json
import sqlite3
from pathlib import Path

from .config import ADS_JSONL_PATH, CLASSIFIED_PATH, DB_PATH, TRANSCRIPTS_PATH
from .scoring import compute_scores


def load_jsonl_map(path: Path) -> dict[str, dict]:
    out = {}
    if not path.exists():
        return out
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                if "error" not in rec:
                    out[rec["id"]] = rec
            except Exception:
                pass
    return out


def init_schema(conn: sqlite3.Connection, reset_ads: bool = False):
    if reset_ads:
        conn.execute("DROP TABLE IF EXISTS ads")
    conn.executescript(
        """
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;

        CREATE TABLE IF NOT EXISTS ads (
            id TEXT PRIMARY KEY,
            source_ad_id TEXT,
            brand_name TEXT,
            page_id TEXT,
            brand_url TEXT,
            category_id INTEGER,
            category_name TEXT,
            category_slug TEXT,
            media_type TEXT,
            headline TEXT,
            primary_text TEXT,
            cta_text TEXT,
            landing_url TEXT,
            video_url TEXT,
            poster_url TEXT,
            thumb_url TEXT,
            page_avatar_url TEXT,
            source_url TEXT,
            started_running_on TEXT,
            last_seen_at TEXT,
            created_at TEXT,
            is_active INTEGER,
            collation_count INTEGER,
            page_like_count INTEGER,
            publisher_platforms_json TEXT,
            tags_json TEXT,
            tags_text TEXT,

            has_transcript INTEGER DEFAULT 0,
            duration_s REAL,
            hook_first_5s TEXT,
            transcript TEXT,
            segments_json TEXT,

            is_classified INTEGER DEFAULT 0,
            jev_model TEXT,
            target_gender TEXT,
            target_gender_conf REAL,
            business_model TEXT,
            business_model_conf REAL,
            vertical TEXT,
            vertical_conf REAL,
            sub_niche TEXT,
            sub_niche_conf REAL,
            price_tier TEXT,
            price_tier_conf REAL,
            psych_angle TEXT,
            psych_angle_conf REAL,
            script_archetype TEXT,
            script_archetype_conf REAL,
            age_lifestage TEXT,
            age_lifestage_conf REAL,
            creative_format TEXT,
            creative_format_conf REAL,
            hook_type TEXT,
            hook_type_conf REAL,
            awareness_stage TEXT,
            awareness_stage_conf REAL,
            visual_style TEXT,
            visual_style_conf REAL,
            offer_type TEXT,
            offer_type_conf REAL,
            target_demographic TEXT,
            target_demographic_conf REAL,
            has_strong_hook REAL,
            has_social_proof REAL,
            has_urgency_or_scarcity REAL,
            has_text_overlay REAL,
            is_direct_response REAL,
            hook_strength REAL,
            overall_creative_quality REAL,
            jev_answers_json TEXT,
            jev_cost REAL,

            running_days INTEGER,
            longevity_score REAL,
            scaling_score REAL,
            market_score REAL,
            creative_score REAL,
            winner_score REAL,
            tier TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_ads_winner ON ads(winner_score DESC);
        CREATE INDEX IF NOT EXISTS idx_ads_market ON ads(market_score DESC);
        CREATE INDEX IF NOT EXISTS idx_ads_classified ON ads(is_classified, winner_score DESC);
        CREATE INDEX IF NOT EXISTS idx_ads_category ON ads(category_name);
        CREATE INDEX IF NOT EXISTS idx_ads_media ON ads(media_type);
        CREATE INDEX IF NOT EXISTS idx_ads_gender ON ads(target_gender);
        CREATE INDEX IF NOT EXISTS idx_ads_model ON ads(business_model);
        CREATE INDEX IF NOT EXISTS idx_ads_vertical ON ads(vertical);
        CREATE INDEX IF NOT EXISTS idx_ads_subniche ON ads(sub_niche);
        CREATE INDEX IF NOT EXISTS idx_ads_price ON ads(price_tier);
        CREATE INDEX IF NOT EXISTS idx_ads_psych ON ads(psych_angle);
        CREATE INDEX IF NOT EXISTS idx_ads_archetype ON ads(script_archetype);
        CREATE INDEX IF NOT EXISTS idx_ads_age ON ads(age_lifestage);
        CREATE INDEX IF NOT EXISTS idx_ads_format ON ads(creative_format);
        CREATE INDEX IF NOT EXISTS idx_ads_hook ON ads(hook_type);
        CREATE INDEX IF NOT EXISTS idx_ads_awareness ON ads(awareness_stage);
        CREATE INDEX IF NOT EXISTS idx_ads_offer ON ads(offer_type);
        CREATE INDEX IF NOT EXISTS idx_ads_demo ON ads(target_demographic);
        CREATE INDEX IF NOT EXISTS idx_ads_brand ON ads(page_id);
        CREATE INDEX IF NOT EXISTS idx_ads_variants ON ads(collation_count DESC);
        CREATE INDEX IF NOT EXISTS idx_ads_days ON ads(running_days DESC);

        CREATE TABLE IF NOT EXISTS boards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            description TEXT DEFAULT '',
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS board_items (
            board_id INTEGER NOT NULL,
            ad_id TEXT NOT NULL,
            note TEXT DEFAULT '',
            added_at TEXT DEFAULT (datetime('now')),
            PRIMARY KEY (board_id, ad_id),
            FOREIGN KEY (board_id) REFERENCES boards(id) ON DELETE CASCADE
        );

        INSERT OR IGNORE INTO boards (name, description) VALUES
            ('Winning Hooks', 'Scroll-stopping opening hooks to model'),
            ('UGC Inspiration', 'Top native creator & testimonial formats'),
            ('Static Winners', 'High-converting static offer & comparison creatives');
        """
    )


def rebuild_fts(conn: sqlite3.Connection):
    conn.executescript(
        """
        DROP TABLE IF EXISTS ads_fts;
        CREATE VIRTUAL TABLE ads_fts USING fts5(
            id UNINDEXED,
            brand_name,
            category_name,
            headline,
            primary_text,
            tags_text,
            hook_first_5s,
            transcript,
            tokenize='porter unicode61'
        );
        INSERT INTO ads_fts (id, brand_name, category_name, headline, primary_text, tags_text, hook_first_5s, transcript)
        SELECT id, COALESCE(brand_name,''), COALESCE(category_name,''), COALESCE(headline,''),
               COALESCE(primary_text,''), COALESCE(tags_text,''), COALESCE(hook_first_5s,''), COALESCE(transcript,'')
        FROM ads;
        """
    )


def upsert_single_ad(conn: sqlite3.Connection, ad: dict, tr: dict | None, cl: dict | None, update_fts: bool = True):
    scores = compute_scores(ad, cl)
    lb = (cl or {}).get("labels") or {}
    tags = ad.get("tags") or []
    tags_text = " ".join(tags)
    row = (
        ad["id"],
        ad.get("source_ad_id"),
        ad.get("brand_name"),
        ad.get("page_id"),
        ad.get("brand_url"),
        ad.get("category_id"),
        ad.get("category_name") or "Uncategorized",
        ad.get("category_slug") or "uncategorized",
        ad.get("media_type"),
        ad.get("headline"),
        ad.get("primary_text"),
        ad.get("cta_text"),
        ad.get("landing_url"),
        ad.get("video_url"),
        ad.get("poster_url"),
        ad.get("thumb_url"),
        ad.get("page_avatar_url"),
        ad.get("source_url"),
        ad.get("started_running_on"),
        ad.get("last_seen_at"),
        ad.get("created_at"),
        1 if ad.get("is_active") else 0,
        int(ad.get("collation_count") or 1),
        int(ad.get("page_like_count") or 0),
        json.dumps(ad.get("publisher_platforms") or []),
        json.dumps(tags),
        tags_text,
        1 if tr else 0,
        (tr or {}).get("duration_s"),
        (tr or {}).get("hook_first_5s"),
        (tr or {}).get("transcript"),
        json.dumps((tr or {}).get("segments") or []) if tr else None,
        1 if cl else 0,
        (cl or {}).get("model"),
        lb.get("target_gender"),
        lb.get("target_gender_conf"),
        lb.get("business_model"),
        lb.get("business_model_conf"),
        lb.get("vertical"),
        lb.get("vertical_conf"),
        lb.get("sub_niche"),
        lb.get("sub_niche_conf"),
        lb.get("price_tier"),
        lb.get("price_tier_conf"),
        lb.get("psych_angle"),
        lb.get("psych_angle_conf"),
        lb.get("script_archetype"),
        lb.get("script_archetype_conf"),
        lb.get("age_lifestage"),
        lb.get("age_lifestage_conf"),
        lb.get("creative_format"),
        lb.get("creative_format_conf"),
        lb.get("hook_type"),
        lb.get("hook_type_conf"),
        lb.get("awareness_stage"),
        lb.get("awareness_stage_conf"),
        lb.get("visual_style"),
        lb.get("visual_style_conf"),
        lb.get("offer_type"),
        lb.get("offer_type_conf"),
        lb.get("target_demographic"),
        lb.get("target_demographic_conf"),
        lb.get("has_strong_hook"),
        lb.get("has_social_proof"),
        lb.get("has_urgency_or_scarcity"),
        lb.get("has_text_overlay"),
        lb.get("is_direct_response"),
        lb.get("hook_strength"),
        lb.get("overall_creative_quality"),
        json.dumps((cl or {}).get("answers") or {}) if cl else None,
        ((cl or {}).get("usage") or {}).get("cost"),
        scores["running_days"],
        scores["longevity_score"],
        scores["scaling_score"],
        scores["market_score"],
        scores["creative_score"],
        scores["winner_score"],
        scores["tier"],
    )
    conn.execute(f"INSERT OR REPLACE INTO ads VALUES ({','.join(['?'] * len(row))})", row)
    if update_fts:
        conn.execute("DELETE FROM ads_fts WHERE id = ?", (ad["id"],))
        conn.execute(
            """
            INSERT INTO ads_fts (id, brand_name, category_name, headline, primary_text, tags_text, hook_first_5s, transcript)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ad["id"],
                ad.get("brand_name") or "",
                ad.get("category_name") or "Uncategorized",
                ad.get("headline") or "",
                ad.get("primary_text") or "",
                tags_text,
                (tr or {}).get("hook_first_5s") or "",
                (tr or {}).get("transcript") or "",
            ),
        )


def build_database(
    ads_path: Path = ADS_JSONL_PATH,
    transcripts_path: Path = TRANSCRIPTS_PATH,
    classified_path: Path = CLASSIFIED_PATH,
    db_path: Path = DB_PATH,
) -> dict:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    transcripts = load_jsonl_map(transcripts_path)
    classified = load_jsonl_map(classified_path)

    conn = sqlite3.connect(db_path)
    init_schema(conn, reset_ads=True)

    count = 0
    with conn:
        with ads_path.open("r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                ad = json.loads(line)
                ad_id = ad["id"]
                upsert_single_ad(conn, ad, transcripts.get(ad_id), classified.get(ad_id), update_fts=False)
                count += 1
        rebuild_fts(conn)

    tier_counts = dict(conn.execute("SELECT tier, COUNT(*) FROM ads GROUP BY tier").fetchall())
    cl_count = conn.execute("SELECT COUNT(*) FROM ads WHERE is_classified = 1").fetchone()[0]
    tr_count = conn.execute("SELECT COUNT(*) FROM ads WHERE has_transcript = 1").fetchone()[0]
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()

    stats = {"ads": count, "classified": cl_count, "transcribed": tr_count, "tiers": tier_counts}
    print(
        f"Built {db_path} ({db_path.stat().st_size / 1e6:.1f} MB): "
        f"ads={count:,} | classified={cl_count:,} | transcribed={tr_count:,} | tiers={tier_counts}",
        flush=True,
    )
    return stats


def add_parser(subparsers) -> argparse.ArgumentParser:
    p = subparsers.add_parser("build-db", help="Build or rebuild the SQLite FTS5 database")
    p.add_argument("--ads", type=Path, default=ADS_JSONL_PATH)
    p.add_argument("--transcripts", type=Path, default=TRANSCRIPTS_PATH)
    p.add_argument("--classified", type=Path, default=CLASSIFIED_PATH)
    p.add_argument("--db", type=Path, default=DB_PATH)
    p.set_defaults(func=lambda args: build_database(args.ads, args.transcripts, args.classified, args.db))
    return p
