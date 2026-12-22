#!/usr/bin/env python3
"""
One-time helper: get a YouTube refresh token for the Kick->YouTube sync.

No external packages needed (uses only Python standard library).

Usage:
    python3 scripts/get_refresh_token.py

Steps:
  1. Paste your OAuth Client ID and Client Secret when asked.
  2. Open the printed link in your browser and approve access.
  3. The script catches the redirect on 127.0.0.1 and prints the refresh token.
  4. Optionally sets the GitHub secrets with `gh` if available.
"""

import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload "
    "https://www.googleapis.com/auth/youtube"
)
REDIRECT_PORT = 8123
REDIRECT_URI = f"http://127.0.0.1:{REDIRECT_PORT}"
TOKEN_FILE = os.path.expanduser("~/.kick_youtube_refresh_token")
REPO = "Maady012/kick-nuvio-addon"

_code = {"value": None, "error": None}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if "code" in q:
            _code["value"] = q["code"][0]
            body = (
                "<html><body style='font-family:sans-serif;padding:30px'>"
                "<h2>Done</h2><p>You can close this tab and go back to Termux.</p>"
                "</body></html>"
            )
        else:
            _code["error"] = q.get("error", ["unknown"])[0]
            body = (
                "<html><body style='font-family:sans-serif;padding:30px'>"
                f"<h2>Failed</h2><p>{_code['error']}</p>"
                "</body></html>"
            )
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def log_message(self, *args):
        pass


def ask(label, env_name):
    val = os.environ.get(env_name, "").strip()
    if not val:
        val = input(label).strip()
    if not val:
        print(f"Missing {label.strip()} - aborting.")
        sys.exit(1)
    return val


def open_url(url):
    for cmd in (
        ["termux-open-url", url],
        ["am", "start", "-a", "android.intent.action.VIEW", "-d", url],
        ["xdg-open", url],
    ):
        try:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except FileNotFoundError:
            continue
    return False


def exchange_code(client_id, client_secret, code):
    data = urllib.parse.urlencode(
        {
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    print("=" * 62)
    print(" YouTube refresh token helper")
    print("=" * 62)

    client_id = ask("Paste your OAuth Client ID: ", "YT_CLIENT_ID")
    client_secret = ask("Paste your OAuth Client Secret: ", "YT_CLIENT_SECRET")

    params = {
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPES,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
    }
    auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)

    print()
    print("1) Opening this link in your browser (or copy it manually):")
    print()
    print(auth_url)
    print()
    print("2) Sign in with the Google account that owns the YouTube channel.")
    print("   If you see 'Google hasn't verified this app', tap Advanced ->")
    print("   '(unsafe)' -> Continue. Then tap Allow on the permissions page.")
    print()
    open_url(auth_url)

    server = HTTPServer(("127.0.0.1", REDIRECT_PORT), Handler)
    print(f"Waiting for the redirect on {REDIRECT_URI} ...")
    while _code["value"] is None and _code["error"] is None:
        server.handle_request()
    server.server_close()

    if _code["error"]:
        print(f"Google returned an error: {_code['error']}")
        sys.exit(1)

    print("Got authorization code, exchanging for tokens...")
    tok = exchange_code(client_id, client_secret, _code["value"])
    refresh = tok.get("refresh_token")
    if not refresh:
        print("No refresh_token in response (did you already have a grant? try")
        print("removing the app at https://myaccount.google.com/permissions and rerun).")
        print(json.dumps({k: v for k, v in tok.items() if "token" not in k}, indent=2))
        sys.exit(1)

    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        f.write(refresh)
    os.chmod(TOKEN_FILE, 0o600)

    print()
    print("Refresh token obtained and saved (hidden file, owner-only).")
    print("Token preview: " + refresh[:6] + "..." + refresh[-4:])
    print()

    ans = input(f"Update GitHub secrets in {REPO} now using gh? [Y/n]: ").strip().lower()
    if ans not in ("n", "no"):
        try:
            subprocess.run(["gh", "secret", "set", "YOUTUBE_REFRESH_TOKEN", "-R", REPO], input=refresh.encode(), check=True)
            subprocess.run(["gh", "secret", "set", "YOUTUBE_CLIENT_ID", "-R", REPO], input=client_id.encode(), check=True)
            subprocess.run(["gh", "secret", "set", "YOUTUBE_CLIENT_SECRET", "-R", REPO], input=client_secret.encode(), check=True)
            print("GitHub secrets updated.")
        except Exception as e:
            print(f"Could not update secrets automatically: {e}")
            print(f"Set YOUTUBE_REFRESH_TOKEN manually from {TOKEN_FILE}")
    print("Done.")


if __name__ == "__main__":
    main()
