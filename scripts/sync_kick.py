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
START_FROM_UUID = "01a26519-b3e8-7229-94da-2407b98f621e"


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


def get_or_create_playlist(youtube, catalog):
    if catalog.get("playlist_id"):
        return catalog["playlist_id"]
    res = youtube.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {
                "title": "midfail kick",
                "description": "Automated Kick VOD archive for midfailyt",
            },
            "status": {"privacyStatus": "private"},
        },
    ).execute()
    catalog["playlist_id"] = res["id"]
    return res["id"]


def add_to_playlist_top(youtube, playlist_id, video_id):
    youtube.playlistItems().insert(
        part="snippet",
        body={
            "snippet": {
                "playlistId": playlist_id,
                "position": 0,
                "resourceId": {
                    "kind": "youtube#video",
                    "videoId": video_id,
                },
            }
        },
    ).execute()


def send_telegram(text):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:
        print(f"Telegram notify failed: {e}")


def main():
    catalog = load_catalog()
    existing_ids = {ep["vod_id"] for ep in catalog["episodes"]}
    next_ep = max((ep["episode"] for ep in catalog["episodes"]), default=0) + 1

    youtube = get_youtube_client()
    playlist_id = get_or_create_playlist(youtube, catalog)
    vods = fetch_vods()[:MAX_FETCH_VODS]
    uploaded_count = 0

    if START_FROM_UUID:
        uuids = [(v.get("video") or {}).get("uuid") for v in vods]
        if START_FROM_UUID in uuids:
            vods = vods[: uuids.index(START_FROM_UUID) + 1]

    for vod in reversed(vods):
        vod_id = str(vod.get("id") or vod.get("uuid"))
        if vod_id in existing_ids:
            continue

        vod_uuid = (vod.get("video") or {}).get("uuid")
        source_url = vod.get("source")
        if not source_url and not vod_uuid:
            continue

        title = vod.get("session_title") or f"Kick Stream {vod_id}"
        created_at = vod.get("created_at", "")
        released = created_at[:10]
        dt_label = created_at[:16] if created_at else "Unknown"
        local_path = f"/tmp/Kick_S01E{next_ep:02d}_{vod_id}.mp4"
        vod_page = f"https://kick.com/{CHANNEL}/videos/{vod_uuid}" if vod_uuid else source_url

        print(f"Downloading {title} -> {local_path}")
        try:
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
        except subprocess.CalledProcessError:
            print(f"Skipping unavailable VOD: {vod_page}")
            continue

        ep_title = f"Stream {next_ep} | {dt_label} - {title}"
        desc = f"Archived from kick.com/{CHANNEL} on {created_at}"
        print(f"Uploading to YouTube (Private): {ep_title}")
        yt_id = upload_to_youtube(youtube, local_path, ep_title, desc)
        add_to_playlist_top(youtube, playlist_id, yt_id)
        os.remove(local_path)
        send_telegram(f"New Kick VOD archived:\n{ep_title}\nhttps://youtu.be/{yt_id}")

        catalog["episodes"].append({
            "episode": next_ep,
            "vod_id": vod_id,
            "title": ep_title,
            "released": f"{released}T00:00:00.000Z" if released else "",
            "youtube_id": yt_id,
        })
        next_ep += 1
        uploaded_count += 1

    if uploaded_count == 0:
        send_telegram("No new streams from midfailyt today.")

    save_catalog(catalog)


if __name__ == "__main__":
    main()
