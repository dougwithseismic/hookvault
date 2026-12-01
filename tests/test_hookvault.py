"""Unit tests for HookVault scoring, taxonomy, SQLite FTS5 indexing, and query filters."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from hookvault import db, scoring, server, taxonomy


class TestScoring(unittest.TestCase):
    def test_running_days_and_market_score(self):
        ad = {
            "started_running_on": "2026-06-01",
            "last_seen_at": "2026-12-01T00:00:00+00:00",
            "is_active": True,
            "collation_count": 12,
        }
        res = scoring.compute_scores(ad, None)
        self.assertEqual(res["running_days"], 183)
        self.assertGreater(res["market_score"], 75.0)
        self.assertIsNone(res["creative_score"])
        self.assertEqual(res["winner_score"], res["market_score"])
        self.assertIn(res["tier"], ("S", "A"))

    def test_composite_winner_score_with_jev(self):
        ad = {
            "started_running_on": "2026-01-01",
            "last_seen_at": "2026-12-01T00:00:00+00:00",
            "is_active": True,
            "collation_count": 20,
        }
        cl = {
            "labels": {
                "overall_creative_quality": 2.7,
                "hook_strength": 2.8,
                "is_direct_response": 0.98,
                "has_social_proof": 0.95,
            }
        }
        res = scoring.compute_scores(ad, cl)
        self.assertIsNotNone(res["creative_score"])
        self.assertGreater(res["creative_score"], 85.0)
        self.assertEqual(res["tier"], "S")

    def test_inactive_penalty(self):
        base = {"started_running_on": "2026-06-01", "last_seen_at": "2026-10-01", "collation_count": 1}
        active = scoring.compute_scores({**base, "is_active": True}, None)
        inactive = scoring.compute_scores({**base, "is_active": False}, None)
        self.assertGreater(active["longevity_score"], inactive["longevity_score"])


class TestTaxonomy(unittest.TestCase):
    def test_schema_structure(self):
        self.assertEqual(taxonomy.SCHEMA_VERSION, 3)
        self.assertEqual(len(taxonomy.TAXONOMY), 21)
        self.assertEqual(len(taxonomy.TAXONOMY["sub_niche"]["criteria"]), 34)
        for dim in taxonomy.CHOICE_DIMENSIONS:
            self.assertIn(dim, taxonomy.TAXONOMY)
            self.assertEqual(taxonomy.TAXONOMY[dim]["type"], "choice")

    def test_summarize_answers(self):
        sample = {
            "target_gender": {"type": "choice", "choice": "women", "confidence": 0.95},
            "has_social_proof": {"type": "noul", "noul": 0.88},
            "hook_strength": {"type": "score", "score": 2.4, "confidence": 0.8},
        }
        flat = taxonomy.summarize_answers(sample)
        self.assertEqual(flat["target_gender"], "women")
        self.assertEqual(flat["target_gender_conf"], 0.95)
        self.assertEqual(flat["has_social_proof"], 0.88)
        self.assertEqual(flat["hook_strength"], 2.4)


class TestDatabaseAndFTS(unittest.TestCase):
    def test_build_and_fts_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            ads_p = t / "ads.jsonl"
            tr_p = t / "transcripts.jsonl"
            cl_p = t / "classified.jsonl"
            db_p = t / "test.db"

            ads_p.write_text(
                json.dumps({
                    "id": "ad-1",
                    "source_ad_id": "12345",
                    "brand_name": "GlowLab",
                    "page_id": "p-1",
                    "category_name": "Beauty & Personal Care",
                    "media_type": "video",
                    "headline": "Fix Puffy Eyes Fast",
                    "primary_text": "Wake up refreshed.",
                    "started_running_on": "2026-08-01",
                    "last_seen_at": "2026-12-01",
                    "is_active": True,
                    "collation_count": 8,
                    "tags": ["ugc", "skincare"],
                }) + "\n",
                encoding="utf-8",
            )
            tr_p.write_text(
                json.dumps({
                    "id": "ad-1",
                    "duration_s": 32.0,
                    "hook_first_5s": "If you wake up with puffy under eyes, watch this.",
                    "transcript": "If you wake up with puffy under eyes, watch this lymphatic brush.",
                    "segments": [[0.0, 4.5, "If you wake up with puffy under eyes, watch this."]],
                }) + "\n",
                encoding="utf-8",
            )
            cl_p.write_text(
                json.dumps({
                    "id": "ad-1",
                    "schema_version": 3,
                    "model": "typesafe/jev-1.14",
                    "labels": {
                        "target_gender": "women",
                        "target_gender_conf": 0.96,
                        "sub_niche": "skincare_antiaging",
                        "sub_niche_conf": 0.99,
                        "hook_strength": 2.6,
                        "overall_creative_quality": 2.5,
                        "is_direct_response": 0.97,
                        "has_social_proof": 0.85,
                    },
                    "answers": {},
                    "usage": {"input_tokens": 1200, "cost": 0.00025},
                }) + "\n",
                encoding="utf-8",
            )

            stats = db.build_database(ads_p, tr_p, cl_p, db_p)
            self.assertEqual(stats["ads"], 1)
            self.assertEqual(stats["classified"], 1)
            self.assertEqual(stats["transcribed"], 1)

            conn = sqlite3.connect(db_p)
            joins, where_sql, args = server.build_where_clause({
                "scope": "classified",
                "q": "lymphatic brush",
                "target_gender": "women",
                "sub_niche": "skincare_antiaging",
            })
            rows = conn.execute(f"SELECT ads.id FROM ads {joins} {where_sql}", args).fetchall()
            conn.close()
            self.assertEqual(rows, [("ad-1",)])


if __name__ == "__main__":
    unittest.main()
