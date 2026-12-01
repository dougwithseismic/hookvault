"""
Zero-disk streaming video transcriber powered by ffmpeg + local whisper-server.

Streams only the 16kHz mono audio track into memory from CDN MP4 URLs and
sends it to a pool of persistent local whisper.cpp server processes.
"""

import argparse
import concurrent.futures
import json
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from .config import ADS_JSONL_PATH, TRANSCRIPTS_PATH, USER_AGENT, get_default_whisper_model
from .scoring import compute_running_days


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_whisper_server(model_path: str, port: int, threads: int = 8) -> subprocess.Popen:
    if not Path(model_path).exists():
        raise FileNotFoundError(
            f"Whisper model not found at {model_path}. "
            "Download a ggml model (e.g. ggml-base.en.bin) or set WHISPER_MODEL_PATH."
        )
    proc = subprocess.Popen(
        [
            "whisper-server",
            "-m", model_path,
            "--host", "127.0.0.1",
            "--port", str(port),
            "-t", str(threads),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}/"
    deadline = time.time() + 30
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"whisper-server exited early with code {proc.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=1):
                return proc
        except urllib.error.HTTPError:
            return proc
        except Exception:
            time.sleep(0.2)
    proc.terminate()
    raise RuntimeError("Timed out waiting for whisper-server to start")


def extract_wav_bytes(video_url: str, timeout: int = 45) -> bytes:
    """Stream remote MP4 via ffmpeg and return 16kHz mono PCM WAV bytes in memory."""
    cmd = [
        "ffmpeg",
        "-loglevel", "error",
        "-user_agent", USER_AGENT,
        "-i", video_url,
        "-vn",
        "-ar", "16000",
        "-ac", "1",
        "-c:a", "pcm_s16le",
        "-f", "wav",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if proc.returncode != 0 or len(proc.stdout) < 100:
        err = proc.stderr.decode("utf-8", "ignore").strip()[:200]
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {err}")
    return proc.stdout


def wav_duration_seconds(wav_bytes: bytes) -> float:
    return max(0.0, round((len(wav_bytes) - 44) / 32000.0, 2))


def post_multipart_whisper(port: int, wav_bytes: bytes, timeout: int = 120) -> dict:
    boundary = f"----hv{uuid.uuid4().hex}"
    body = b"".join([
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
        f"Content-Type: audio/wav\r\n\r\n".encode(),
        wav_bytes,
        b"\r\n",
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"response_format\"\r\n\r\nverbose_json\r\n".encode(),
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"temperature\"\r\n\r\n0.0\r\n".encode(),
        f"--{boundary}--\r\n".encode(),
    ])
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/inference",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_candidate_videos(args) -> list[dict]:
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
            if ad.get("media_type") != "video" or not ad.get("video_url"):
                continue
            if wanted_ids is not None and ad["id"] not in wanted_ids:
                continue
            if args.category and (ad.get("category_slug") != args.category and ad.get("category_name") != args.category):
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
            by_cat[c].sort(key=lambda a: (a.get("collation_count") or 0, compute_running_days(a)), reverse=True)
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


def run_transcribe(args):
    args.out.parent.mkdir(parents=True, exist_ok=True)
    done_ids: set[str] = set()
    if args.out.exists():
        with args.out.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        done_ids.add(json.loads(line)["id"])
                    except Exception:
                        pass

    candidates = load_candidate_videos(args)
    todo = [a for a in candidates if a["id"] not in done_ids]
    print(f"Candidates: {len(candidates):,} | Already transcribed: {len(candidates) - len(todo):,} | Todo: {len(todo):,}", flush=True)
    if not todo:
        print("Nothing to do.")
        return

    ports = [free_port() for _ in range(args.servers)]
    procs = []
    try:
        for p in ports:
            procs.append(start_whisper_server(args.model, p, threads=max(4, 12 // args.servers)))
        print(f"Started {len(procs)} whisper-server instance(s) using {Path(args.model).name}", flush=True)

        write_lock = threading.Lock()
        server_locks = [threading.Lock() for _ in ports]
        counter_lock = threading.Lock()
        rr_idx = [0]
        stats = {"ok": 0, "err": 0, "audio_s": 0.0}
        t0 = time.time()
        log_every = 50 if len(todo) >= 500 else 10

        def process_one(ad: dict):
            t_start = time.time()
            try:
                wav = extract_wav_bytes(ad["video_url"])
                dur = wav_duration_seconds(wav)
                with counter_lock:
                    slot = rr_idx[0] % len(ports)
                    rr_idx[0] += 1
                with server_locks[slot]:
                    res = post_multipart_whisper(ports[slot], wav)

                compact_segs, hook_parts = [], []
                for seg in res.get("segments") or []:
                    st = round(float(seg.get("start", 0.0)), 2)
                    en = round(float(seg.get("end", 0.0)), 2)
                    txt = (seg.get("text") or "").strip()
                    if not txt:
                        continue
                    compact_segs.append([st, en, txt])
                    if st < 5.5:
                        hook_parts.append(txt)

                full_text = " ".join(s[2] for s in compact_segs).strip() or (res.get("text") or "").strip()
                rec = {
                    "id": ad["id"],
                    "source_ad_id": ad.get("source_ad_id"),
                    "brand_name": ad.get("brand_name"),
                    "duration_s": dur,
                    "hook_first_5s": " ".join(hook_parts).strip(),
                    "transcript": full_text,
                    "has_speech": len(full_text) >= 15,
                    "segments": compact_segs,
                    "model": Path(args.model).name,
                    "elapsed_s": round(time.time() - t_start, 2),
                }
                with write_lock:
                    with args.out.open("a", encoding="utf-8") as out_f:
                        out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    stats["ok"] += 1
                    stats["audio_s"] += dur
                    done = stats["ok"] + stats["err"]
                    if done % log_every == 0 or done == len(todo):
                        wall = time.time() - t0
                        print(
                            f"  [{done}/{len(todo)}] ok={stats['ok']} err={stats['err']} "
                            f"wall={wall:.1f}s audio={stats['audio_s']:.0f}s ({stats['audio_s']/max(wall,0.01):.1f}x realtime)",
                            flush=True,
                        )
            except Exception as exc:
                rec = {"id": ad["id"], "source_ad_id": ad.get("source_ad_id"), "error": str(exc)[:300]}
                with write_lock:
                    with args.out.open("a", encoding="utf-8") as out_f:
                        out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    stats["err"] += 1

        with concurrent.futures.ThreadPoolExecutor(max_workers=args.fetch_workers) as pool:
            list(pool.map(process_one, todo))

        wall = time.time() - t0
        print(
            f"\nTranscription done! ok={stats['ok']} err={stats['err']} "
            f"total_audio={stats['audio_s']:.1f}s wall={wall:.1f}s ({stats['audio_s']/max(wall,0.01):.1f}x realtime) -> {args.out}",
            flush=True,
        )
    finally:
        for proc in procs:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def add_parser(subparsers) -> argparse.ArgumentParser:
    p = subparsers.add_parser("transcribe", help="Stream-transcribe video ads locally with whisper-server")
    p.add_argument("--out", type=Path, default=TRANSCRIPTS_PATH)
    p.add_argument("--model", default=get_default_whisper_model())
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--category", default=None)
    p.add_argument("--ids-file", default=None)
    p.add_argument("--sort", choices=["default", "longest_running", "most_variants", "diverse"], default="diverse")
    p.add_argument("--fetch-workers", type=int, default=8)
    p.add_argument("--servers", type=int, default=3)
    p.set_defaults(func=run_transcribe)
    return p
