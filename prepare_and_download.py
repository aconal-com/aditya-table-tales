#!/usr/bin/env python3
"""
prepare_and_download.py
───────────────────────
1. Reads aditya.json (original Google Takeout)
2. Adds `photos_local` field to each feature mapping CDN → local filename
3. Saves data/reviews.json (what the website uses)
4. Downloads all images to images/

Usage:
    cd /Users/aniket/IdeaProjects/apps/aditya-the-food-critic
    python3 prepare_and_download.py
"""

import json, os, time, sys, hashlib, re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

try:
    import requests
except ImportError:
    print("Installing requests...")
    os.system(f"{sys.executable} -m pip install requests")
    import requests

BASE_DIR = Path("/Users/aniket/IdeaProjects/apps/aditya-the-food-critic")
SRC_JSON = BASE_DIR / "aditya.json"
DATA_DIR = BASE_DIR / "data"
IMG_DIR  = BASE_DIR / "images"
OUT_JSON = DATA_DIR / "reviews.json"

DATA_DIR.mkdir(exist_ok=True)
IMG_DIR.mkdir(exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
}
TIMEOUT     = 25
CONCURRENCY = 10

# ── Load source JSON ────────────────────────────────────────────
print("Loading aditya.json...")
with open(SRC_JSON) as f:
    data = json.load(f)

def url_to_filename(url: str, idx: int) -> str:
    """Derive a stable filename from the CDN URL."""
    # Extract the unique token part from Google's URL
    # URL pattern: .../geougc-cs/ABOP9p<token>=w600-h450-p
    m = re.search(r'/([A-Za-z0-9_-]{40,})', url)
    token = m.group(1)[:48] if m else hashlib.md5(url.encode()).hexdigest()
    return f"{token}.jpg"

# ── Filter & deduplicate ────────────────────────────────────────
seen_keys = set()
clean_features = []

for feature in data["features"]:
    p = feature["properties"]
    rating = p.get("five_star_rating_published", 0)
    text   = p.get("review_text_published", "")
    loc    = p.get("location", {})
    name   = loc.get("name", "")
    date   = p.get("date", "")[:10]

    if not (rating > 0 and text and loc):
        continue  # skip photo-only / no-text entries

    key = f"{name}__{date}"
    if key in seen_keys:
        continue
    seen_keys.add(key)

    # Add photos_local array
    photos     = p.get("photos", [])
    photos_local = [f"images/{url_to_filename(u, i)}" for i, u in enumerate(photos)]
    feature["properties"]["photos_local"] = photos_local
    clean_features.append(feature)

print(f"Filtered to {len(clean_features)} unique reviews")

# ── Save data/reviews.json ──────────────────────────────────────
out = {"type": "FeatureCollection", "features": clean_features}
with open(OUT_JSON, "w") as f:
    json.dump(out, f, separators=(',', ':'))
print(f"Saved {OUT_JSON}")

# ── Build download manifest ─────────────────────────────────────
manifest = []
for feature in clean_features:
    p = feature["properties"]
    photos       = p.get("photos", [])
    photos_local = p.get("photos_local", [])
    for cdn_url, local_path in zip(photos, photos_local):
        filename = Path(local_path).name
        manifest.append({"url": cdn_url, "filename": filename})

# Remove duplicates (same file might be in two entries)
seen_files = set()
unique_manifest = []
for item in manifest:
    if item["filename"] not in seen_files:
        seen_files.add(item["filename"])
        unique_manifest.append(item)

manifest = unique_manifest
print(f"\n{'─'*55}")
print(f"  Food Critic Website — Image Downloader")
print(f"{'─'*55}")
print(f"  Total unique images : {len(manifest)}")
print(f"  Destination         : {IMG_DIR}")
print(f"  Concurrency         : {CONCURRENCY}")
print(f"{'─'*55}\n")

# ── Download ────────────────────────────────────────────────────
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
        future.result()
        if done % 10 == 0 or done == len(manifest):
            pct = int(done / len(manifest) * 40)
            bar = "█" * pct + "░" * (40 - pct)
            print(f"\r  [{bar}] {done}/{len(manifest)}  ✓{ok}  skip:{skipped}  ✗{len(failed)}", end="", flush=True)

print(f"\n\n{'─'*55}")
print(f"  Done!")
print(f"  Downloaded : {ok}")
print(f"  Skipped    : {skipped}")
print(f"  Failed     : {len(failed)}")
if failed:
    print(f"\n  Failed files:")
    for name, err in failed[:10]:
        print(f"    {name}: {err}")
print(f"{'─'*55}\n")
print("  data/reviews.json and images/ are ready.")
print("  Now rebuild index.html to use local images.\n")
