const MANIFEST = {
  id: "community.kick.midfailyt",
  version: "1.0.0",
  name: "Kick - midfailyt",
  description: "Automated Kick VODs for midfailyt streamed via Google Drive",
  resources: ["catalog", "meta", "stream"],
  types: ["series"],
  catalogs: [
    {
      type: "series",
      id: "kick-midfailyt",
      name: "Kick Streams"
    }
  ],
  idPrefixes: ["kick:"]
};

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Range",
  "Content-Type": "application/json; charset=utf-8"
};

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: CORS_HEADERS });
}

async function getCatalog(env) {
  const res = await fetch(env.CATALOG_URL, { cf: { cacheTtl: 60 } });
  if (!res.ok) return { episodes: [] };
  return await res.json();
}

async function getGDriveAccessToken(env) {
  const res = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      client_id: env.GDRIVE_CLIENT_ID,
      client_secret: env.GDRIVE_CLIENT_SECRET,
      refresh_token: env.GDRIVE_REFRESH_TOKEN,
      grant_type: "refresh_token"
    })
  });
  const data = await res.json();
  return data.access_token;
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") {
      return new Response(null, { headers: CORS_HEADERS });
    }

    const url = new URL(request.url);
    const path = decodeURIComponent(url.pathname);

    if (path === "/manifest.json") {
      return jsonResponse(MANIFEST);
    }

    if (path === "/catalog/series/kick-midfailyt.json") {
      return jsonResponse({
        metas: [
          {
            id: "kick:midfailyt",
            type: "series",
            name: "midfailyt (Kick VODs)",
            poster: "https://kick.com/favicon.ico",
            description: "Automated Kick stream archive via Google Drive"
          }
        ]
      });
    }

    if (path === "/meta/series/kick:midfailyt.json") {
      const catalog = await getCatalog(env);
      const videos = (catalog.episodes || []).map((ep) => ({
        id: `kick:midfailyt:1:${ep.episode}`,
        title: ep.title,
        season: 1,
        episode: ep.episode,
        released: ep.released,
        overview: ep.overview || ""
      }));

      return jsonResponse({
        meta: {
          id: "kick:midfailyt",
          type: "series",
          name: "midfailyt (Kick VODs)",
          poster: "https://kick.com/favicon.ico",
          videos
        }
      });
    }

    if (path.startsWith("/stream/series/")) {
      const id = path.replace("/stream/series/", "").replace(".json", "");
      const parts = id.split(":");
      const epNum = parseInt(parts[3], 10);

      const catalog = await getCatalog(env);
      const ep = (catalog.episodes || []).find((e) => e.episode === epNum);

      if (!ep || !ep.fileId) {
        return jsonResponse({ streams: [] });
      }

      return jsonResponse({
        streams: [
          {
            name: "Google Drive",
            title: `${ep.title}\nDirect Cloud Stream`,
            url: `${url.origin}/proxy/${ep.fileId}`
          }
        ]
      });
    }

    if (path.startsWith("/proxy/")) {
      const fileId = path.replace("/proxy/", "").trim();
      if (!fileId) return jsonResponse({ error: "Missing fileId" }, 400);

      const token = await getGDriveAccessToken(env);
      const headers = new Headers({ Authorization: `Bearer ${token}` });
      const range = request.headers.get("Range");
      if (range) headers.set("Range", range);

      const driveRes = await fetch(
        `https://www.googleapis.com/drive/v3/files/${encodeURIComponent(fileId)}?alt=media`,
        { method: request.method, headers }
      );

      const respHeaders = new Headers(driveRes.headers);
      respHeaders.set("Access-Control-Allow-Origin", "*");
      return new Response(driveRes.body, {
        status: driveRes.status,
        headers: respHeaders
      });
    }

    return jsonResponse({ error: "Not found" }, 404);
  },

  async scheduled(event, env, ctx) {
    if (!env.GITHUB_TOKEN) {
      console.error("Missing GITHUB_TOKEN secret");
      return;
    }

    const res = await fetch(
      "https://api.github.com/repos/Maady012/kick-nuvio-addon/actions/workflows/sync.yml/dispatches",
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GITHUB_TOKEN}`,
          Accept: "application/vnd.github+json",
          "User-Agent": "kick-midfailyt-nuvio-worker",
          "Content-Type": "application/json"
        },
        body: JSON.stringify({ ref: "main" })
      }
    );

    if (!res.ok) {
      console.error(`GitHub dispatch failed: ${res.status} ${await res.text()}`);
    } else {
      console.log("GitHub workflow_dispatch triggered successfully");
    }
  }
};
