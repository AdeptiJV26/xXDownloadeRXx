// Runs in every page. It only READS the page and answers the extension itself: nothing is sent anywhere.
(function () {
  if (window.__wdlpLoaded) return;
  window.__wdlpLoaded = true;
  const abs = u => { try { return new URL(u, location.href).href; } catch (e) { return ""; } };
  const ok = u => /^https?:/i.test(u);

  function embedUrl(u) {   // turn an embedded player into the page address yt-dlp understands
    let m = u.match(/youtube(?:-nocookie)?\.com\/embed\/([\w-]{6,})/i);
    if (m) return "https://www.youtube.com/watch?v=" + m[1];
    m = u.match(/player\.vimeo\.com\/video\/(\d+)/i);
    if (m) return "https://vimeo.com/" + m[1];
    m = u.match(/dailymotion\.com\/embed\/video\/(\w+)/i);
    if (m) return "https://www.dailymotion.com/video/" + m[1];
    m = u.match(/player\.bilibili\.com\/player\.html\?.*?bvid=(BV\w+)/i);
    if (m) return "https://www.bilibili.com/video/" + m[1];
    return "";
  }

  function collect(full) {
    const items = [], seen = new Set();
    const add = (url, type, conf, label) => {
      url = abs(url);
      if (!ok(url) || seen.has(url)) return;
      seen.add(url);
      items.push({ url, type, conf, label: label || "" });
    };
    let drm = false, blob = false;
    document.querySelectorAll("video, audio").forEach(el => {
      try { if (el.mediaKeys) drm = true; } catch (e) {}
      const src = el.currentSrc || el.src || "";
      if (/^blob:/i.test(src)) blob = true;
      else if (src) add(src, "media", WDLP.kindOf(abs(src)) ? "high" : "medium", el.tagName.toLowerCase());
      el.querySelectorAll("source[src]").forEach(s => add(s.src, "media", WDLP.kindOf(abs(s.src)) ? "high" : "medium", "source"));
    });
    document.querySelectorAll('meta[property^="og:video"], meta[property^="og:audio"], meta[name="twitter:player:stream"]').forEach(m => {
      const c = m.getAttribute("content") || "";
      if (/^https?:/i.test(c) && !/\.(?:html?|php)(?:[?#]|$)/i.test(c)) add(c, "meta", WDLP.kindOf(c) ? "high" : "medium", "og:video");
    });
    document.querySelectorAll("iframe[src]").forEach(f => {
      const e = embedUrl(f.src);
      if (e) add(e, "embed", "high", "embedded player");
    });
    const links = [];
    if (full) {
      const ls = new Set();
      document.querySelectorAll("a[href]").forEach(a => {
        const u = abs(a.getAttribute("href"));
        if (!ok(u) || ls.has(u) || ls.size >= 2000) return;
        ls.add(u);
        links.push({ url: u, text: (a.textContent || a.title || "").trim().replace(/\s+/g, " ").slice(0, 100) });
      });
    } else {
      document.querySelectorAll("a[href]").forEach(a => {
        const u = abs(a.getAttribute("href"));
        if (ok(u) && WDLP.kindOf(u)) add(u, "link", "high", (a.textContent || "").trim().slice(0, 60));
      });
    }
    return { page: location.href, title: document.title || "", items: items.slice(0, 60), links, drm, blob };
  }

  function report() {
    try { chrome.runtime.sendMessage({ type: "summary", data: collect(false) }); } catch (e) {}
  }
  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (msg && msg.type === "scan") { reply(collect(!!msg.full)); }
  });
  report();
  setTimeout(report, 3500);   // players that appear a little later
})();
