"""
HookVault local HTTP API and Creative Intelligence Studio web server.

Zero external dependencies (Python stdlib + SQLite FTS5).
"""

import argparse
import csv
import io
import json
import sqlite3
import subprocess
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import classifier, db, transcriber
from .config import (
    CLASSIFIED_PATH,
    DB_PATH,
    DEFAULT_JEV_MODEL,
    STATIC_DIR,
    TRANSCRIPTS_PATH,
    get_default_whisper_model,
    get_openrouter_api_key,
)
from .taxonomy import CHOICE_DIMENSIONS

ANALYZE_LOCK = threading.Lock()
DB_WRITE_LOCK = threading.Lock()


def get_db(db_path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def row_to_card(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["tags"] = json.loads(d.pop("tags_json") or "[]")
    d["publisher_platforms"] = json.loads(d.pop("publisher_platforms_json") or "[]")
    d.pop("jev_answers_json", None)
    d.pop("segments_json", None)
    d.pop("tags_text", None)
    d["is_active"] = bool(d["is_active"])
    d["has_transcript"] = bool(d["has_transcript"])
    d["is_classified"] = bool(d["is_classified"])
    return d


def row_to_detail(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["tags"] = json.loads(d.pop("tags_json") or "[]")
    d["publisher_platforms"] = json.loads(d.pop("publisher_platforms_json") or "[]")
    d["segments"] = json.loads(d.pop("segments_json") or "[]") if d.get("segments_json") else []
    d["jev_answers"] = json.loads(d.pop("jev_answers_json") or "{}") if d.get("jev_answers_json") else {}
    d.pop("tags_text", None)
    d["is_active"] = bool(d["is_active"])
    d["has_transcript"] = bool(d["has_transcript"])
    d["is_classified"] = bool(d["is_classified"])
    return d


def sanitize_fts_query(raw: str) -> str:
    tokens = []
    for tok in raw.strip().split():
        clean = "".join(ch for ch in tok if ch.isalnum() or ch in ("_", "-"))
        if clean:
            tokens.append(f'"{clean}"*')
    return " AND ".join(tokens)


def build_where_clause(params: dict):
    clauses = []
    args = []
    joins = ""

    q = (params.get("q") or "").strip()
    if q:
        fts_q = sanitize_fts_query(q)
        if fts_q:
            joins = "JOIN ads_fts ON ads.id = ads_fts.id"
            clauses.append("ads_fts MATCH ?")
            args.append(fts_q)

    scope = params.get("scope", "classified")
    if scope == "classified":
        clauses.append("ads.is_classified = 1")
    elif scope == "transcribed":
        clauses.append("ads.has_transcript = 1")

    board_id = params.get("board_id")
    if board_id:
        joins += " JOIN board_items bi ON ads.id = bi.ad_id"
        clauses.append("bi.board_id = ?")
        args.append(int(board_id))

    exact_filters = [
        ("category", "ads.category_name"),
        ("media_type", "ads.media_type"),
        ("target_gender", "ads.target_gender"),
        ("business_model", "ads.business_model"),
        ("vertical", "ads.vertical"),
        ("sub_niche", "ads.sub_niche"),
        ("price_tier", "ads.price_tier"),
        ("psych_angle", "ads.psych_angle"),
        ("script_archetype", "ads.script_archetype"),
        ("age_lifestage", "ads.age_lifestage"),
        ("creative_format", "ads.creative_format"),
        ("hook_type", "ads.hook_type"),
        ("awareness_stage", "ads.awareness_stage"),
        ("visual_style", "ads.visual_style"),
        ("offer_type", "ads.offer_type"),
        ("target_demographic", "ads.target_demographic"),
        ("tier", "ads.tier"),
        ("page_id", "ads.page_id"),
    ]
    for param_key, col in exact_filters:
        val = (params.get(param_key) or "").strip()
        if val and val != "all":
            clauses.append(f"{col} = ?")
            args.append(val)

    numeric_mins = [
        ("min_winner", "ads.winner_score"),
        ("min_hook", "ads.hook_strength"),
        ("min_quality", "ads.overall_creative_quality"),
        ("min_days", "ads.running_days"),
        ("min_variants", "ads.collation_count"),
    ]
    for param_key, col in numeric_mins:
        val = (params.get(param_key) or "").strip()
        if val:
            try:
                clauses.append(f"{col} >= ?")
                args.append(float(val))
            except ValueError:
                pass

    if params.get("active_only") == "1":
        clauses.append("ads.is_active = 1")

    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return joins, where_sql, args


def analyze_ad_live(ad_id: str, db_path: Path = DB_PATH) -> dict:
    """On-demand streaming Whisper transcription + Jev 1.14 multimodal classification."""
    with get_db(db_path) as conn:
        row = conn.execute("SELECT * FROM ads WHERE id = ?", (ad_id,)).fetchone()
        if not row:
            raise KeyError("Ad not found")
        ad = row_to_detail(row)

    tr_rec = None
    if ad["has_transcript"]:
        tr_rec = {
            "id": ad["id"],
            "duration_s": ad["duration_s"],
            "hook_first_5s": ad["hook_first_5s"],
            "transcript": ad["transcript"],
            "segments": ad["segments"],
        }
    elif ad["media_type"] == "video" and ad.get("video_url"):
        whisper_model = get_default_whisper_model()
        if Path(whisper_model).exists():
            try:
                wav_bytes = transcriber.extract_wav_bytes(ad["video_url"], timeout=60)
                dur = transcriber.wav_duration_seconds(wav_bytes)
                with tempfile.TemporaryDirectory() as tmpdir:
                    wav_path = Path(tmpdir) / "audio.wav"
                    out_prefix = Path(tmpdir) / "out"
                    wav_path.write_bytes(wav_bytes)
                    subprocess.run(
                        ["whisper-cli", "-m", whisper_model, "-f", str(wav_path), "-oj", "-of", str(out_prefix), "-np"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=True,
                        timeout=120,
                    )
                    wjson = json.loads(Path(f"{out_prefix}.json").read_text(encoding="utf-8"))
                compact_segs, hook_parts = [], []
                for item in wjson.get("transcription") or []:
                    offs = item.get("offsets") or {}
                    st = round(float(offs.get("from", 0)) / 1000.0, 2)
                    en = round(float(offs.get("to", 0)) / 1000.0, 2)
                    txt = (item.get("text") or "").strip()
                    if not txt:
                        continue
                    compact_segs.append([st, en, txt])
                    if st < 5.5:
                        hook_parts.append(txt)
                full_text = " ".join(s[2] for s in compact_segs).strip()
                tr_rec = {
                    "id": ad["id"],
                    "source_ad_id": ad.get("source_ad_id"),
                    "brand_name": ad.get("brand_name"),
                    "duration_s": dur,
                    "hook_first_5s": " ".join(hook_parts).strip(),
                    "transcript": full_text,
                    "has_speech": len(full_text) >= 15,
                    "segments": compact_segs,
                    "model": Path(whisper_model).name,
                }
                with DB_WRITE_LOCK:
                    TRANSCRIPTS_PATH.parent.mkdir(parents=True, exist_ok=True)
                    with TRANSCRIPTS_PATH.open("a", encoding="utf-8") as tf:
                        tf.write(json.dumps(tr_rec, ensure_ascii=False) + "\n")
            except Exception:
                tr_rec = None

    api_key = get_openrouter_api_key()
    cl_rec = classifier.classify_ad_payload(ad, tr_rec, api_key=api_key, model=DEFAULT_JEV_MODEL, with_image=True)

    with DB_WRITE_LOCK:
        CLASSIFIED_PATH.parent.mkdir(parents=True, exist_ok=True)
        with CLASSIFIED_PATH.open("a", encoding="utf-8") as cf:
            cf.write(json.dumps(cl_rec, ensure_ascii=False) + "\n")
        with get_db(db_path) as conn:
            db.upsert_single_ad(conn, ad, tr_rec, cl_rec, update_fts=True)
            conn.commit()
            updated = conn.execute("SELECT * FROM ads WHERE id = ?", (ad_id,)).fetchone()
            return row_to_detail(updated)


def make_handler(db_path: Path = DB_PATH):
    class HookVaultHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            if args and str(args[1]).startswith(("4", "5")):
                super().log_message(fmt, *args)

        def send_json(self, obj, status=200):
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def send_text(self, text: str, content_type="text/plain; charset=utf-8", filename=None):
            raw = text.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(raw)

        def read_json_body(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8"))

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            params = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}

            try:
                if path in ("/", "/index.html"):
                    html = (STATIC_DIR / "index.html").read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(html)))
                    self.end_headers()
                    self.wfile.write(html)
                    return

                if path == "/api/meta":
                    with get_db(db_path) as conn:
                        totals = conn.execute(
                            """
                            SELECT
                                COUNT(*) as total_ads,
                                COALESCE(SUM(is_classified), 0) as classified_ads,
                                COALESCE(SUM(has_transcript), 0) as transcribed_ads,
                                COUNT(DISTINCT page_id) as unique_brands,
                                SUM(CASE WHEN media_type='video' THEN 1 ELSE 0 END) as video_ads,
                                SUM(CASE WHEN media_type='image' THEN 1 ELSE 0 END) as image_ads,
                                ROUND(SUM(COALESCE(jev_cost, 0)), 4) as total_jev_cost
                            FROM ads
                            """
                        ).fetchone()
                        categories = [
                            {"name": r[0], "count": r[1], "classified": r[2]}
                            for r in conn.execute(
                                "SELECT category_name, COUNT(*), SUM(is_classified) FROM ads GROUP BY category_name ORDER BY COUNT(*) DESC"
                            ).fetchall()
                        ]
                        taxonomy_options = {
                            col: [
                                {"value": r[0], "count": r[1]}
                                for r in conn.execute(
                                    f"SELECT {col}, COUNT(*) FROM ads WHERE {col} IS NOT NULL GROUP BY {col} ORDER BY COUNT(*) DESC"
                                ).fetchall()
                            ]
                            for col in CHOICE_DIMENSIONS
                        }
                    self.send_json({
                        "totals": dict(totals),
                        "categories": categories,
                        "taxonomy": taxonomy_options,
                        "scoring_formula": {
                            "winner_score": "55% Market Proof + 45% Jev Creative Craft",
                            "market_proof": "55% Longevity (log running days, active-weighted) + 45% Scaling (log active variants)",
                            "creative_craft": "45% Creative Quality + 35% Hook Strength + 10% Direct Response + 10% Social Proof",
                        },
                    })
                    return

                if path == "/api/ads":
                    joins, where_sql, args = build_where_clause(params)
                    sort_map = {
                        "winner_score": "ads.winner_score DESC, ads.collation_count DESC",
                        "creative_score": "COALESCE(ads.creative_score, -1) DESC, ads.winner_score DESC",
                        "hook_strength": "COALESCE(ads.hook_strength, -1) DESC, ads.winner_score DESC",
                        "market_score": "ads.market_score DESC, ads.collation_count DESC",
                        "variants": "ads.collation_count DESC, ads.running_days DESC",
                        "running_days": "ads.running_days DESC, ads.collation_count DESC",
                        "newest": "ads.started_running_on DESC, ads.winner_score DESC",
                    }
                    order_by = sort_map.get(params.get("sort", "winner_score"), sort_map["winner_score"])
                    limit = min(max(int(params.get("limit", "36")), 1), 100)
                    offset = max(int(params.get("offset", "0")), 0)

                    with get_db(db_path) as conn:
                        total = conn.execute(f"SELECT COUNT(*) FROM ads {joins} {where_sql}", args).fetchone()[0]
                        rows = conn.execute(
                            f"SELECT ads.* FROM ads {joins} {where_sql} ORDER BY {order_by} LIMIT ? OFFSET ?",
                            args + [limit, offset],
                        ).fetchall()
                        saved_map = {
                            r[0]: [int(x) for x in r[1].split(",")]
                            for r in conn.execute("SELECT ad_id, GROUP_CONCAT(board_id) FROM board_items GROUP BY ad_id").fetchall()
                        }

                    items = []
                    for r in rows:
                        card = row_to_card(r)
                        card["board_ids"] = saved_map.get(card["id"], [])
                        items.append(card)

                    self.send_json({"total": total, "limit": limit, "offset": offset, "items": items})
                    return

                if path.startswith("/api/ads/") and path.count("/") == 3:
                    ad_id = path.split("/")[-1]
                    with get_db(db_path) as conn:
                        row = conn.execute("SELECT * FROM ads WHERE id = ?", (ad_id,)).fetchone()
                        if not row:
                            self.send_json({"error": "Not found"}, 404)
                            return
                        detail = row_to_detail(row)
                        boards = conn.execute(
                            """
                            SELECT b.id, b.name, bi.note, bi.added_at
                            FROM board_items bi JOIN boards b ON b.id = bi.board_id
                            WHERE bi.ad_id = ?
                            """,
                            (ad_id,),
                        ).fetchall()
                        detail["boards"] = [dict(b) for b in boards]
                        siblings = conn.execute(
                            """
                            SELECT id, media_type, thumb_url, headline, winner_score, tier, running_days, collation_count, is_classified
                            FROM ads WHERE page_id = ? AND id != ?
                            ORDER BY winner_score DESC LIMIT 4
                            """,
                            (detail["page_id"], ad_id),
                        ).fetchall()
                        detail["brand_other_ads"] = [dict(s) for s in siblings]
                    self.send_json(detail)
                    return

                if path == "/api/analytics":
                    joins, where_sql, args = build_where_clause(params)
                    with get_db(db_path) as conn:
                        def agg_dim(col):
                            rows = conn.execute(
                                f"""
                                SELECT ads.{col} as label,
                                       COUNT(*) as count,
                                       ROUND(AVG(ads.winner_score), 1) as avg_winner,
                                       ROUND(AVG(ads.hook_strength), 2) as avg_hook,
                                       ROUND(AVG(ads.overall_creative_quality), 2) as avg_quality,
                                       ROUND(AVG(ads.running_days), 0) as avg_days
                                FROM ads {joins} {where_sql}
                                {'AND' if where_sql else 'WHERE'} ads.{col} IS NOT NULL
                                GROUP BY ads.{col}
                                ORDER BY count DESC
                                """,
                                args,
                            ).fetchall()
                            return [dict(r) for r in rows]

                        top_brands = conn.execute(
                            f"""
                            SELECT ads.brand_name, ads.page_id, ads.page_avatar_url, ads.category_name,
                                   COUNT(*) as ad_count,
                                   SUM(ads.collation_count) as total_variants,
                                   ROUND(AVG(ads.winner_score), 1) as avg_winner,
                                   MAX(ads.winner_score) as max_winner,
                                   ROUND(AVG(ads.running_days), 0) as avg_days
                            FROM ads {joins} {where_sql}
                            GROUP BY ads.page_id
                            ORDER BY total_variants DESC, avg_winner DESC
                            LIMIT 15
                            """,
                            args,
                        ).fetchall()

                        matrix = conn.execute(
                            f"""
                            SELECT ads.creative_format, ads.hook_type, COUNT(*) as count,
                                   ROUND(AVG(ads.winner_score), 1) as avg_winner,
                                   ROUND(AVG(ads.hook_strength), 2) as avg_hook
                            FROM ads {joins} {where_sql}
                            {'AND' if where_sql else 'WHERE'} ads.creative_format IS NOT NULL AND ads.hook_type IS NOT NULL
                            GROUP BY ads.creative_format, ads.hook_type
                            HAVING COUNT(*) >= 2
                            ORDER BY avg_winner DESC
                            LIMIT 20
                            """,
                            args,
                        ).fetchall()

                        tiers = dict(
                            conn.execute(
                                f"SELECT ads.tier, COUNT(*) FROM ads {joins} {where_sql} GROUP BY ads.tier",
                                args,
                            ).fetchall()
                        )

                    self.send_json({
                        "tiers": tiers,
                        "by_gender": agg_dim("target_gender"),
                        "by_model": agg_dim("business_model"),
                        "by_vertical": agg_dim("vertical"),
                        "by_sub_niche": agg_dim("sub_niche"),
                        "by_price_tier": agg_dim("price_tier"),
                        "by_psych_angle": agg_dim("psych_angle"),
                        "by_script_archetype": agg_dim("script_archetype"),
                        "by_age": agg_dim("age_lifestage"),
                        "by_format": agg_dim("creative_format"),
                        "by_hook": agg_dim("hook_type"),
                        "by_awareness": agg_dim("awareness_stage"),
                        "by_offer": agg_dim("offer_type"),
                        "by_visual": agg_dim("visual_style"),
                        "by_demo": agg_dim("target_demographic"),
                        "top_brands": [dict(r) for r in top_brands],
                        "winning_combos": [dict(r) for r in matrix],
                    })
                    return

                if path == "/api/boards":
                    with get_db(db_path) as conn:
                        rows = conn.execute(
                            """
                            SELECT b.id, b.name, b.description, b.created_at, COUNT(bi.ad_id) as item_count
                            FROM boards b LEFT JOIN board_items bi ON b.id = bi.board_id
                            GROUP BY b.id ORDER BY b.id ASC
                            """
                        ).fetchall()
                    self.send_json({"boards": [dict(r) for r in rows]})
                    return

                if path.startswith("/api/boards/") and path.endswith("/export"):
                    board_id = int(path.split("/")[3])
                    fmt = params.get("format", "md")
                    with get_db(db_path) as conn:
                        board = conn.execute("SELECT * FROM boards WHERE id = ?", (board_id,)).fetchone()
                        if not board:
                            self.send_json({"error": "Board not found"}, 404)
                            return
                        items = conn.execute(
                            """
                            SELECT ads.*, bi.note, bi.added_at
                            FROM board_items bi JOIN ads ON ads.id = bi.ad_id
                            WHERE bi.board_id = ?
                            ORDER BY ads.winner_score DESC
                            """,
                            (board_id,),
                        ).fetchall()
                    slug = "".join(c if c.isalnum() else "-" for c in board["name"].lower()).strip("-") or "board"
                    if fmt == "csv":
                        buf = io.StringIO()
                        cols = [
                            "brand_name", "vertical", "sub_niche", "target_gender", "business_model", "price_tier",
                            "media_type", "winner_score", "tier", "running_days", "collation_count",
                            "creative_format", "hook_type", "awareness_stage", "offer_type",
                            "hook_strength", "overall_creative_quality", "hook_first_5s",
                            "headline", "video_url", "landing_url", "note",
                        ]
                        w = csv.DictWriter(buf, fieldnames=cols)
                        w.writeheader()
                        for r in items:
                            w.writerow({c: r[c] for c in cols})
                        self.send_text(buf.getvalue(), "text/csv; charset=utf-8", f"{slug}.csv")
                    else:
                        lines = [
                            f"# Creative Swipe Brief: {board['name']}",
                            f"*Generated by HookVault · {len(items)} saved ads*\n",
                        ]
                        if board["description"]:
                            lines.append(f"> {board['description']}\n")
                        for idx, r in enumerate(items, 1):
                            lines.append(f"## {idx}. {r['brand_name']} — {r['sub_niche'] or r['category_name']} (Winner Score: {r['winner_score']}/100, Tier {r['tier']})")
                            lines.append(f"- **Market Proof:** {r['running_days']} days running · {r['collation_count']} active variants · {'Active' if r['is_active'] else 'Inactive'}")
                            if r["is_classified"]:
                                lines.append(
                                    f"- **Jev Creative DNA:** Format `{r['creative_format']}` · Hook `{r['hook_type']}` · "
                                    f"Angle `{r['psych_angle']}` · Playbook `{r['script_archetype']}` · "
                                    f"Gender `{r['target_gender']}` · Hook Score `{r['hook_strength']}/3` · Quality `{r['overall_creative_quality']}/3`"
                                )
                            if r["hook_first_5s"]:
                                lines.append(f"- **Opening 5s Hook:** \"{r['hook_first_5s']}\"")
                            if r["headline"]:
                                lines.append(f"- **Headline:** {r['headline']}")
                            if r["note"]:
                                lines.append(f"- **Strategist Note:** {r['note']}")
                            lines.append(f"- **Creative URL:** {r['video_url']}")
                            if r["landing_url"]:
                                lines.append(f"- **Landing Page:** {r['landing_url']}")
                            if r["transcript"]:
                                lines.append(f"\n<details><summary>Full Transcript</summary>\n\n{r['transcript']}\n</details>\n")
                            lines.append("")
                        self.send_text("\n".join(lines), "text/markdown; charset=utf-8", f"{slug}-brief.md")
                    return

                self.send_json({"error": "Not found"}, 404)
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = self.read_json_body()

                if path.startswith("/api/ads/") and path.endswith("/analyze"):
                    ad_id = path.split("/")[3]
                    with ANALYZE_LOCK:
                        detail = analyze_ad_live(ad_id, db_path=db_path)
                    self.send_json(detail)
                    return

                if path == "/api/boards":
                    name = (body.get("name") or "").strip()
                    desc = (body.get("description") or "").strip()
                    if not name:
                        self.send_json({"error": "Board name required"}, 400)
                        return
                    with DB_WRITE_LOCK, get_db(db_path) as conn:
                        cur = conn.execute("INSERT INTO boards (name, description) VALUES (?, ?)", (name, desc))
                        conn.commit()
                        board = dict(conn.execute("SELECT * FROM boards WHERE id = ?", (cur.lastrowid,)).fetchone())
                    self.send_json(board, 201)
                    return

                if path.startswith("/api/boards/") and path.endswith("/items"):
                    board_id = int(path.split("/")[3])
                    ad_id = body.get("ad_id")
                    note = (body.get("note") or "").strip()
                    if not ad_id:
                        self.send_json({"error": "ad_id required"}, 400)
                        return
                    with DB_WRITE_LOCK, get_db(db_path) as conn:
                        conn.execute(
                            "INSERT INTO board_items (board_id, ad_id, note) VALUES (?, ?, ?) "
                            "ON CONFLICT(board_id, ad_id) DO UPDATE SET note = excluded.note",
                            (board_id, ad_id, note),
                        )
                        conn.commit()
                    self.send_json({"ok": True, "board_id": board_id, "ad_id": ad_id, "note": note})
                    return

                self.send_json({"error": "Not found"}, 404)
            except sqlite3.IntegrityError as exc:
                self.send_json({"error": str(exc)}, 409)
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)

        def do_DELETE(self):
            parsed = urllib.parse.urlparse(self.path)
            parts = [p for p in parsed.path.split("/") if p]
            try:
                if len(parts) == 5 and parts[0] == "api" and parts[1] == "boards" and parts[3] == "items":
                    board_id = int(parts[2])
                    ad_id = parts[4]
                    with DB_WRITE_LOCK, get_db(db_path) as conn:
                        conn.execute("DELETE FROM board_items WHERE board_id = ? AND ad_id = ?", (board_id, ad_id))
                        conn.commit()
                    self.send_json({"ok": True})
                    return
                self.send_json({"error": "Not found"}, 404)
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)

    return HookVaultHandler


def run_server(host: str = "127.0.0.1", port: int = 8765, db_path: Path = DB_PATH):
    if not db_path.exists():
        print(f"{db_path} not found — building from data/...", flush=True)
        db.build_database(db_path=db_path)

    server = ThreadingHTTPServer((host, port), make_handler(db_path))
    print(f"HookVault running at http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def add_parser(subparsers) -> argparse.ArgumentParser:
    p = subparsers.add_parser("serve", help="Launch the HookVault Creative Intelligence Studio web app")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--db", type=Path, default=DB_PATH)
    p.set_defaults(func=lambda args: run_server(args.host, args.port, args.db))
    return p
