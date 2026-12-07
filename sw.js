const C = "doorstep-v29", PAL = "doorstep-palette", DATA = "doorstep-data", NAMES = "doorstep-names";
// C: the app itself (replaced with each version). DATA: neighborhood (Census) files, kept across updates so the
// Smart Map works with no signal right after an update. PAL: this phone's palette color for the manifest.
const LEAFLET = ["https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js",
  "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css"];
const SHELL = ["./", "index.html", "manifest.webmanifest", "icon-192.png", "icon-512.png"].concat(LEAFLET);
const DATA_START = ["census.json", "bg/meta.json", "bg/index.json", "bg-jax.json"];
self.addEventListener("install", e => { e.waitUntil((async () => {
  const c = await caches.open(C); await c.addAll(SHELL);
  // neighborhood data: fetched now if missing (never blocks the update if there's no signal)
  try { const d = await caches.open(DATA); for (const u of DATA_START){ if (!(await d.match(u, { ignoreSearch: true }))){ const r = await fetch(u); if (r.ok) await d.put(u, r); } } } catch(e){}
  await self.skipWaiting();
})()); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== C && k !== PAL && k !== DATA && k !== NAMES).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
// The app tells this worker its background color (from the chosen palette) every time it opens or the palette changes,
// and keeps a small summary of the week here so the Sunday report notification can show the numbers.
const HEX = /^#[0-9a-f]{6}$/i;
self.addEventListener("message", e => {
  const m = e.data || {};
  if (m.type === "palette" && HEX.test(m.bg || "")) e.waitUntil(caches.open(PAL).then(c => c.put("bg", new Response(m.bg))));
  if (m.type === "week" && m.week) e.waitUntil(caches.open(PAL).then(c => c.put("week", new Response(JSON.stringify(m.week)))));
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
// network, but give up after ms (one bar of signal can hang for a long time)
function timed(req, ms){ return new Promise((ok, no) => { const t = setTimeout(() => no(new Error("slow")), ms); fetch(req).then(r => { clearTimeout(t); ok(r); }, e => { clearTimeout(t); no(e); }); }); }
const keep = (cache, req, r) => { if (r && r.ok) { const copy = r.clone(); caches.open(cache).then(c => c.put(req, copy)); } return r; };
self.addEventListener("fetch", e => {
  const req = e.request, u = new URL(req.url);
  if (req.method !== "GET") return;
  if (u.origin !== self.location.origin){
    // the pinned Leaflet files never change: from the phone first
    if (LEAFLET.includes(req.url)) e.respondWith(caches.match(req).then(r => r || fetch(req).then(r2 => keep(C, req, r2))));
    return;   // map tiles, address lookups, Google: straight to the network, never stored
  }
  if (u.pathname.endsWith("/manifest.webmanifest")){ e.respondWith(manifestWithPalette(req)); return; }
  if (u.pathname.endsWith(".json")){
    const isIndex = u.pathname.endsWith("/census.json") || u.pathname.endsWith("/bg/meta.json");
    if (isIndex){   // which Census years exist: network if it answers quickly, else what the phone has
      e.respondWith(timed(req, 4000).then(r => r.ok ? keep(DATA, req, r) : r)
        .catch(() => caches.open(DATA).then(c => c.match(req, { ignoreSearch: true })).then(r => r || Response.error())));
      return;
    }
    // neighborhood files: from the phone if it has them (fast, works offline), refreshed in the background
    e.respondWith(caches.open(DATA).then(async c => {
      const have = await c.match(req, { ignoreSearch: true });
      const fresh = fetch(req).then(r => { if (r.ok) c.put(req, r.clone()); return r; });
      if (have){ e.waitUntil(fresh.catch(() => {})); return have; }
      return fresh;
    }));
    return;
  }
  // the app page: network if it answers within 3 seconds (so updates arrive), else the copy on the phone
  const page = req.mode === "navigate" || u.pathname.endsWith("/") || u.pathname.endsWith("/index.html");
  if (page){
    e.respondWith((async () => {
      const net = fetch(req).then(r => keep(C, "index.html", r));
      try { return await Promise.race([net, new Promise((_, no) => setTimeout(() => no(new Error("slow")), 3000))]); }
      catch(err){ const c = await caches.match("index.html"); if (c){ e.waitUntil(net.catch(() => {})); return c; } return net; }
    })());
    return;
  }
  e.respondWith(fetch(req).then(r => keep(C, req, r)).catch(() => caches.match(req, { ignoreSearch: true }).then(r => r || Response.error())));
});
// Sunday report: the scheduled job only sends a wake-up. The numbers come from this phone (the "week" summary the app keeps here).
self.addEventListener("push", e => { e.waitUntil((async () => {
  let w = null; try { const r = await (await caches.open(PAL)).match("week"); w = r ? await r.json() : null; } catch(err){}
  // only this week's numbers (Monday to now); an older summary means the app wasn't opened this week
  const d = new Date(), mon = new Date(d.getFullYear(), d.getMonth(), d.getDate() - ((d.getDay() + 6) % 7)).getTime();
  if (w && w.weekStart !== mon) w = { doors: 0, talks: 0, appts: 0, sales: 0, money: 0, hrs: 0 };
  let body = w ? `${w.doors} door${w.doors === 1 ? "" : "s"} · ${w.talks} conversation${w.talks === 1 ? "" : "s"} · ${w.appts} appointment${w.appts === 1 ? "" : "s"} · ${w.sales} sale${w.sales === 1 ? "" : "s"} · $${Math.round(w.money).toLocaleString("en-US")} commission · ${w.hrs} h` : "Tap to see your week.";
  body += " · Tap to back up.";
  await self.registration.showNotification("Your week in Doorstep", { body, icon: "icon-192.png", badge: "icon-192.png", tag: "weekly", data: { url: "./?report=week" },
    actions: [{ action: "backup", title: "Back up now" }] });
})()); });
self.addEventListener("notificationclick", e => { e.notification.close(); e.waitUntil((async () => {
  const backup = e.action === "backup", url = ((e.notification.data && e.notification.data.url) || "./") + (backup ? "&backup=1" : "");
  const all = await clients.matchAll({ type: "window", includeUncontrolled: true });
  for (const c of all){ if ("focus" in c){ await c.focus(); if (e.notification.tag === "weekly") c.postMessage({ type: "showWeek", backup }); return; } }
  await clients.openWindow(url);
})()); });
