// Shared by the page script, the background worker and the popup.
var WDLP = (function () {
  const SITES = [
    ["Facebook", "(?:^|\\.)(?:facebook\\.com|fb\\.watch|fb\\.com|fb\\.gg)$"],
    ["Bilibili", "(?:^|\\.)(?:bilibili\\.com|bilibili\\.cn|b23\\.tv|bili2233\\.cn)$"],
    ["Bilibili (bilibili.tv)", "(?:^|\\.)bilibili\\.tv$"],
    ["LokLok", "(?:^|\\.)loklok\\.(?:com|tv|app|cc)$"],
    ["Instagram", "(?:^|\\.)(?:instagram\\.com|instagr\\.am)$"],
    ["TikTok", "(?:^|\\.)(?:tiktok\\.com|vm\\.tiktok\\.com)$"],
    ["X / Twitter", "(?:^|\\.)(?:twitter\\.com|x\\.com|t\\.co)$"],
    ["Reddit", "(?:^|\\.)(?:reddit\\.com|redd\\.it|v\\.redd\\.it)$"],
    ["Vimeo", "(?:^|\\.)vimeo\\.com$"],
    ["Dailymotion", "(?:^|\\.)(?:dailymotion\\.com|dai\\.ly)$"],
    ["Twitch", "(?:^|\\.)twitch\\.tv$"],
    ["SoundCloud", "(?:^|\\.)soundcloud\\.com$"],
    ["Niconico", "(?:^|\\.)(?:nicovideo\\.jp|nico\\.ms)$"],
    ["VK", "(?:^|\\.)(?:vk\\.com|vk\\.ru|vkvideo\\.ru)$"],
    ["HIDIVE", "(?:^|\\.)hidive\\.com$"],
    ["Animation Digital Network", "(?:^|\\.)animationdigitalnetwork\\.(?:com|fr|de)$"],
    ["ABEMA", "(?:^|\\.)(?:abema\\.tv|abema\\.app)$"],
    ["TVer", "(?:^|\\.)tver\\.jp$"],
    ["Tubi", "(?:^|\\.)tubitv\\.com$"],
    ["Pluto TV", "(?:^|\\.)pluto\\.tv$"],
    ["Internet Archive", "(?:^|\\.)archive\\.org$"],
    ["YouTube", "(?:^|\\.)(?:youtube\\.com|youtu\\.be|youtube-nocookie\\.com)$"]
  ].map(([name, host]) => ({ name, host }));
  let sites = SITES.map(s => ({ name: s.name, re: new RegExp(s.host, "i") }));
  const STREAM = /\.(?:m3u8|mpd)(?:[?#]|$)/i;
  const MEDIA = /\.(?:mp4|m4v|webm|mkv|mov|mp3|m4a|aac|flac|ogg|opus|wav)(?:[?#]|$)/i;

  function setSites(list) {   // the app's own list (kept in sync whenever the popup talks to the app)
    try {
      const out = list.map(s => ({ name: s.name, re: new RegExp(s.host, "i") }));
      if (out.length) sites = out;
    } catch (e) {}
  }
  function parse(u) { try { return new URL(u); } catch (e) { return null; } }
  // http(s) only, and never a link with a user name / password in it. (Links that point at this PC or the local
  // network are refused by the Windows-DLP app itself unless the person allowed them there.)
  function isHttp(u) {
    const p = parse(u);
    return !!p && (p.protocol === "http:" || p.protocol === "https:") && !p.username && !p.password;
  }
  function site(u) {
    const p = parse(u); if (!p) return null;
    const h = p.hostname.toLowerCase();
    const hit = sites.find(s => s.re.test(h));
    if (!hit && !SITES.some(s => s.name === "YouTube" && new RegExp(s.host, "i").test(h))) return null;
    return hit ? hit.name : "YouTube";
  }
  function kindOf(u) { return STREAM.test(u) ? "stream" : MEDIA.test(u) ? "media" : ""; }
  function playlist(u) {
    const p = parse(u); if (!p) return false;
    const h = p.hostname.toLowerCase(), path = p.pathname;
    if (/youtube\.com$/.test(h)) return p.searchParams.has("list") || path === "/playlist";
    if (/soundcloud\.com$/.test(h)) return /\/sets\//.test(path);
    if (/vimeo\.com$/.test(h)) return /\/(?:showcase|album|channels)\//.test(path);
    if (/dailymotion\.com$/.test(h)) return /\/playlist\//.test(path);
    if (/bilibili\.com$/.test(h)) return /\/(?:medialist|favlist)|\/list\//.test(path) || p.searchParams.has("p");
    return false;
  }
  function short(u, n) { n = n || 70; return u.length > n ? u.slice(0, n - 1) + "…" : u; }

  // ---------- what gets sent ----------
  // Every row the popup lists has a kind:
  //   page     a page of a site the app knows (yt-dlp finds the video itself)     embed   an embedded player
  //   media    a video / audio file                                               stream  an .m3u8 / .mpd manifest
  //   webpage  a page of an unknown site                                          link / tab  from the other two views
  // A manifest only lists the pieces of a video the page itself already gives: when the page link, the player or the
  // file is sent, a manifest of the same video is a duplicate (the app would download the video twice).
  const KINDS = ["page", "webpage", "embed", "media", "stream", "link", "tab"];
  function isPrimary(r) { return r.kind === "page" || r.kind === "embed" || r.kind === "media"; }
  function isManifest(r) { return r.kind === "stream"; }

  // Order of preference for the ONE row that is ticked when the popup opens.
  function rankOf(r) {
    if (r.drm) return 99;
    return { page: 0, embed: 1, media: 2, stream: 3, webpage: 4 }[r.kind] ?? 9;
  }
  // Ticks exactly one row - the best way to get the video - and unticks the rest. Returns that row (or null).
  // Order: a known site's page, an embedded player, a media file, and only when nothing else exists a manifest.
  function pickDefault(rows) {
    rows.forEach(r => { r.on = false; });
    let best = null;
    rows.forEach(r => {
      if (r.drm || rankOf(r) >= 4) return;        // an unknown-site page is never ticked for the person
      if (!best || rankOf(r) < rankOf(best) || (rankOf(r) === rankOf(best) && (r.ts || 0) > (best.ts || 0))) best = r;
    });
    if (best) best.on = true;
    return best;
  }
  // Ticking a row replaces the selection (unless the person chose "Pick several").
  function selectExclusive(rows, target) {
    rows.forEach(r => { r.on = r === target; });
  }
  // Last check before sending: manifests are left out when the video itself is also being sent.
  function dropRedundant(sel) {
    if (!sel.some(isPrimary)) return { send: sel.slice(), dropped: [] };
    return { send: sel.filter(r => !isManifest(r)), dropped: sel.filter(isManifest) };
  }
  function makeRow(o) {
    return Object.assign({ url: "", title: "", tag: "", kind: "", conf: "low", referer: "", playlist: false, plist: false,
                           drm: false, ts: 0, on: false }, o);
  }
  // The rows of the "This page" view. tab = {url, title}; data = what the background worker saw (streams, drm);
  // scan = what the page script found (items, drm). Best way first, manifests last, exactly ONE row ticked.
  function buildPageRows(tab, data, scan) {
    data = data || { streams: [] };
    const out = [], seen = new Set();
    const push = r => { if (!seen.has(r.url)) { seen.add(r.url); out.push(makeRow(r)); } };
    if (isHttp(tab.url)) {
      const s = site(tab.url);
      push({ url: tab.url, title: tab.title || tab.url, tag: s || "Page", kind: s ? "page" : "webpage", conf: s ? "high" : "low",
             plist: playlist(tab.url), note: s ? "" : "Unknown site - press Check to ask yt-dlp." });
    }
    (data.streams || []).forEach(st => push({
      url: st.url, title: st.kind === "stream" ? "Stream manifest (" + (/\.mpd/i.test(st.url) ? "DASH" : "HLS") + ")" : "Media file",
      tag: st.kind === "stream" ? "Manifest" : "Media", kind: st.kind === "stream" ? "stream" : "media", conf: "high",
      referer: st.referer || tab.url, ts: st.ts, drm: !!st.drm }));
    ((scan && scan.items) || []).forEach(i => {
      const kind = i.type === "embed" ? "embed" : kindOf(i.url) === "stream" ? "stream" : "media";
      push({ url: i.url, title: i.label || i.type, tag: kind === "embed" ? "Embed" : kind === "stream" ? "Manifest" : "Media",
             kind, conf: i.conf, referer: tab.url, plist: playlist(i.url) });
    });
    out.sort((a, b) => rankOf(a) - rankOf(b) || (b.ts || 0) - (a.ts || 0));
    pickDefault(out);
    if (data.drm || (scan && scan.drm)) out.drmNote = "Protected (DRM) video detected on this page. Protected streams cannot be downloaded.";
    return out;
  }
  // What goes to the helper for the rows that were chosen.
  function sendItems(sel) {
    return sel.map(r => ({ url: r.url, referer: r.referer, kind: KINDS.includes(r.kind) ? r.kind : "",
                           title: r.title && r.title !== r.url ? r.title.slice(0, 200) : "", playlist: r.playlist }));
  }
  return { makeRow, buildPageRows, sendItems, setSites, site, kindOf, playlist, isHttp, short, STREAM, MEDIA, KINDS, isPrimary, isManifest, rankOf, pickDefault,
           selectExclusive, dropRedundant };
})();
