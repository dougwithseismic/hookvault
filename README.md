# HookVault

**Local-first ad creative intelligence studio powered by zero-disk streaming Whisper transcription and TypeSafe Jev 1.14.**

HookVault ingests tens of thousands of ecommerce Meta ads, streams audio in memory to extract searchable spoken hooks & timestamped scripts locally via `whisper.cpp`, classifies every creative multimodally across **21 structured dimensions** using **TypeSafe Jev 1.14** (~$0.00026/ad), ranks ads with a transparent **0–100 Winner Score**, and serves a sleek dark-mode studio backed by SQLite FTS5 — with **zero Python package dependencies**.

---

## Key Features

- **Zero-Disk Video Pipeline:** Streams only 16kHz mono audio in memory via `ffmpeg` into a pool of local Metal/CPU `whisper-server` processes — transcribe thousands of video ads at **135–200x real-time** without downloading hundreds of gigabytes of `.mp4` files.
- **21-Dimension Multimodal Classification (Jev 1.14):** Evaluates ad copy, tags, spoken transcript, opening 5-second hook, and creative thumbnail JPEG in **one parallel System One call** via OpenRouter (`~typesafe/jev-latest`), returning calibrated probability distributions and confidence scores.
- **Composite Winner Score (0–100, Tiers S/A/B/C):** Combines revealed market proof (longevity + active variant scaling) with Jev's creative craft scores (hook strength, overall quality, direct-response & social proof signals).
- **Instant SQLite FTS5 Search:** Sub-second full-text search across brands, ad copy, tags, and **spoken video transcripts**.
- **Agency-Ready Web Studio:**
  - **Discover & Rank:** Hover-to-preview video cards, 15+ filters (Gender, 34 Sub-Niches, Business Model, Price Tier, Psych Angle, Script Playbook, Format, Hook Type, Awareness Stage, Offer Type, Market Proof thresholds).
  - **Ad Teardown Drawer:** HD streaming player, **click-to-seek timestamped transcripts**, highlighted first-5-second spoken hook, Jev probability bars, and **1-click live `Analyze Now`** on any unclassified ad.
  - **Market Intel Tab:** Live clickable charts for winning sub-niches, hooks, formats, awareness stages, top Format × Hook combos, and top scaling brands.
  - **Swipe Boards & Brief Export:** Save ads to custom client boards with strategist notes and export ready-to-send **Creative Swipe Briefs (`.md`)** or **`.csv`**.

---

## Architecture

```text
┌───────────────────┐     ┌──────────────────────────────┐     ┌──────────────────────────┐
│  Public Ad Index  │────▶│  hookvault scrape            │────▶│  data/ads.jsonl          │
│  (Meta Ad Lib)    │     │  Keyset-paginated JSONL/CSV  │     │  (metadata + CDN URLs)   │
└───────────────────┘     └──────────────────────────────┘     └────────────┬─────────────┘
                                                                            │
                ┌───────────────────────────────────────────────────────────┴──────────────┐
                ▼                                                                          ▼
┌────────────────────────────────────┐                               ┌────────────────────────────────────┐
│  hookvault transcribe (Local, $0)  │                               │  hookvault classify (Jev 1.14)     │
│  ffmpeg (in-memory WAV) ──▶        │───▶ data/transcripts.jsonl ──▶│  Copy + Script + Thumbnail JPEG    │
│  whisper-server pool (Metal/CPU)   │                               │  21 parallel System One questions  │
└────────────────────────────────────┘                               └─────────────────┬──────────────────┘
                                                                                       ▼
                                                                     ┌────────────────────────────────────┐
                                                                     │  data/classified.jsonl             │
                                                                     └─────────────────┬──────────────────┘
                                                                                       ▼
                                                                     ┌────────────────────────────────────┐
                                                                     │  hookvault build-db                │
                                                                     │  SQLite + FTS5 + Winner Score      │
                                                                     └─────────────────┬──────────────────┘
                                                                                       ▼
                                                                     ┌────────────────────────────────────┐
                                                                     │  hookvault serve (:8765)           │
                                                                     │  Discover · Intel · Boards · Live  │
                                                                     └────────────────────────────────────┘
```

---

## Real-World Benchmarks (Apple M4 Max + OpenRouter Jev 1.14)

| Stage | Volume | Throughput | Cost | Disk Footprint |
| --- | --- | --- | --- | --- |
| Catalog Scrape | 46,498 ads (3,330 brands) | ~1,600 ads/s | $0 | ~131 MB JSONL |
| Local Streaming Transcription (`4× whisper-server`, `base.en`) | 4,776 videos (~90 hrs audio) | **135–200x realtime** | **$0** | ~14 MB JSONL (0 GB MP4s) |
| Multimodal Jev 1.14 Classification (21 questions + thumbnail) | 34,223 ads | **33–44 ads/s** | **$8.84** (`~$0.00026/ad`) | ~226 MB JSONL |
| SQLite FTS5 Index Build | 46,498 ads | ~6 seconds | $0 | ~497 MB DB |

---

## Scoring Model (**Winner Score 0–100**)

Because Meta Ad Library does not disclose ad spend, HookVault scores every ad using a transparent hybrid of revealed spend proxies and calibrated creative craft (`hookvault/scoring.py`):

- **Market Proof (55% weight):**
  - `55%` **Longevity** — log-scaled `running_days` against catalog p99 (`-15%` if inactive)
  - `45%` **Scaling Velocity** — log-scaled `collation_count` (brands duplicate creatives across ad sets when scaling winners)
- **Jev Creative Craft (45% weight):**
  - `45%` `overall_creative_quality` (`0–3`) + `35%` `hook_strength` (`0–3`) + `10%` `is_direct_response` + `10%` `has_social_proof`
- **Tiers:** `S` (`>= 78`) · `A` (`>= 65`) · `B` (`>= 50`) · `C` (`< 50`)

---

## 21-Dimension Jev 1.14 Taxonomy (`hookvault/taxonomy.py`)

| Category | Dimensions |
| --- | --- |
| **Audience & Market** | `target_gender` (women / men / agnostic), `age_lifestage`, `target_demographic`, `business_model` (physical DTC / service / course / SaaS / subscription / game), `price_tier` |
| **Industry & Niche** | `vertical` (14 verticals), `sub_niche` (**34 granular niches**, fixing uncategorized ads) |
| **Creative & Persuasion** | `creative_format` (10), `hook_type` (9), `awareness_stage` (Eugene Schwartz 5 stages), `psych_angle` (8), `script_archetype` (9), `visual_style` (6), `offer_type` (7) |
| **Calibrated Signals (`noul`)** | `has_strong_hook`, `has_social_proof`, `has_urgency_or_scarcity`, `has_text_overlay`, `is_direct_response` |
| **Rubric Scores (`score`)** | `hook_strength` (`0–3`), `overall_creative_quality` (`0–3`) |

---

## Quickstart

### Prerequisites
- **Python 3.11+** (zero `pip` packages required!)
- **OpenRouter API Key** (for TypeSafe Jev 1.14 classification — `$0.042 / 1M` input tokens, `$0` output)
- **Optional (for local video transcription):** `ffmpeg` and `whisper-cpp` (`brew install ffmpeg whisper-cpp`) plus a `ggml` Whisper model (e.g., `~/.cache/whisper-cpp/ggml-base.en.bin`)

### 1. Configure environment
```bash
cp .env.example .env
# Edit .env and add your OPENROUTER_API_KEY (never commit .env!)
```

### 2. Run the pipeline
```bash
# 1. Scrape the public catalog into data/ads.jsonl
python3 -m hookvault scrape

# 2. (Optional) Stream-transcribe top 200 video ads locally ($0, zero video downloads)
python3 -m hookvault transcribe --sort diverse --limit 200 --servers 3

# 3. Classify ads multimodally with Jev 1.14 (with a hard USD spend cap)
python3 -m hookvault classify --sort diverse --limit 500 --max-cost 1.00

# 4. Build the SQLite FTS5 index & compute Winner Scores
python3 -m hookvault build-db

# 5. Launch the Creative Intelligence Studio
python3 -m hookvault serve
# Open http://127.0.0.1:8765
```

### CLI Query & Export
```bash
python3 -m hookvault query --sub-niche skincare_antiaging --gender women --sort winner --limit 10
python3 -m hookvault query --search "beer belly" --all --stats
python3 -m hookvault query --hook contrarian_pattern_interrupt --export winners.csv
```

---

## Project Structure

```text
hookvault/
├── config.py        # Centralized data/ paths, .env loading, portable Whisper model lookup
├── taxonomy.py      # 21-question Jev 1.14 System One schema (edit here to customize labels)
├── scoring.py       # Composite Winner Score (0-100) + Market Proof + Creative Craft math
├── scraper.py       # Keyset-paginated public catalog scraper
├── transcriber.py   # Zero-disk streaming ffmpeg -> whisper-server pool
├── classifier.py    # Async/threaded multimodal Jev 1.14 classifier with --max-cost guardrail
├── db.py            # SQLite + FTS5 schema, incremental upsert, and index builder
├── server.py        # Stdlib HTTP API, live on-demand analysis, swipe boards & brief export
├── query.py         # CLI search, stats, and JSON/CSV exporter
├── cli.py           # Unified `python3 -m hookvault` entrypoint
└── static/
    └── index.html   # Single-file dark-mode Creative Intelligence Studio UI
tests/
└── test_hookvault.py
```

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

---

## Security & Responsible Use
- Keep your API keys strictly in `.env` (already gitignored). Never commit `.env` or `data/`.
- Built for research, creative analysis, and internal workflows. Respect the terms of service and rate limits of any upstream data sources and APIs you connect.

## License
[MIT](LICENSE)
