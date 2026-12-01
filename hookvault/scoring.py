"""Transparent, catalog-calibrated Winner Score (0-100) ranking engine."""

import datetime as dt
import math

# Catalog-calibrated ceilings derived from 46,498 WinningAds records
# (p99 running_days ≈ 673d, p99 collation_count ≈ 8, max ≈ 200).
DAYS_LOG_CEIL = math.log1p(450.0)
VARIANTS_LOG_CEIL = math.log1p(25.0)


def compute_running_days(ad: dict) -> int:
    """Compute how many days an ad ran between started_running_on and last_seen_at."""
    started = ad.get("started_running_on")
    if not started:
        return 0
    try:
        start = dt.date.fromisoformat(started[:10])
        last_str = (ad.get("last_seen_at") or "")[:10]
        end = dt.date.fromisoformat(last_str) if last_str else dt.date.today()
        return max(0, (end - start).days)
    except ValueError:
        return 0


def compute_scores(ad: dict, classification: dict | None) -> dict:
    """
    Compute composite Winner Score (0-100) and interpretable sub-scores:
      - longevity_score (0-100): log-scaled running_days, -15% penalty if inactive
      - scaling_score   (0-100): log-scaled active creative variant count (collation_count)
      - market_score    (0-100): 55% longevity + 45% scaling
      - creative_score  (0-100): Jev 1.14 craft (45% quality + 35% hook + 10% DR + 10% proof)
      - winner_score    (0-100): 55% market_score + 45% creative_score (or market_score if unclassified)
      - tier            (S/A/B/C): S >= 78, A >= 65, B >= 50, C < 50
    """
    days = compute_running_days(ad)
    variants = max(1, int(ad.get("collation_count") or 1))
    is_active = bool(ad.get("is_active"))

    longevity = min(100.0, (math.log1p(days) / DAYS_LOG_CEIL) * 100.0)
    if not is_active:
        longevity *= 0.85

    if variants <= 1:
        scaling = 18.0
    else:
        scaling = min(100.0, 18.0 + (math.log1p(variants - 1) / VARIANTS_LOG_CEIL) * 82.0)

    market_score = round(0.55 * longevity + 0.45 * scaling, 1)

    creative_score = None
    if classification and classification.get("labels"):
        lb = classification["labels"]
        qual = float(lb.get("overall_creative_quality") or 0.0) / 3.0 * 100.0
        hook = float(lb.get("hook_strength") or 0.0) / 3.0 * 100.0
        dr = float(lb.get("is_direct_response") or 0.0) * 100.0
        sp = float(lb.get("has_social_proof") or 0.0) * 100.0
        creative_score = round(0.45 * qual + 0.35 * hook + 0.10 * dr + 0.10 * sp, 1)
        winner_score = round(0.55 * market_score + 0.45 * creative_score, 1)
    else:
        winner_score = market_score

    if winner_score >= 78:
        tier = "S"
    elif winner_score >= 65:
        tier = "A"
    elif winner_score >= 50:
        tier = "B"
    else:
        tier = "C"

    return {
        "running_days": days,
        "longevity_score": round(longevity, 1),
        "scaling_score": round(scaling, 1),
        "market_score": market_score,
        "creative_score": creative_score,
        "winner_score": winner_score,
        "tier": tier,
    }
