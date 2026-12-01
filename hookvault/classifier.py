"""
Resumable multimodal TypeSafe Jev 1.14 ad classifier via OpenRouter System One API.
"""

import argparse
import base64
import concurrent.futures
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .config import (
    ADS_JSONL_PATH,
    CLASSIFIED_PATH,
    DEFAULT_JEV_MODEL,
    OPENROUTER_SYSTEMONE_URL,
    TRANSCRIPTS_PATH,
    USER_AGENT,
    get_openrouter_api_key,
)
from .scoring import compute_running_days
from .taxonomy import SCHEMA_VERSION, TAXONOMY, summarize_answers


def fetch_image_data_url(url: str, timeout: int = 12) -> str | None:
    """Fetch a creative thumbnail in memory and encode as a base64 JPEG/PNG data URL."""
    if not url:
        return None
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            ctype = (r.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip()
            if ctype not in ("image/jpeg", "image/png"):
                ctype = "image/jpeg"
            raw = r.read()
            if not raw or len(raw) > 2_000_000:
                return None
            return f"data:{ctype};base64,{base64.b64encode(raw).decode('ascii')}"
    except Exception:
        return None


def call_jev(api_key: str, model: str, state: dict, questions: dict, retries: int = 4) -> dict:
    """Send a single parallel System One decision request to OpenRouter."""
    payload = json.dumps({"model": model, "state": state, "questions": questions}).encode("utf-8")
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(
            OPENROUTER_SYSTEMONE_URL,
            data=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", "ignore")[:300]
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(min(2 ** attempt, 12))
                continue
            raise RuntimeError(f"HTTP {e.code}: {err_body}")
        except Exception as exc:
            if attempt < retries:
                time.sleep(min(2 ** attempt, 12))
                continue
            raise RuntimeError(str(exc))


def classify_ad_payload(
    ad: dict,
    transcript: dict | None,
    api_key: str,
    model: str = DEFAULT_JEV_MODEL,
    with_image: bool = True,
) -> dict:
    """Build multimodal state for one ad, call Jev 1.14 (with automatic text-only fallback), and return record."""
    state = {
        "brand_name": ad.get("brand_name"),
        "category": ad.get("category_name"),
        "media_type": ad.get("media_type"),
        "headline": ad.get("headline"),
        "primary_text": (ad.get("primary_text") or "")[:3000],
        "cta_text": ad.get("cta_text"),
        "tags": ad.get("tags") or [],
        "running_days": ad.get("running_days") if ad.get("running_days") is not None else compute_running_days(ad),
        "collation_count": ad.get("collation_count"),
        "page_like_count": ad.get("page_like_count"),
    }
    if transcript:
        state["video_duration_s"] = transcript.get("duration_s")
        state["spoken_hook_first_5s"] = transcript.get("hook_first_5s")
        state["spoken_transcript"] = (transcript.get("transcript") or "")[:4000]

    used_image = False
    if with_image and ad.get("thumb_url"):
        data_url = fetch_image_data_url(ad["thumb_url"])
        if data_url:
            state["creative_thumbnail"] = {"type": "image_url", "image_url": {"url": data_url}}
            used_image = True

    try:
        res = call_jev(api_key, model, state, TAXONOMY)
    except RuntimeError as first_err:
        if used_image and "image" in str(first_err).lower():
            state.pop("creative_thumbnail", None)
            used_image = False
            res = call_jev(api_key, model, state, TAXONOMY)
        else:
            raise

    usage = res.get("usage") or {}
    answers = res.get("answers") or {}
    return {
        "id": ad["id"],
        "schema_version": SCHEMA_VERSION,
        "source_ad_id": ad.get("source_ad_id"),
        "brand_name": ad.get("brand_name"),
        "category_name": ad.get("category_name"),
        "media_type": ad.get("media_type"),
        "has_transcript": transcript is not None,
        "used_image": used_image,
        "model": res.get("model"),
        "labels": summarize_answers(answers),
        "answers": answers,
        "usage": {"input_tokens": usage.get("input_tokens"), "cost": usage.get("cost")},
    }


def _load_transcripts(path: Path) -> dict[str, dict]:
    out = {}
    if not path.exists():
        return out
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    rec = json.loads(line)
                    if "error" not in rec:
                        out[rec["id"]] = rec
                except Exception:
                    pass
    return out


def _select_ads(args, transcripts: dict[str, dict]) -> list[dict]:
    wanted_ids = None
    if args.ids_file:
        wanted_ids = {
            line.strip()
            for line in Path(args.ids_file).read_text(encoding="utf-8").splitlines()
            if line.strip()
        }

    ads = []
    with ADS_JSONL_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            ad = json.loads(line)
            if wanted_ids is not None and ad["id"] not in wanted_ids:
                continue
            if args.media_type and ad.get("media_type") != args.media_type:
                continue
            if args.category and (ad.get("category_slug") != args.category and ad.get("category_name") != args.category):
                continue
            if args.only_transcribed and ad["id"] not in transcripts:
                continue
            ads.append(ad)

    if args.sort == "longest_running":
        ads.sort(key=lambda a: (compute_running_days(a), a.get("collation_count") or 0), reverse=True)
    elif args.sort == "most_variants":
        ads.sort(key=lambda a: (a.get("collation_count") or 0, compute_running_days(a)), reverse=True)
    elif args.sort == "diverse":
        by_cat: dict[str, list[dict]] = {}
        for a in ads:
            by_cat.setdefault(a.get("category_name") or "Uncategorized", []).append(a)
        for c in by_cat:
            by_cat[c].sort(
                key=lambda a: (a["id"] in transcripts, a.get("collation_count") or 0, compute_running_days(a)),
                reverse=True,
            )
        cats = sorted(k for k in by_cat if k != "Uncategorized") + (["Uncategorized"] if "Uncategorized" in by_cat else [])
        interleaved, idx = [], 0
        while True:
            added = False
            for c in cats:
                if idx < len(by_cat[c]):
                    interleaved.append(by_cat[c][idx])
                    added = True
            if not added:
                break
            idx += 1
        ads = interleaved

    return ads[: args.limit] if args.limit else ads


def run_classify(args):
    args.out.parent.mkdir(parents=True, exist_ok=True)
    api_key = get_openrouter_api_key()
    transcripts = _load_transcripts(args.transcripts)

    done_ids: set[str] = set()
    if args.out.exists() and not args.force:
        with args.out.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        rec = json.loads(line)
                        if "error" not in rec and rec.get("schema_version", 1) >= SCHEMA_VERSION:
                            done_ids.add(rec["id"])
                    except Exception:
                        pass

    candidates = _select_ads(args, transcripts)
    todo = [a for a in candidates if a["id"] not in done_ids]
    print(
        f"Candidates: {len(candidates):,} | Loaded transcripts: {len(transcripts):,} | "
        f"Already classified (v{SCHEMA_VERSION}): {len(candidates) - len(todo):,} | Todo: {len(todo):,}",
        flush=True,
    )
    if not todo:
        print("Nothing to do.")
        return

    write_lock = threading.Lock()
    stop_event = threading.Event()
    stats = {"ok": 0, "err": 0, "cost": 0.0, "tokens": 0}
    t0 = time.time()
    log_every = 100 if len(todo) >= 1000 else 10

    def classify_one(ad: dict):
        if stop_event.is_set():
            return
        t_start = time.time()
        try:
            rec = classify_ad_payload(
                ad,
                transcripts.get(ad["id"]),
                api_key=api_key,
                model=args.model,
                with_image=not args.no_image,
            )
            rec["elapsed_ms"] = int((time.time() - t_start) * 1000)
            usage = rec["usage"]
            with write_lock:
                with args.out.open("a", encoding="utf-8") as out_f:
                    out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                stats["ok"] += 1
                stats["cost"] += float(usage.get("cost") or 0.0)
                stats["tokens"] += int(usage.get("input_tokens") or 0)
                done = stats["ok"] + stats["err"]
                if args.max_cost > 0 and stats["cost"] >= args.max_cost and not stop_event.is_set():
                    stop_event.set()
                    print(f"  [BUDGET CAP] Reached ${stats['cost']:.4f} >= ${args.max_cost:.2f} — stopping cleanly.", flush=True)
                if done % log_every == 0 or done == len(todo):
                    wall = time.time() - t0
                    print(
                        f"  [{done}/{len(todo)}] ok={stats['ok']} err={stats['err']} "
                        f"rate={done/max(wall,0.01):.1f} ads/s cost=${stats['cost']:.4f} tokens={stats['tokens']:,}",
                        flush=True,
                    )
        except Exception as exc:
            with write_lock:
                stats["err"] += 1
                print(f"  [ERR] {ad['id']} ({ad.get('brand_name')}): {exc}", file=sys.stderr, flush=True)
                if "402" in str(exc):
                    stop_event.set()

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        list(pool.map(classify_one, todo))

    wall = time.time() - t0
    avg_cost = stats["cost"] / max(stats["ok"], 1)
    print(
        f"\nClassification done! ok={stats['ok']} err={stats['err']} "
        f"wall={wall:.1f}s ({stats['ok']/max(wall,0.01):.1f} ads/s) "
        f"total_cost=${stats['cost']:.4f} (avg=${avg_cost:.6f}/ad) -> {args.out}",
        flush=True,
    )


def add_parser(subparsers) -> argparse.ArgumentParser:
    p = subparsers.add_parser("classify", help="Classify ads multimodally with TypeSafe Jev 1.14")
    p.add_argument("--out", type=Path, default=CLASSIFIED_PATH)
    p.add_argument("--transcripts", type=Path, default=TRANSCRIPTS_PATH)
    p.add_argument("--model", default=DEFAULT_JEV_MODEL)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--media-type", choices=["video", "image"], default=None)
    p.add_argument("--category", default=None)
    p.add_argument("--ids-file", default=None)
    p.add_argument("--only-transcribed", action="store_true")
    p.add_argument("--no-image", action="store_true")
    p.add_argument("--force", action="store_true")
    p.add_argument("--max-cost", type=float, default=0.0, help="Hard USD spend cap (0 = unlimited)")
    p.add_argument("--sort", choices=["default", "longest_running", "most_variants", "diverse"], default="diverse")
    p.add_argument("--concurrency", type=int, default=20)
    p.set_defaults(func=run_classify)
    return p
