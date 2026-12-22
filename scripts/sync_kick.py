#!/usr/bin/env python3
"""
Kick to YouTube Sync Script
Fetches new Kick VODs, uploads to YouTube (Private), updates catalog.json
"""

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from googleapiclient.errors import HttpError

# ─── Configuration ──────────────────────────────────────────────
CHANNEL = "midfailyt"
CATALOG_FILE = "catalog.json"
MAX_FETCH_VODS = 20
START_FROM_UUID = "01a26519-b3e8-7229-94da-2407b98f621e"
KICK_API_URL = f"https://kick.com/api/v2/channels/{CHANNEL}/videos"
YOUTUBE_CATEGORY_ID = "20"  # Gaming
YOUTUBE_PRIVACY = "private"
PLAYLIST_TITLE = "midfail kick"
PLAYLIST_DESC = "Automated Kick VOD archive for midfailyt"

# ─── Logging ────────────────────────────────────────────────────
LOG_FILE = "sync.log"

def log(msg, level="INFO"):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] [{level}] {msg}"
    print(line)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")

def log_error(msg, exc=None):
    log(msg, "ERROR")
    if exc:
        log(f"  Exception: {exc}", "ERROR")

# ─── Helpers ────────────────────────────────────────────────────
def fetch_vods():
    """Fetch VOD list from Kick API"""
    req = urllib.request.Request(KICK_API_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))

def load_catalog():
    if os.path.exists(CATALOG_FILE):
        with open(CATALOG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"channel": CHANNEL, "episodes": []}

def save_catalog(data):
    with open(CATALOG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def get_youtube_client():
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
    )
    return build("youtube", "v3", credentials=creds, cache_discovery=False)

def exponential_backoff(attempt, base=2, max_wait=60):
    """Calculate wait time with exponential backoff + jitter"""
    wait = min(base * (2 ** attempt) + (attempt * 0.1), max_wait)
    return wait

def upload_to_youtube(youtube, file_path, title, description, tags=None, max_retries=3):
    """Upload video to YouTube with resumable upload and retry logic"""
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "categoryId": YOUTUBE_CATEGORY_ID,
            "tags": tags or ["kick", "gaming", "stream", "vod", "midfailyt", "GTAV", "RP"],
        },
        "status": {
            "privacyStatus": YOUTUBE_PRIVACY,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(file_path, chunksize=50 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    for attempt in range(max_retries):
        try:
            response = None
            while response is None:
                status, response = request.next_chunk()
                if status:
                    log(f"  Upload progress: {int(status.progress() * 100)}%")
            return response["id"]
        except HttpError as e:
            if e.resp.status in (403, 429):  # Quota exceeded or rate limited
                wait = exponential_backoff(attempt)
                log(f"  Rate limited (attempt {attempt + 1}/{max_retries}), waiting {wait:.1f}s...")
                time.sleep(wait)
                continue
            raise
        except Exception as e:
            if attempt == max_retries - 1:
                raise
            wait = exponential_backoff(attempt)
            log(f"  Upload error (attempt {attempt + 1}/{max_retries}): {e}, retrying in {wait:.1f}s...")
            time.sleep(wait)
    return None

def get_or_create_playlist(youtube, catalog):
    if catalog.get("playlist_id"):
        return catalog["playlist_id"]
    res = youtube.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {"title": PLAYLIST_TITLE, "description": PLAYLIST_DESC},
            "status": {"privacyStatus": "private"},
        },
    ).execute()
    catalog["playlist_id"] = res["id"]
    return res["id"]

def add_to_playlist(youtube, playlist_id, video_id, max_retries=3):
    """Add a video to the playlist.

    We deliberately do NOT send a `position` field. YouTube only accepts
    `position` on playlists whose sort order is "Manual", and the API has no
    way to change a playlist's sort order. Omitting `position` appends the
    item at the end of the playlist, which is what we want (newest at bottom).
    """
    for attempt in range(max_retries):
        try:
            youtube.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": playlist_id,
                        "resourceId": {"kind": "youtube#video", "videoId": video_id},
                    }
                },
            ).execute()
            log(f"  Added video {video_id} to playlist (appended at end)")
            return True
        except HttpError as e:
            if e.resp.status in (403, 429):
                wait = exponential_backoff(attempt)
                log(f"  Playlist add rate limited, waiting {wait:.1f}s...")
                time.sleep(wait)
                continue
            raise
    return False

def set_thumbnail(youtube, video_id, thumbnail_url, max_retries=2):
    """Set custom thumbnail from Kick VOD"""
    try:
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            urllib.request.urlretrieve(thumbnail_url, tmp.name)
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(tmp.name)
            ).execute()
            os.unlink(tmp.name)
            log(f"  Thumbnail set for {video_id}")
    except Exception as e:
        log(f"  Thumbnail upload failed: {e}", "WARN")

def send_telegram(text):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = json.dumps({"chat_id": chat_id, "text": text, "parse_mode": "HTML"}).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:
        log(f"Telegram notify failed: {e}", "WARN")

def is_duplicate(catalog, vod):
    """Check if VOD already exists by ID, or similar title/date"""
    vod_id = str(vod.get("id") or vod.get("uuid"))
    existing_ids = {ep["vod_id"] for ep in catalog["episodes"]}
    if vod_id in existing_ids:
        return True, "vod_id"

    # Check by title similarity (first 50 chars) + date
    title = vod.get("session_title") or f"Kick Stream {vod_id}"
    created_at = vod.get("created_at", "")
    date_str = created_at[:10] if created_at else ""
    title_prefix = title[:50].lower()

    for ep in catalog["episodes"]:
        ep_date = ep.get("released", "")[:10]
        ep_title_prefix = ep.get("title", "")[:50].lower()
        if ep_date == date_str and ep_title_prefix == title_prefix:
            return True, "title+date"

    return False, None

def download_vod(vod_page, local_path, max_retries=2):
    """Download VOD using yt-dlp with retries"""
    for attempt in range(max_retries):
        try:
            subprocess.run(
                [
                    "yt-dlp",
                    "-N", "16",
                    "--remux-video", "mp4",
                    "--no-playlist",
                    "-o", local_path,
                    vod_page,
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=3600,  # 1 hour max
            )
            return True
        except subprocess.TimeoutExpired:
            log(f"  Download timeout (attempt {attempt + 1}/{max_retries})", "WARN")
        except subprocess.CalledProcessError as e:
            log(f"  yt-dlp error: {e.stderr[:200]}", "WARN")
        if attempt < max_retries - 1:
            time.sleep(10 * (attempt + 1))
    return False

# ─── Main ───────────────────────────────────────────────────────
def main():
    log("=" * 60)
    log("Starting Kick → YouTube sync")

    # Load catalog
    catalog = load_catalog()
    next_ep = max((ep["episode"] for ep in catalog["episodes"]), default=0) + 1
    log(f"Catalog loaded: {len(catalog['episodes'])} episodes, next episode: {next_ep}")

    # Initialize YouTube
    try:
        youtube = get_youtube_client()
        # Fail fast: try a minimal API call to verify the refresh token is valid
        try:
            # "channels.list" with part="snippet" is a lightweight check
            youtube.channels().list(part="snippet", mine=True).execute()
        except Exception as e2:
            msg = str(e2)
            if "invalid_grant" in msg:
                log_error("Refresh token invalid or revoked — aborting sync", None)
                send_telegram("❌ <b>Sync failed:</b> YouTube refresh token expired/revoked. Run get_refresh_token.py to renew.")
            else:
                raise
        playlist_id = get_or_create_playlist(youtube, catalog)
        log(f"Using playlist: {playlist_id}")
    except Exception as e:
        log_error("Failed to initialize YouTube client", e)
        send_telegram("❌ <b>Sync failed:</b> YouTube auth error")
        sys.exit(1)

    # Fetch VODs
    try:
        vods = fetch_vods()[:MAX_FETCH_VODS]
        log(f"Fetched {len(vods)} VODs from Kick API")
    except Exception as e:
        log_error("Failed to fetch VODs from Kick", e)
        send_telegram("❌ <b>Sync failed:</b> Kick API error")
        sys.exit(1)

    

    uploaded_count = 0
    skipped_count = 0
    failed_count = 0

    # Process in reverse (oldest first)
    for vod in reversed(vods):
        vod_id = str(vod.get("id") or vod.get("uuid"))
        vod_uuid = (vod.get("video") or {}).get("uuid")

        # Check duplicate
        is_dup, reason = is_duplicate(catalog, vod)
        if is_dup:
            log(f"Skipping duplicate (by {reason}): {vod_id}")
            skipped_count += 1
            continue

        source_url = vod.get("source")
        if not source_url and not vod_uuid:
            log(f"Skipping {vod_id}: no source URL or UUID")
            failed_count += 1
            continue

        title = vod.get("session_title") or f"Kick Stream {vod_id}"
        created_at = vod.get("created_at", "")
        released = created_at[:10]
        dt_label = created_at[:16].replace("T", " ") if created_at else "Unknown"
        vod_page = f"https://kick.com/{CHANNEL}/videos/{vod_uuid}" if vod_uuid else source_url
        thumbnail_url = (vod.get("video") or {}).get("thumbnail", {}).get("url")

        ep_title = f"Stream {next_ep} | {dt_label} - {title}"
        desc = (
            f"Archived from kick.com/{CHANNEL} on {created_at}\n\n"
            f"Original: {vod_page}\n"
            f"Channel: {CHANNEL}\n"
            f"Episode: {next_ep}"
        )

        local_path = f"/tmp/Kick_S01E{next_ep:02d}_{vod_id}.mp4"

        log(f"Processing Ep {next_ep}: {title[:60]}...")

        # Download
        log(f"  Downloading from {vod_page}")
        if not download_vod(vod_page, local_path):
            log(f"  ❌ Download failed, skipping", "ERROR")
            failed_count += 1
            continue

        # Upload to YouTube
        log(f"  Uploading to YouTube (Private)...")
        try:
            yt_id = upload_to_youtube(youtube, local_path, ep_title, desc)
            log(f"  ✅ Uploaded: https://youtu.be/{yt_id}")
        except Exception as e:
            log_error(f"  Upload failed", e)
            failed_count += 1
            if os.path.exists(local_path):
                os.remove(local_path)
            continue

        # Add to playlist
        if not add_to_playlist(youtube, playlist_id, yt_id):
            log(f"  ⚠️ Playlist add failed", "WARN")

        # Set thumbnail
        if thumbnail_url:
            set_thumbnail(youtube, yt_id, thumbnail_url)

        # Cleanup
        if os.path.exists(local_path):
            os.remove(local_path)

        # Update catalog
        catalog["episodes"].append({
            "episode": next_ep,
            "vod_id": vod_id,
            "title": ep_title,
            "released": f"{released}T00:00:00.000Z" if released else "",
            "youtube_id": yt_id,
        })
        next_ep += 1
        uploaded_count += 1

        # Notify
        send_telegram(
            f"✅ <b>New Kick VOD archived:</b>\n"
            f"<b>{ep_title}</b>\n"
            f"🔗 <a href='https://youtu.be/{yt_id}'>Watch on YouTube</a>"
        )

        # Small delay between uploads to avoid rate limits
        time.sleep(2)

    # Summary
    summary = (
        f"📊 <b>Sync Complete</b>\n"
        f"✅ Uploaded: {uploaded_count}\n"
        f"⏭️ Skipped: {skipped_count}\n"
        f"❌ Failed: {failed_count}\n"
        f"📺 Total episodes: {len(catalog['episodes'])}"
    )
    log(summary.replace("<b>", "").replace("</b>", "").replace("<a href='", "").replace("'>", " ").replace("</a>", ""))

    if uploaded_count == 0 and failed_count == 0:
        send_telegram("ℹ️ No new streams from midfailyt today.")
    else:
        send_telegram(summary)

    # Save catalog
    save_catalog(catalog)
    log("Catalog saved")

    # GitHub Actions summary
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(f"## Kick → YouTube Sync Results\n\n")
            f.write(f"- **Uploaded**: {uploaded_count}\n")
            f.write(f"- **Skipped**: {skipped_count}\n")
            f.write(f"- **Failed**: {failed_count}\n")
            f.write(f"- **Total episodes**: {len(catalog['episodes'])}\n")
            f.write(f"- **Timestamp**: {datetime.now().isoformat()}\n")

    log("Sync finished successfully")

if __name__ == "__main__":
    main()