# Kick → YouTube Archive (Stremio Addon)

Automatically archives Kick VODs from `midfailyt` to YouTube (Private) and serves them via a Stremio addon.

## 🏗 Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Kick      │────▶│  GitHub     │────▶│  YouTube    │────▶│  Cloudflare │
│   API       │     │  Actions    │     │  (Private)  │     │  Worker     │
└─────────────┘     └─────────────┘     └─────────────┘     └─────────────┘
                           │                    │                    │
                           ▼                    ▼                    ▼
                      catalog.json         Video files           Stremio
                      (metadata)           + thumbnails          Addon
```

## 📁 Project Structure

```
kick-youtube/
├── worker.js                    # Cloudflare Worker (Stremio addon)
├── wrangler.toml               # Worker config
├── catalog.json                # Episode metadata (auto-updated)
├── scripts/
│   └── sync_kick.py            # Main sync script
├── .github/workflows/
│   ├── sync.yml                # Daily sync (3 AM IST)
│   └── deploy-worker.yml       # Worker deploy on push
└── README.md
```

## 🔐 Required Secrets (GitHub Repository Settings → Secrets)

| Secret | Description | Required |
|--------|-------------|----------|
| `YOUTUBE_CLIENT_ID` | OAuth2 client ID from Google Cloud Console | ✅ |
| `YOUTUBE_CLIENT_SECRET` | OAuth2 client secret | ✅ |
| `YOUTUBE_REFRESH_TOKEN` | Long-lived refresh token (see setup below) | ✅ |
| `CLOUDFLARE_API_TOKEN` | Cloudflare API token with Workers permissions | ✅ |
| `CLOUDFLARE_ACCOUNT_ID` | Your Cloudflare account ID (for health check) | ✅ |
| `GH_PAT` | GitHub Personal Access Token (repo scope) | ✅ |
| `TELEGRAM_BOT_TOKEN` | Bot token from @BotFather | Optional |
| `TELEGRAM_CHAT_ID` | Your chat ID (get from @userinfobot) | Optional |

### Getting YouTube Refresh Token

```bash
# 1. Create OAuth2 credentials in Google Cloud Console
# 2. Run locally to get refresh token:
python3 -c "
from google_auth_oauthlib.flow import InstalledAppFlow
flow = InstalledAppFlow.from_client_secrets_file(
    'client_secret.json',
    scopes=['https://www.googleapis.com/auth/youtube.upload',
            'https://www.googleapis.com/auth/youtube']
)
creds = flow.run_local_server(port=0)
print('Refresh token:', creds.refresh_token)
"
```

## 🚀 Deployment

### 1. Push to GitHub

```bash
cd kick-youtube
git init
git add .
git commit -m "Initial commit"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/kick-youtube.git
git push -u origin main
```

### 2. Add Secrets

Go to **GitHub Repo → Settings → Secrets and variables → Actions → New repository secret**

### 3. Deploy Worker

The worker deploys automatically on push to `main` (when `worker.js` or `wrangler.toml` changes).

Or manually:
```bash
npx wrangler deploy
```

### 4. Verify

- **Worker health**: `https://kick-youtube.<account-id>.workers.dev/health`
- **Manifest**: `https://kick-youtube.<account-id>.workers.dev/manifest.json`
- **Catalog**: `https://kick-youtube.<account-id>.workers.dev/catalog/series/kick-youtube.json`

## 📺 Using in Stremio

1. Open Stremio → Addons → Community Addons
2. Search for "Kick - YouTube Archive" or add manually:
   ```
   https://kick-youtube.<account-id>.workers.dev/manifest.json
   ```
3. Install → Go to Series → "Kick Streams (YouTube Archive)"
4. Click any episode → Opens in YouTube app (mobile) or YouTube.com (desktop)

## ⚙️ Configuration

### Sync Schedule

Edit `.github/workflows/sync.yml`:
```yaml
on:
  schedule:
    - cron: "30 21 * * *"  # 3:00 AM IST (21:30 UTC)
```

### Max VODs per Run

Edit `scripts/sync_kick.py`:
```python
MAX_FETCH_VODS = 20  # Increase if catching up
```

### Start From Specific VOD

Edit `scripts/sync_kick.py`:
```python
START_FROM_UUID = "01a26519-b3e8-7229-94da-2407b98f621e"  # Set to None to disable
```

## 📊 Monitoring

- **GitHub Actions**: Check workflow runs for sync status
- **Artifacts**: Download `sync.log` from failed runs (30-day retention)
- **Telegram**: Real-time notifications for uploads/failures
- **Worker logs**: Cloudflare Dashboard → Workers → Logs

## 🔧 Local Testing

```bash
# Install deps
pip install -U yt-dlp google-api-python-client google-auth

# Set env vars
export YOUTUBE_CLIENT_ID=...
export YOUTUBE_CLIENT_SECRET=...
export YOUTUBE_REFRESH_TOKEN=...
export TELEGRAM_BOT_TOKEN=...  # optional
export TELEGRAM_CHAT_ID=...    # optional

# Run sync
python3 scripts/sync_kick.py

# Test worker locally
npx wrangler dev
```

## 🐛 Troubleshooting

| Issue | Solution |
|-------|----------|
| "Quota exceeded" | Wait 24h, or request quota increase in Google Cloud Console |
| "Video unavailable" | VOD may be deleted/private on Kick; script skips automatically |
| "Worker returns 404" | Check `CATALOG_URL` in wrangler.toml matches GitHub raw URL |
| "Stremio shows no episodes" | Verify manifest.json loads, check browser console for CORS errors |
| "Upload fails" | Check YouTube API quotas, ensure refresh token is valid |

## 📝 License

MIT License - Feel free to fork and adapt for other channels.

---

**Built for midfailyt's GTAV Flex RP streams** 🎮🚗