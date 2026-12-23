importScripts("common.js");
const HOST = "com.windlp.host";
const DRM_URL = /widevine|playready|fairplay|\/drm\/|license(?:server|\.)|\/licen[sc]e(?:\?|\/|$)|\.drm\./i;
const SEGMENT = /\.(?:ts|m4s|m4f|cmfv|cmfa|aac|vtt|srt|key)(?:[?#]|$)/i;
const COLORS = { high: "#1a9c4b", medium: "#c98a00", drm: "#c62f2f" };
const queues = new Map();

// ---------- per-tab data (kept in session storage because the worker is shut down when idle) ----------
function withTab(tabId, fn) {
  const prev = queues.get(tabId) || Promise.resolve();
  const next = prev.then(async () => {
    const k = "tab" + tabId;
    const cur = (await chrome.storage.session.get(k))[k] || { url: "", streams: [], page: null, drm: false };
    const out = (await fn(cur)) || cur;
    await chrome.storage.session.set({ [k]: out });
    return out;
  }).catch(() => {});
  queues.set(tabId, next);
  return next;
}
async function loadSites() {
  const { info } = await chrome.storage.local.get("info");
  if (info && info.sites) WDLP.setSites(info.sites);
}

// ---------- badge ----------
function summarize(t) {
  const items = [];
  if (t.url && WDLP.isHttp(t.url) && WDLP.site(t.url)) items.push("high");
  t.streams.forEach(s => items.push(s.drm ? "drm" : "high"));
  if (t.page) t.page.items.forEach(i => { if (!t.streams.some(s => s.url === i.url)) items.push(i.conf); });
  const good = items.filter(c => c === "high" || c === "medium");
  const drm = t.drm || items.includes("drm") || (t.page && t.page.drm);
  return { count: good.length, high: good.includes("high"), drm };
}
async function paint(tabId, t) {
  try {
    const s = summarize(t);
    let text = s.count ? String(s.count) : "", color = s.high ? COLORS.high : COLORS.medium;
    if (s.drm && !s.count) { text = "DRM"; color = COLORS.drm; }
    else if (s.drm) color = COLORS.drm;
    await chrome.action.setBadgeText({ tabId, text });
    await chrome.action.setBadgeBackgroundColor({ tabId, color });
    await chrome.action.setTitle({ tabId, title: s.drm ? "Windows-DLP - protected (DRM) video detected" :
      s.count ? `Windows-DLP - ${s.count} downloadable item(s) found` : "Windows-DLP" });
  } catch (e) {}
}
const refresh = tabId => withTab(tabId, t => { paint(tabId, t); return t; });

// ---------- stream detection (observes only; never blocks or changes a request) ----------
function remember(tabId, url, kind, referer, ct) {
  if (tabId < 0) return;
  withTab(tabId, async t => {
    const key = url.split("?")[0];
    if (t.streams.some(s => s.url.split("?")[0] === key)) return t;
    const entry = { url, kind, referer: referer || t.url || "", ts: Date.now(), ct: ct || "" };
    t.streams.push(entry);
    if (t.streams.length > 30) t.streams.shift();
    const { settings } = await chrome.storage.local.get("settings");
    if (kind === "stream" && (!settings || settings.inspectDrm !== false)) entry.drm = await inspect(url, entry.referer);
    paint(tabId, t);
    return t;
  });
}
async function inspect(url, referer) {   // one small GET of the manifest to spot DRM; failure just means "unknown"
  try {
    const ctl = new AbortController(); setTimeout(() => ctl.abort(), 4000);
    const r = await fetch(url, { signal: ctl.signal, credentials: "omit" });
    const txt = (await r.text()).slice(0, 300000);
    return /edef8ba9-79d6-4ace-a3c8-27dcd51d21ed|9a04f079-9840-4286-ab92-e65be0885f95|94ce86fb-07ff-4f43-adb8-93d2fa968ca2/i.test(txt) ||
      /#EXT-X-(?:SESSION-)?KEY:[^\n]*(?:KEYFORMAT="(?:com\.apple\.streamingkeydelivery|com\.microsoft\.playready|urn:uuid:edef8ba9)|skd:\/\/)/i.test(txt);
  } catch (e) { return false; }
}
const seenHeaders = new Map();
chrome.webRequest.onSendHeaders.addListener(d => {
  const ref = (d.requestHeaders || []).find(h => h.name.toLowerCase() === "referer");
  if (ref) seenHeaders.set(d.requestId, ref.value);
  if (seenHeaders.size > 400) seenHeaders.delete(seenHeaders.keys().next().value);
  if (d.tabId < 0) return;
  if (WDLP.STREAM.test(d.url)) remember(d.tabId, d.url, "stream", ref && ref.value);
  else if (DRM_URL.test(d.url) && d.method === "POST") withTab(d.tabId, t => { t.drm = true; paint(d.tabId, t); return t; });
}, { urls: ["<all_urls>"], types: ["xmlhttprequest", "media", "other"] }, ["requestHeaders", "extraHeaders"]);

chrome.webRequest.onHeadersReceived.addListener(d => {
  if (d.tabId < 0 || d.statusCode >= 400 || SEGMENT.test(d.url) || WDLP.STREAM.test(d.url)) return;
  const h = n => ((d.responseHeaders || []).find(x => x.name.toLowerCase() === n) || {}).value || "";
  const ct = h("content-type").toLowerCase();
  const size = parseInt((h("content-range").match(/\/(\d+)$/) || [])[1] || h("content-length") || "0", 10);
  const ref = seenHeaders.get(d.requestId);
  if (/mpegurl|dash\+xml/.test(ct)) remember(d.tabId, d.url, "stream", ref, ct);
  else if (/^(?:video|audio)\//.test(ct) && size >= 1048576) remember(d.tabId, d.url, "media", ref, ct);
}, { urls: ["<all_urls>"], types: ["xmlhttprequest", "media", "other"] }, ["responseHeaders", "extraHeaders"]);

chrome.webRequest.onBeforeRequest.addListener(d => {          // a new page: forget what the old one had
  if (d.tabId >= 0) withTab(d.tabId, () => ({ url: d.url, streams: [], page: null, drm: false }));
}, { urls: ["<all_urls>"], types: ["main_frame"] });

chrome.tabs.onUpdated.addListener((id, ch, tab) => {
  if (ch.status === "complete" || ch.url) withTab(id, t => { if (tab.url) t.url = tab.url; paint(id, t); return t; });
});
chrome.tabs.onRemoved.addListener(id => chrome.storage.session.remove("tab" + id));

// ---------- messages ----------
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.type === "summary" && sender.tab && sender.frameId === 0) {
    withTab(sender.tab.id, t => { t.page = msg.data; t.url = sender.tab.url || t.url; paint(sender.tab.id, t); return t; });
  } else if (msg.type === "tabdata") {
    chrome.storage.session.get("tab" + msg.tabId).then(r => reply(r["tab" + msg.tabId] || null));
    return true;
  }
});

// ---------- right-click menu ----------
chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    const ctx = ["link", "video", "audio", "page", "frame", "selection"];
    chrome.contextMenus.create({ id: "wdlp", title: "Send to Windows-DLP", contexts: ctx });
    chrome.contextMenus.create({ id: "send-MP4", parentId: "wdlp", title: "As video (MP4)", contexts: ctx });
    chrome.contextMenus.create({ id: "send-MP3", parentId: "wdlp", title: "As audio (MP3)", contexts: ctx });
  });
});
function flash(tabId, ok, msg) {
  if (tabId == null || tabId < 0) return;
  chrome.action.setBadgeText({ tabId, text: ok ? "OK" : "!" });
  chrome.action.setBadgeBackgroundColor({ tabId, color: ok ? COLORS.high : COLORS.drm });
  chrome.action.setTitle({ tabId, title: msg });
  setTimeout(() => refresh(tabId), 3000);
}
chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (!String(info.menuItemId).startsWith("send-")) return;
  const category = String(info.menuItemId).slice(5);
  let url = info.linkUrl || info.srcUrl || "";
  if (!url && info.selectionText && /^https?:\/\/\S+$/i.test(info.selectionText.trim())) url = info.selectionText.trim();
  if (!url || /^blob:/i.test(url)) url = info.frameUrl || (tab && tab.url) || "";
  if (!WDLP.isHttp(url)) return flash(tab && tab.id, false, "Windows-DLP: only normal http and https links can be sent");
  const { settings } = await chrome.storage.local.get("settings");
  const code = settings && settings.codes ? settings.codes[category] || "" : "";
  const referer = tab && tab.url && tab.url !== url ? tab.url : "";
  chrome.runtime.sendNativeMessage(HOST, { cmd: "add", items: [{ url, referer }], category, code }, r => {
    if (chrome.runtime.lastError || !r) flash(tab && tab.id, false, "Windows-DLP: helper not installed - run Setup-Browser-Extension.bat");
    else if (!r.ok) flash(tab && tab.id, false, "Windows-DLP: " + (r.error || "not sent"));
    else flash(tab && tab.id, true, r.launched ? "Sent - starting Windows-DLP..." : "Sent to Windows-DLP");
  });
});
loadSites();
