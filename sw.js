const C = "doorstep-v26", PAL = "doorstep-palette";
const SHELL = ["./", "index.html", "manifest.webmanifest", "icon-192.png", "icon-512.png",
  "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js",
  "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css"];
self.addEventListener("install", e => { e.waitUntil(caches.open(C).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== C && k !== PAL).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
// The app tells this worker its background color (from the chosen palette) every time it opens or the palette changes.
const HEX = /^#[0-9a-f]{6}$/i;
self.addEventListener("message", e => {
  const bg = e.data && e.data.type === "palette" ? e.data.bg : "";
  if (HEX.test(bg || "")) e.waitUntil(caches.open(PAL).then(c => c.put("bg", new Response(bg))));
});
// Android colors the installed app's bottom bar and opening screen from the manifest's theme_color / background_color
// (not from the page), and re-reads the manifest about once a day. So the manifest Chrome gets carries this phone's palette color.
async function manifestWithPalette(req){
  let r = null;
  try { r = await fetch(req); if (r.ok){ const copy = r.clone(); caches.open(C).then(c => c.put("manifest.webmanifest", copy)); } } catch(e){}
  if (!r || !r.ok) r = await caches.match("manifest.webmanifest", { ignoreSearch: true });
  if (!r) return Response.error();
  try {
    const m = await r.clone().json(), saved = await (await caches.open(PAL)).match("bg"), bg = saved ? await saved.text() : "";
    if (HEX.test(bg)){ m.theme_color = bg; m.background_color = bg; }
    return new Response(JSON.stringify(m, null, 2), { headers: { "Content-Type": "application/manifest+json" } });
  } catch(e){ return r; }
}
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.hostname.endsWith("tile.openstreetmap.org")) return; // map tiles: network only
  if (u.origin === self.location.origin && u.pathname.endsWith("/manifest.webmanifest")){ e.respondWith(manifestWithPalette(e.request)); return; }
  // network first for the app page so updates arrive; cache fallback offline
  e.respondWith(fetch(e.request).then(r => { const copy = r.clone(); caches.open(C).then(c => c.put(e.request, copy)); return r; })
    .catch(() => caches.match(e.request).then(r => r || caches.match("index.html"))));
});
