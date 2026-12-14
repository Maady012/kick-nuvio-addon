import json
import os
import subprocess
import urllib.request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

CHANNEL = "midfailyt"
CATALOG_FILE = "catalog.json"
MAX_FETCH_VODS = 10


def fetch_vods():
    url = f"https://kick.com/api/v2/channels/{CHANNEL}/videos"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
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
    return build("youtube", "v3", credentials=creds)


def upload_to_youtube(youtube, file_path, title, description):
    body = {
        "snippet": {
            "title": title[:100],
            "description": description,
            "categoryId": "20",  # Gaming
        },
        "status": {
            "privacyStatus": "private",
        },
    }
    media = MediaFileUpload(file_path, chunksize=50 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"Upload progress: {int(status.progress() * 100)}%")
    return response["id"]


def main():
    catalog = load_catalog()
    existing_ids = {ep["vod_id"] for ep in catalog["episodes"]}
    next_ep = max((ep["episode"] for ep in catalog["episodes"]), default=0) + 1

    youtube = get_youtube_client()
    vods = fetch_vods()[:MAX_FETCH_VODS]

    for vod in reversed(vods):
        vod_id = str(vod.get("id") or vod.get("uuid"))
        if vod_id in existing_ids:
            continue

        vod_uuid = (vod.get("video") or {}).get("uuid")
        source_url = vod.get("source")
        if not source_url and not vod_uuid:
            continue

        title = vod.get("session_title") or f"Kick Stream {vod_id}"
        released = vod.get("created_at", "")[:10]
        local_path = f"/tmp/Kick_S01E{next_ep:02d}_{vod_id}.mp4"
        vod_page = f"https://kick.com/{CHANNEL}/videos/{vod_uuid}" if vod_uuid else source_url

        print(f"Downloading {title} -> {local_path}")
        subprocess.run(
            [
                "yt-dlp",
                "-N", "16",
                "--remux-video", "mp4",
                "-o", local_path,
                vod_page,
            ],
            check=True,
        )

        ep_title = f"E{next_ep:02d} - {title}"
        desc = f"Archived from kick.com/{CHANNEL} on {released}"
        print(f"Uploading to YouTube (Private): {ep_title}")
        yt_id = upload_to_youtube(youtube, local_path, ep_title, desc)
        os.remove(local_path)

        catalog["episodes"].append({
            "episode": next_ep,
            "vod_id": vod_id,
            "title": ep_title,
            "released": f"{released}T00:00:00.000Z" if released else "",
            "youtube_id": yt_id,
        })
        next_ep += 1

    save_catalog(catalog)


if __name__ == "__main__":
    main()
