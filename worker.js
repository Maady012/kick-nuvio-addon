const MANIFEST = {
  id: "community.kick.youtube",
  version: "1.1.0",
  name: "Kick - YouTube Archive",
  description: "Automated Kick VODs archived to YouTube for midfailyt",
  resources: ["catalog", "meta", "stream"],
  types: ["series"],
  catalogs: [
    {
      type: "series",
      id: "kick-youtube",
      name: "Kick Streams (YouTube Archive)"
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

const CACHE_TTL = 300; // 5 minutes - catalog only updates daily

function jsonResponse(data, status = 200, extraHeaders = {}) {
  const headers = new Headers(CORS_HEADERS);
  Object.entries(extraHeaders).forEach(([k, v]) => headers.set(k, v));
  return new Response(JSON.stringify(data), { status, headers });
}

async function getCatalog(env) {
  try {
    const res = await fetch(env.CATALOG_URL, {
      cf: { cacheTtl: CACHE_TTL, cacheEverything: true },
      headers: { "Accept": "application/json" }
    });
    if (!res.ok) {
      console.error(`Catalog fetch failed: ${res.status}`);
      return { episodes: [] };
    }
    return await res.json();
  } catch (err) {
    console.error(`Catalog fetch error: ${err}`);
    return { episodes: [] };
  }
}

function validateEpisode(ep) {
  return ep && typeof ep.episode === "number" && ep.youtube_id && typeof ep.youtube_id === "string";
}

export default {
  async fetch(request, env) {
    // Handle CORS preflight
    if (request.method === "OPTIONS") {
      return new Response(null, { headers: CORS_HEADERS });
    }

    const url = new URL(request.url);
    const path = decodeURIComponent(url.pathname);

    // Health check endpoint
    if (path === "/health" || path === "/healthz") {
      return jsonResponse({
        status: "ok",
        timestamp: new Date().toISOString(),
        version: MANIFEST.version,
        catalogUrl: env.CATALOG_URL ? "configured" : "missing"
      });
    }

    // Manifest
    if (path === "/manifest.json") {
      return jsonResponse(MANIFEST, 200, { "Cache-Control": "public, max-age=3600" });
    }

    // Catalog list
    if (path === "/catalog/series/kick-youtube.json") {
      return jsonResponse({
        metas: [{
          id: "kick:youtube",
          type: "series",
          name: "midfailyt (Kick VODs on YouTube)",
          poster: "https://kick.com/favicon.ico",
          description: "Automated Kick stream archive via YouTube"
        }]
      }, 200, { "Cache-Control": "public, max-age=3600" });
    }

    // Series meta (episodes list)
    if (path === "/meta/series/kick:youtube.json") {
      const catalog = await getCatalog(env);
      const videos = (catalog.episodes || [])
        .filter(validateEpisode)
        .map((ep) => ({
          id: `kick:youtube:1:${ep.episode}`,
          title: ep.title || `Episode ${ep.episode}`,
          season: 1,
          episode: ep.episode,
          released: ep.released || "",
          overview: ep.overview || ""
        }))
        .sort((a, b) => b.episode - a.episode); // Newest first

      return jsonResponse({
        meta: {
          id: "kick:youtube",
          type: "series",
          name: "midfailyt (Kick VODs on YouTube)",
          poster: "https://kick.com/favicon.ico",
          videos
        }
      }, 200, { "Cache-Control": `public, max-age=${CACHE_TTL}` });
    }

    // Stream endpoint - returns YouTube URL
    if (path.startsWith("/stream/series/")) {
      const id = path.replace("/stream/series/", "").replace(".json", "");
      const parts = id.split(":");

      if (parts.length < 4 || parts[0] !== "kick" || parts[1] !== "youtube") {
        return jsonResponse({ streams: [] }, 400);
      }

      const epNum = parseInt(parts[3], 10);
      if (isNaN(epNum)) {
        return jsonResponse({ streams: [] }, 400);
      }

      const catalog = await getCatalog(env);
      const ep = (catalog.episodes || []).find((e) => e.episode === epNum);

      if (!ep || !ep.youtube_id) {
        return jsonResponse({ streams: [] }, 404);
      }

      return jsonResponse({
        streams: [{
          name: "YouTube",
          title: `${ep.title}\nYouTube Stream (opens in YouTube app)`,
          url: `https://www.youtube.com/watch?v=${ep.youtube_id}`,
          behaviorHints: {
            notWebReady: true, // Opens in native YouTube app
            bingeGroup: `kick-youtube-${ep.season || 1}`
          }
        }]
      }, 200, { "Cache-Control": `public, max-age=${CACHE_TTL}` });
    }

    // Episode meta (single episode detail)
    if (path.startsWith("/meta/series/kick:youtube/")) {
      const id = path.replace("/meta/series/", "").replace(".json", "");
      const parts = id.split(":");

      if (parts.length < 4) {
        return jsonResponse({ error: "Invalid ID format" }, 400);
      }

      const epNum = parseInt(parts[3], 10);
      const catalog = await getCatalog(env);
      const ep = (catalog.episodes || []).find((e) => e.episode === epNum);

      if (!ep) {
        return jsonResponse({ error: "Episode not found" }, 404);
      }

      return jsonResponse({
        meta: {
          id: `kick:youtube:1:${ep.episode}`,
          type: "episode",
          name: ep.title || `Episode ${ep.episode}`,
          season: 1,
          episode: ep.episode,
          released: ep.released || "",
          overview: ep.overview || "",
          poster: `https://img.youtube.com/vi/${ep.youtube_id}/maxresdefault.jpg`,
          background: `https://img.youtube.com/vi/${ep.youtube_id}/maxresdefault.jpg`
        }
      }, 200, { "Cache-Control": `public, max-age=${CACHE_TTL}` });
    }

    return jsonResponse({ error: "Not found", path }, 404);
  },

  // Scheduled trigger - fires daily to ping GitHub Actions
  async scheduled(event, env, ctx) {
    if (!env.GITHUB_TOKEN) {
      console.error("Missing GITHUB_TOKEN secret");
      return;
    }

    try {
      const res = await fetch(
        "https://api.github.com/repos/Maady012/kick-youtube/actions/workflows/sync.yml/dispatches",
        {
          method: "POST",
          headers: {
            Authorization: `Bearer ${env.GITHUB_TOKEN}`,
            Accept: "application/vnd.github+json",
            "User-Agent": "kick-youtube-worker",
            "Content-Type": "application/json"
          },
          body: JSON.stringify({ ref: "main" })
        }
      );

      if (!res.ok) {
        const text = await res.text();
        console.error(`GitHub dispatch failed: ${res.status} ${text}`);
      } else {
        console.log("GitHub workflow_dispatch triggered successfully");
      }
    } catch (err) {
      console.error(`Scheduled trigger error: ${err}`);
    }
  }
};