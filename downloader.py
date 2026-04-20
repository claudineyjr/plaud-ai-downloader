#!/usr/bin/env python3
"""
Plaud Meeting Downloader
Downloads all text content (transcripts, notes, summaries) from Plaud Web
via the API.

Requirements:
    pip install requests

Usage:
    # With token (no browser needed):
    python downloader.py --token "bearer eyJ..."

    # To find your token: open https://web.plaud.ai, press F12,
    # go to Console, type: localStorage.getItem('tokenstr')

    # Or via Chrome CDP (requires: pip install playwright && playwright install chromium):
    python downloader.py --cdp-url http://localhost:9222
"""

import json
import gzip
import re
import time
import argparse
from pathlib import Path
from typing import Optional

import requests


# ── Configuration ────────────────────────────────────────────────────────────

API_BASE = "https://api.plaud.ai"
DEFAULT_OUTPUT_DIR = "./plaud_meetings"


# ── Helpers ──────────────────────────────────────────────────────────────────

def sanitize_filename(name: str) -> str:
    name = re.sub(r'[\\/*?:"<>|]', "_", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name[:200]


def log(msg: str):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def format_timestamp(ms: int) -> str:
    s = ms // 1000
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def transcript_to_text(segments: list) -> str:
    """Convert transcript segments to readable text."""
    lines = []
    for seg in segments:
        ts = format_timestamp(seg.get("start_time", 0))
        speaker = seg.get("speaker", "")
        content = seg.get("content", "").strip()
        if content:
            lines.append(f"[{ts}] {speaker}: {content}")
    return "\n".join(lines)


def outline_to_text(segments: list) -> str:
    """Convert outline segments to readable text."""
    lines = []
    for seg in segments:
        ts = format_timestamp(seg.get("start_time", 0))
        topic = seg.get("topic", "").strip()
        if topic:
            lines.append(f"[{ts}] {topic}")
    return "\n".join(lines)


# ── API functions ────────────────────────────────────────────────────────────

def api_fetch(token: str, url: str) -> dict:
    """Fetch a Plaud API endpoint."""
    resp = requests.get(url, headers={"Authorization": token}, timeout=30)
    if not resp.ok:
        return {"_error": resp.status_code}
    return resp.json()


def fetch_text(url: str) -> str:
    """Fetch a URL as text (for pre-signed S3 content links)."""
    resp = requests.get(url, timeout=30)
    if not resp.ok:
        return ""
    return resp.text


def get_all_files(token: str) -> list[dict]:
    """Get all files from the Plaud API."""
    log("Fetching file list from API…")
    url = f"{API_BASE}/file/simple/web?skip=0&limit=99999&is_trash=2&sort_by=start_time&is_desc=true"
    result = api_fetch(token, url)

    if "_error" in result:
        log(f"  API error: {result['_error']}")
        return []

    files = result.get("data_file_list", [])
    total = result.get("data_file_total", 0)
    log(f"Total files: {len(files)} (API reports {total})")
    return files


def get_file_detail(token: str, file_id: str) -> Optional[dict]:
    """Get detailed file info including content URLs."""
    result = api_fetch(token, f"{API_BASE}/file/detail/{file_id}")
    if "_error" in result:
        return None
    return result.get("data")


def download_content(content_item: dict) -> Optional[str]:
    """Download and parse a content item from its S3 link."""
    link = content_item.get("data_link", "")
    if not link:
        return None

    data_type = content_item.get("data_type", "")
    raw_text = fetch_text(link)
    if not raw_text:
        return None

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        try:
            data = json.loads(gzip.decompress(raw_text.encode("latin-1")).decode("utf-8"))
        except Exception:
            return raw_text

    if data_type == "transaction":
        return transcript_to_text(data) if isinstance(data, list) else None
    elif data_type == "outline":
        return outline_to_text(data) if isinstance(data, list) else None
    elif isinstance(data, dict) and "ai_content" in data:
        return data["ai_content"]
    elif isinstance(data, list):
        return json.dumps(data, indent=2, ensure_ascii=False)
    else:
        return json.dumps(data, indent=2, ensure_ascii=False)


# ── Processing ───────────────────────────────────────────────────────────────

def process_file(
    token: str,
    file_info: dict,
    output_dir: Path,
    processed: set,
):
    file_id = file_info["id"]
    filename = file_info.get("filename", file_id)

    if file_id in processed:
        return

    log(f"  -> {filename[:70]}")

    detail = get_file_detail(token, file_id)
    if not detail:
        log(f"    X Could not get details")
        processed.add(file_id)
        return

    content_list = detail.get("content_list", [])
    if not content_list:
        log(f"    X No content available")
        processed.add(file_id)
        return

    meeting_dir = output_dir / sanitize_filename(filename)
    meeting_dir.mkdir(parents=True, exist_ok=True)

    # Save metadata
    meta_path = meeting_dir / "_meta.json"
    if not meta_path.exists():
        meta = {
            "id": file_id,
            "title": filename,
            "duration": file_info.get("duration"),
            "start_time": file_info.get("start_time"),
            "scene": file_info.get("scene"),
        }
        meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False),encoding="utf-8")

    saved = 0
    for item in content_list:
        data_type = item.get("data_type", "")
        tab_name = item.get("data_tab_name", "") or data_type
        task_status = item.get("task_status", 0)

        if task_status != 1:
            continue

        try:
            text = download_content(item)
            if not text:
                continue

            safe_tab = sanitize_filename(tab_name)
            if data_type == "transaction":
                dest = meeting_dir / "transcript.txt"
            elif data_type == "outline":
                dest = meeting_dir / "outline.txt"
            else:
                dest = meeting_dir / f"{safe_tab}.md"

            if dest.exists():
                counter = 1
                stem = dest.stem
                while dest.exists():
                    dest = meeting_dir / f"{stem}_{counter}{dest.suffix}"
                    counter += 1

            dest.write_text(text, encoding="utf-8")
            saved += 1
        except Exception as e:
            log(f"    X Error downloading {data_type}: {e}")

    if saved > 0:
        log(f"    {saved} file(s) saved")
    else:
        log(f"    ! No content downloaded")

    processed.add(file_id)


# ── Session state ─────────────────────────────────────────────────────────────

PROGRESS_FILE = "plaud_progress.json"


def load_progress(output_dir: Path) -> set:
    path = output_dir / PROGRESS_FILE
    if path.exists():
        try:
            data = json.loads(path.read_text())
            return set(data.get("processed", []))
        except Exception:
            pass
    return set()


def save_progress(output_dir: Path, processed: set):
    path = output_dir / PROGRESS_FILE
    path.write_text(json.dumps({"processed": list(processed)}, indent=2),encoding="utf-8")


# ── Token retrieval via CDP ──────────────────────────────────────────────────

def get_token_from_browser(cdp_url: str) -> Optional[str]:
    """Connect to Chrome via CDP and extract the auth token from localStorage."""
    try:
        import asyncio
        from playwright.async_api import async_playwright

        async def _get_token():
            async with async_playwright() as pw:
                browser = await pw.chromium.connect_over_cdp(cdp_url)
                if not browser.contexts:
                    return None
                context = browser.contexts[0]
                page = context.pages[0] if context.pages else None
                if not page:
                    return None
                if "plaud.ai" not in page.url:
                    await page.goto("https://web.plaud.ai", wait_until="domcontentloaded", timeout=30_000)
                    await asyncio.sleep(2)
                token = await page.evaluate("() => localStorage.getItem('tokenstr')")
                return token

        return asyncio.run(_get_token())
    except ImportError:
        log("X playwright not installed. Use --token instead, or: pip install playwright && playwright install chromium")
        return None


# ── Main ──────────────────────────────────────────────────────────────────────

def main(output_dir: str, token: Optional[str] = None, cdp_url: Optional[str] = None):
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    processed = load_progress(out)
    log(f"Output dir   : {out.resolve()}")
    log(f"Already done : {len(processed)} meetings")

    # Get token
    if not token and cdp_url:
        log(f"Getting token from browser at {cdp_url} …")
        token = get_token_from_browser(cdp_url)

    if not token:
        log("X No token provided. Use --token or --cdp-url.")
        log("  To get your token: open https://web.plaud.ai, press F12,")
        log("  go to Console, type: localStorage.getItem('tokenstr')")
        return

    # Ensure token has bearer prefix
    if not token.lower().startswith("bearer "):
        token = f"bearer {token}"

    # Verify token
    me = api_fetch(token, f"{API_BASE}/user/me")
    if "_error" in me:
        log(f"X Authentication failed (HTTP {me['_error']}). Token may be expired.")
        return
    log("Authenticated.")

    # Get all files
    files = get_all_files(token)
    if not files:
        log("No files found.")
        return

    # Save file list
    list_path = out / "meetings_list.json"
    list_path.write_text(json.dumps(files, indent=2, ensure_ascii=False),encoding="utf-8")

    # Process each file
    remaining = [f for f in files if f["id"] not in processed]
    total = len(files)
    log(f"Will process {len(remaining)} of {total} files ({total - len(remaining)} already done)")

    for idx, file_info in enumerate(files, 1):
        if file_info["id"] in processed:
            continue

        log(f"\n[{idx}/{total}] {file_info.get('filename', '')[:70]}")
        process_file(token, file_info, out, processed)
        save_progress(out, processed)

    log(f"\nDone! {len(processed)} files processed. Output: {out.resolve()}")


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Download all Plaud meeting text files via API",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # With token (no browser needed, only requires: pip install requests):
  python downloader.py --token "bearer eyJ..."

  # Via Chrome CDP (requires playwright):
  python downloader.py --cdp-url http://localhost:9222

How to get your token:
  1. Open https://web.plaud.ai and log in
  2. Press F12 to open DevTools
  3. Go to the Console tab
  4. Type: localStorage.getItem('tokenstr')
  5. Copy the result (including "bearer ")
""",
    )
    parser.add_argument(
        "--output", "-o",
        default=DEFAULT_OUTPUT_DIR,
        help=f"Output directory (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--token", "-t",
        default=None,
        help='Plaud API token (e.g. "bearer eyJ..."). See --help for how to get it.',
    )
    parser.add_argument(
        "--cdp-url",
        default=None,
        metavar="URL",
        help="Chrome CDP URL to extract token automatically (e.g. http://localhost:9222)",
    )
    args = parser.parse_args()

    if not args.token and not args.cdp_url:
        parser.print_help()
        print("\nError: provide --token or --cdp-url")
        exit(1)

    main(
        output_dir=args.output,
        token=args.token,
        cdp_url=args.cdp_url,
    )
