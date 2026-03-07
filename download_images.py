#!/usr/bin/env python3
"""
download_images.py
──────────────────
Run this script from the food-critic-website/ folder to download all
restaurant photos from Google's CDN and save them locally in images/.

Usage:
    cd food-critic-website
    python3 download_images.py

Requirements:
    pip install requests

After running, the website will automatically use the local images
(it checks images/ first, then falls back to the CDN URLs).
"""

import json, os, time, sys
from pathlib import Path

try:
    import requests
except ImportError:
    print("Installing requests...")
    os.system(f"{sys.executable} -m pip install requests")
    import requests

# ── Config ───────────────────────────────────────────────────
DATA_FILE   = Path("data/reviews.json")
IMG_DIR     = Path("images")
CONCURRENCY = 8   # parallel downloads
TIMEOUT     = 20  # seconds per image
HEADERS     = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
}

IMG_DIR.mkdir(exist_ok=True)

# ── Build manifest from reviews.json ────────────────────────
with open(DATA_FILE) as f:
    data = json.load(f)

manifest = []
for feature in data["features"]:
    props = feature["properties"]
    photos       = props.get("photos", [])
    photos_local = props.get("photos_local", [])
    for cdn_url, local_path in zip(photos, photos_local):
        filename = Path(local_path).name
        manifest.append({"url": cdn_url, "filename": filename})

print(f"\n{'─'*50}")
print(f"  Food Critic Website — Image Downloader")
print(f"{'─'*50}")
print(f"  Total images to download : {len(manifest)}")
print(f"  Destination              : {IMG_DIR.resolve()}")
print(f"{'─'*50}\n")

# ── Download with thread pool ────────────────────────────────
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

lock    = threading.Lock()
done    = 0
ok      = 0
skipped = 0
failed  = []

def download_one(item):
    global done, ok, skipped
    dest = IMG_DIR / item["filename"]
    if dest.exists() and dest.stat().st_size > 1000:
        with lock:
            skipped += 1
            done += 1
        return "skip"
    try:
        r = requests.get(item["url"], headers=HEADERS, timeout=TIMEOUT, stream=True)
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(8192):
                f.write(chunk)
        with lock:
            ok += 1
            done += 1
        return "ok"
    except Exception as e:
        with lock:
            failed.append((item["filename"], str(e)))
            done += 1
        return "fail"

with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
    futures = {pool.submit(download_one, item): item for item in manifest}
    for future in as_completed(futures):
        result = future.result()
        if done % 20 == 0 or done == len(manifest):
            pct = int(done / len(manifest) * 40)
            bar = "█" * pct + "░" * (40 - pct)
            print(f"\r  [{bar}] {done}/{len(manifest)}  ✓{ok}  skip:{skipped}  ✗{len(failed)}", end="", flush=True)

print(f"\n\n{'─'*50}")
print(f"  Done!  Downloaded: {ok}  Skipped: {skipped}  Failed: {len(failed)}")

if failed:
    print(f"\n  Failed files:")
    for name, err in failed[:10]:
        print(f"    {name}: {err}")

print(f"{'─'*50}\n")
print("  Open index.html in your browser — images will load locally.\n")
