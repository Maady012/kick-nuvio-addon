const MANIFEST = {
  id: "community.kick.midfailyt",
  version: "1.0.0",
  name: "Kick - midfailyt",
  description: "Automated Kick VODs for midfailyt streamed via TorBox",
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
  "Access-Control-Allow-Methods": "GET, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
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
            description: "Automated 1-week Kick stream archive via TorBox"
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

      if (!ep || !ep.streamUrl) {
        return jsonResponse({ streams: [] });
      }

      return jsonResponse({
        streams: [
          {
            name: "TorBox",
            title: `${ep.title}\nDirect Cloud Stream`,
            url: ep.streamUrl
          }
        ]
      });
    }

    return jsonResponse({ error: "Not found" }, 404);
  }
};
