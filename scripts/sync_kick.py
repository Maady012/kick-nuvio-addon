import json
import os
import subprocess
import urllib.request

CHANNEL = "midfailyt"
CATALOG_FILE = "catalog.json"
MAX_FETCH_VODS = 15
# Default: 80% of 15 GB free Google Drive = 12 GB (override via MAX_STORAGE_GB env var)
MAX_STORAGE_BYTES = int(float(os.environ.get("MAX_STORAGE_GB", "12")) * (1024 ** 3))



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


def main():
    catalog = load_catalog()
    existing_ids = {ep["vod_id"] for ep in catalog["episodes"]}
    next_ep = max((ep["episode"] for ep in catalog["episodes"]), default=0) + 1

    vods = fetch_vods()[:MAX_FETCH_VODS]
    # Process oldest-to-newest so episode numbers increment naturally
    for vod in reversed(vods):
        vod_id = str(vod.get("id") or vod.get("uuid"))
        if vod_id in existing_ids:
            continue

        vod_uuid = (vod.get("video") or {}).get("uuid")
        source_url = vod.get("source")
        if not source_url and vod_uuid:
            vod_page = f"https://kick.com/{CHANNEL}/videos/{vod_uuid}"
            res = subprocess.run(
                ["yt-dlp", "-g", vod_page],
                capture_output=True,
                text=True,
            )
            if res.returncode == 0 and res.stdout.strip():
                source_url = res.stdout.strip().splitlines()[0]
        if not source_url:
            continue

        title = vod.get("session_title") or f"Kick Stream {vod_id}"
        released = vod.get("created_at", "")[:10]
        filename = f"Kick_Streams_S01E{next_ep:02d}_{vod_id}.mp4"
        local_path = f"/tmp/{filename}"

        print(f"Downloading & remuxing {title} -> {filename}")
        vod_page = f"https://kick.com/{CHANNEL}/videos/{vod_uuid}" if vod_uuid else source_url
        subprocess.run(
            [
                "yt-dlp",
                "-N", "16",
                "--remux-video", "mp4",
                "--postprocessor-args", "ffmpeg:-movflags +faststart",
                "-o", local_path,
                vod_page,
            ],
            check=True,
        )

        remote_path = f"gdrive:Kick Streams/Season 01/{filename}"
        print(f"Uploading to {remote_path}")
        subprocess.run(["rclone", "copyto", local_path, remote_path], check=True)
        size_bytes = os.path.getsize(local_path)
        os.remove(local_path)

        ls_res = subprocess.run(
            ["rclone", "lsjson", remote_path],
            capture_output=True,
            text=True,
            check=True,
        )
        file_info = json.loads(ls_res.stdout)
        file_id = file_info[0]["ID"]

        catalog["episodes"].append({
            "episode": next_ep,
            "vod_id": vod_id,
            "title": f"E{next_ep:02d} - {title}",
            "released": f"{released}T00:00:00.000Z" if released else "",
            "overview": f"Archived from kick.com/{CHANNEL} on {released}",
            "size_bytes": size_bytes,
            "filename": filename,
            "fileId": file_id,
        })
        next_ep += 1

    # Keep total archived size under MAX_STORAGE_BYTES by deleting oldest episodes
    total_bytes = sum(ep.get("size_bytes", 0) for ep in catalog["episodes"])
    while total_bytes > MAX_STORAGE_BYTES and len(catalog["episodes"]) > 1:
        old_ep = catalog["episodes"].pop(0)
        total_bytes -= old_ep.get("size_bytes", 0)
        old_file = old_ep.get("filename") or old_ep.get("streamUrl", "").split("/")[-1]
        if old_file:
            subprocess.run(
                ["rclone", "deletefile", f"gdrive:Kick Streams/Season 01/{old_file}"],
                check=False,
            )
    save_catalog(catalog)


if __name__ == "__main__":
    main()
