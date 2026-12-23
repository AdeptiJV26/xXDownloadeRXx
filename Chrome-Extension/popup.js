const $ = id => document.getElementById(id);
const HOST = "com.windlp.host";
let port = null, reqId = 0, pending = new Map(), info = null, settings = { category: "MP4", codes: {}, inspectDrm: true, multi: false };
let view = "page", rows = [], tab = null, helperOk = null, running = false, showStreams = false;

// ---------- talking to the helper ----------
function connect() {
  try {
    port = chrome.runtime.connectNative(HOST);
    port.onMessage.addListener(m => { const f = pending.get(m.req); if (f) { pending.delete(m.req); f(m); } });
    port.onDisconnect.addListener(() => {
      const err = chrome.runtime.lastError; port = null;
      if (helperOk === null || pending.size) helperOk = false;
      pending.forEach(f => f({ ok: false, error: err ? err.message : "Helper stopped." })); pending.clear();
      conn();
    });
  } catch (e) { helperOk = false; }
}
function call(msg) {
  return new Promise(res => {
    if (!port) connect();
    if (!port) return res({ ok: false, error: "Helper not available." });
    const req = ++reqId; pending.set(req, res);
    try { port.postMessage({ ...msg, req }); } catch (e) { pending.delete(req); res({ ok: false, error: String(e) }); }
    setTimeout(() => { if (pending.has(req)) { pending.delete(req); res({ ok: false, error: "No answer from the helper." }); } }, 8000);
  });
}
function conn() {
  const el = $("conn"), w = $("warn");
  if (helperOk === false) {
    el.className = "dot bad"; el.textContent = "helper missing";
    w.hidden = false;
    w.textContent = "The helper is not installed, so links go through a windlp:// link instead (the app asks before adding). To install it, run Setup-Browser-Extension.bat from the Windows-DLP folder.";
  } else { w.hidden = true; el.className = "dot " + (running ? "on" : "off"); el.textContent = running ? "app running" : "app not running (starts when you send)"; }
}
async function hello() {
  const r = await call({ cmd: "hello" });
  helperOk = !!r.ok; running = !!r.running;
  if (r.ok) {
    const i = await call({ cmd: "info" });
    if (i.ok && i.info && i.info.presets) { info = i.info; chrome.storage.local.set({ info }); WDLP.setSites(info.sites || []); }
  }
  conn(); fillPresets(); poll();
}

// ---------- presets ----------
function fillPresets() {
  const cats = Object.keys((info && info.presets) || { MP4: [], MP3: [] });
  $("cat").innerHTML = cats.map(c => `<option>${c}</option>`).join("");
  if (!cats.includes(settings.category)) settings.category = (info && info.category) || cats[0];
  $("cat").value = settings.category; fillCodes();
}
function fillCodes() {
  const names = ((info && info.presets) || {})[$("cat").value] || [];
  $("code").innerHTML = names.map(n => `<option>${n.replace(/</g, "&lt;")}</option>`).join("");
  const want = settings.codes[$("cat").value] || (info && info.category === $("cat").value ? info.code : "");
  if (names.includes(want)) $("code").value = want;
}
function saveSettings() {
  settings.category = $("cat").value; settings.codes[$("cat").value] = $("code").value;
  chrome.storage.local.set({ settings });
}

// ---------- building the lists ----------
const age = ts => { const m = Math.round((Date.now() - ts) / 60000); return m < 1 ? "just now" : m + " min ago"; };
const row = WDLP.makeRow;
async function pageRows() {
  const data = await chrome.runtime.sendMessage({ type: "tabdata", tabId: tab.id }) || { streams: [], page: null };
  let scan = null;
  try { scan = await chrome.tabs.sendMessage(tab.id, { type: "scan" }); } catch (e) {
    try { await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["common.js", "content.js"] });
      scan = await chrome.tabs.sendMessage(tab.id, { type: "scan" }); } catch (e2) {}
  }
  return WDLP.buildPageRows(tab, data, scan);
}
async function linkRows() {
  let scan = null;
  try { scan = await chrome.tabs.sendMessage(tab.id, { type: "scan", full: true }); } catch (e) {
    try { await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["common.js", "content.js"] });
      scan = await chrome.tabs.sendMessage(tab.id, { type: "scan", full: true }); } catch (e2) {}
  }
  return ((scan && scan.links) || []).map(l => {
    const s = WDLP.site(l.url), k = WDLP.kindOf(l.url);
    return row({ url: l.url, title: l.text || l.url, kind: "link", tag: s || (k === "stream" ? "Stream" : k ? "Media" : "Link"), conf: s || k ? "high" : "low",
                 referer: tab.url, plist: WDLP.playlist(l.url), on: false });
  }).sort((a, b) => (a.conf === "high" ? 0 : 1) - (b.conf === "high" ? 0 : 1));
}
async function tabRows() {
  const tabs = await chrome.tabs.query({});
  return tabs.filter(t => WDLP.isHttp(t.url)).map(t => {
    const s = WDLP.site(t.url), k = WDLP.kindOf(t.url);
    return row({ url: t.url, title: t.title || t.url, kind: "tab", tag: s || (k ? "Media" : "Tab"), conf: s || k ? "high" : "low", plist: WDLP.playlist(t.url), on: false });
  });
}

// ---------- drawing ----------
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function rowHtml(r) {
  const idx = rows.indexOf(r);
  const stale = r.ts && Date.now() - r.ts > 600000 ? `<small class="stale">seen ${age(r.ts)} - stream addresses expire quickly, play it again if it fails</small>` : (r.ts ? `<small class="dim">seen ${age(r.ts)}</small>` : "");
  return `<div class="row${WDLP.isManifest(r) ? " mf" : ""}" data-i="${idx}"><input type="checkbox" ${r.on ? "checked" : ""} ${r.drm ? "disabled" : ""}>
    <div class="main"><div class="t"><span class="tag ${r.drm ? "drm" : r.conf}">${esc(r.drm ? "DRM" : r.tag)}</span>${esc(r.title)}</div>
    <div class="u">${esc(WDLP.short(r.url, 90))}</div>${r.note ? `<small class="dim">${esc(r.note)}</small>` : ""}${stale}
    ${r.drm ? '<small class="stale">Protected (DRM) - cannot be downloaded</small>' : ""}
    ${r.plist ? `<select class="pl"><option value="0">This video only</option><option value="1" ${r.playlist ? "selected" : ""}>Whole playlist</option></select>` : ""}
    <button class="chk">Check with app</button><div class="res" hidden></div></div></div>`;
}
function draw() {
  const f = $("filter").value.trim().toLowerCase();
  const note = rows.drmNote ? `<div class="warn">${esc(rows.drmNote)}</div>` : "";
  const shown = rows.filter(r => !f || (r.url + r.title).toLowerCase().includes(f)).slice(0, 400);
  const main = shown.filter(r => !WDLP.isManifest(r)), mf = shown.filter(WDLP.isManifest);
  // Manifests (.m3u8 / .mpd) are rarely needed: the page link or the player already gets the video. They stay folded away
  // unless they are all there is.
  const open = showStreams || !rows.some(r => !WDLP.isManifest(r) && !r.drm && r.kind !== "webpage");
  const group = mf.length ? `<div class="grp" id="mfgrp"><span class="car">${open ? "&#9662;" : "&#9656;"}</span><span><b>${mf.length}</b> stream manifest${mf.length > 1 ? "s" : ""} (HLS / DASH) - usually not needed, the video above already covers ${mf.length > 1 ? "them" : "it"}</span></div>` : "";
  $("list").innerHTML = note + (shown.length ? "" : '<p class="dim">Nothing found here.</p>') + main.map(rowHtml).join("") + group + (open ? mf.map(rowHtml).join("") : "");
  $("filterrow").hidden = view === "page";
  const multi = view !== "page" || !!settings.multi;
  $("multirow").hidden = view !== "page";
  $("all").hidden = !multi;
  const pool = rows.filter(r => !r.drm && !(view === "page" && WDLP.isManifest(r)));
  $("all").textContent = pool.length && pool.every(r => r.on) ? "Select none" : "Select all";
  updateSend();
}
function updateSend() {
  const n = rows.filter(r => r.on && !r.drm).length;
  $("send").textContent = n ? `Send selected (${n})` : "Send selected";
}
$("list").addEventListener("change", e => {
  const el = e.target.closest(".row"); if (!el) return; const r = rows[+el.dataset.i];
  if (e.target.type === "checkbox") {
    if (view === "page" && !settings.multi && e.target.checked) {       // one video at a time: this tick replaces the old one
      WDLP.selectExclusive(rows, r);
      document.querySelectorAll("#list .row").forEach(x => { x.querySelector("input[type=checkbox]").checked = rows[+x.dataset.i].on; });
    } else r.on = e.target.checked;
    updateSend();
  }
  if (e.target.classList.contains("pl")) r.playlist = e.target.value === "1";
});
$("list").addEventListener("click", e => {
  if (e.target.closest("#mfgrp")) { showStreams = !showStreams; draw(); }
});
$("list").addEventListener("click", async e => {
  if (!e.target.classList.contains("chk")) return;
  const el = e.target.closest(".row"), r = rows[+el.dataset.i], box = el.querySelector(".res");
  box.hidden = false; box.textContent = "Asking yt-dlp...";
  const st = await call({ cmd: "lookup", url: r.url, playlist: r.playlist, category: $("cat").value });
  if (!st.ok) { box.textContent = st.error || "Could not ask the app."; return; }
  for (let n = 0; n < 60; n++) {
    await new Promise(z => setTimeout(z, 1000));
    const a = await call({ cmd: "result", id: st.id });
    if (!a.ok || a.pending) continue;
    const x = a.result;
    if (!x.ok) { box.textContent = "yt-dlp cannot handle this link: " + x.error; box.style.borderColor = "var(--bad)"; return; }
    const first = x.entries[0] || {};
    box.innerHTML = `<b>${esc(first.title || "")}</b>${first.duration ? " &middot; " + esc(first.duration) : ""}${x.count > 1 ? ` &middot; ${x.count} videos` : ""}<br>Qualities: ${esc((x.qualities || []).slice(0, 8).join(", "))}`;
    r.conf = "high"; el.querySelector(".tag").className = "tag high"; return;
  }
  box.textContent = "No answer yet - the app may be busy. Try again.";
});
$("all").onclick = () => {
  const pool = rows.filter(r => !r.drm && !(view === "page" && WDLP.isManifest(r)));       // manifests are never swept up
  const on = !pool.every(r => r.on); pool.forEach(r => { r.on = on; }); draw();
};
$("multi").onchange = () => {
  settings.multi = $("multi").checked; saveSettings();
  if (!settings.multi && view === "page") {                  // back to one: keep the first ticked row only
    const keep = rows.find(r => r.on && !r.drm); if (keep) WDLP.selectExclusive(rows, keep);
  }
  draw();
};
$("filter").oninput = draw;
document.querySelectorAll("nav button").forEach(b => b.onclick = async () => {
  document.querySelectorAll("nav button").forEach(x => x.classList.toggle("on", x === b));
  view = b.dataset.v; await load();
});
$("gear").onclick = () => { $("settings").hidden = !$("settings").hidden; };
$("inspect").onchange = () => { settings.inspectDrm = $("inspect").checked; saveSettings(); };
$("cat").onchange = () => { fillCodes(); saveSettings(); };
$("code").onchange = saveSettings;

// ---------- sending ----------
function say(t, cls) { $("msg").textContent = t; $("msg").className = "msg " + (cls || ""); }
$("send").onclick = async () => {
  const picked = rows.filter(r => r.on && !r.drm);
  if (!picked.length) return say("Tick at least one item first.", "err");
  // never send a manifest together with the video it belongs to (that would download the video twice)
  const { send: sel, dropped } = WDLP.dropRedundant(picked);
  if (sel.length > 10 && !confirm(`Send ${sel.length} links to Windows-DLP?`)) return;
  const items = WDLP.sendItems(sel);
  const left = dropped.length ? ` Left out ${dropped.length} stream manifest${dropped.length > 1 ? "s" : ""} - the video link already covers ${dropped.length > 1 ? "them" : "it"}.` : "";
  saveSettings();
  if (helperOk) {
    const r = await call({ cmd: "add", items, category: $("cat").value, code: $("code").value });
    if (r.ok) { say(`Sent ${r.queued} link${r.queued === 1 ? "" : "s"}` + (r.queued === 1 ? `: ${WDLP.short(sel[0].title && sel[0].title !== sel[0].url ? sel[0].title : sel[0].url, 50)}.` : ".") + (r.launched ? " Starting Windows-DLP..." : "") + left + (r.rejected ? ` ${r.rejected} skipped (only normal http/https links are accepted; links to this PC or your local network are blocked unless allowed in the app).` : ""), "ok"); setTimeout(poll, 1500); }
    else say(r.error || "Not sent.", "err");
  } else {      // fallback: the windlp:// link (the app asks before it adds anything)
    const chunk = items.slice(0, 5);
    const q = chunk.map(i => "url=" + encodeURIComponent(i.url)).join("&") + "&kind=" + $("cat").value + "&code=" + encodeURIComponent($("code").value);
    const a = document.createElement("a"); a.href = "windlp://add?" + q; document.body.appendChild(a); a.click(); a.remove();
    say((chunk.length < items.length ? "Opened the first 5 links (a link fits only a few). Install the helper to send more." : "Opened a windlp:// link - confirm in the browser and in the app.") + left, "ok");
  }
};

// ---------- progress ----------
async function poll() {
  if (!helperOk) return;
  const r = await call({ cmd: "status" });
  if (r.ok) { running = r.running; conn(); showJobs(r.jobs || []); }
}
function showJobs(jobs) {
  const list = jobs.filter(j => j.state !== "cancelled").slice(-8).reverse();
  $("jobs").innerHTML = list.length ? list.map(j => {
    const pct = parseFloat(j.pct) || (j.state === "done" ? 100 : 0);
    return `<div class="job ${j.state}"><div>${esc(WDLP.short(j.title || j.url, 52))} <span class="dim">- ${esc(j.state === "done" ? "done" : j.status || j.state)}${j.speed ? " " + esc(j.speed) : ""}</span></div>
      <div class="bar"><i style="width:${Math.min(100, pct)}%"></i></div></div>`;
  }).join("") : "Nothing yet.";
}
setInterval(poll, 1500);

async function load() {
  showStreams = false;
  rows = []; draw(); $("list").innerHTML = '<p class="dim">Looking...</p>';
  rows = view === "page" ? await pageRows() : view === "links" ? await linkRows() : await tabRows();
  draw();
}
(async function () {
  const s = (await chrome.storage.local.get(["settings", "info"]));
  if (s.settings) settings = Object.assign(settings, s.settings);
  if (s.info) { info = s.info; WDLP.setSites(info.sites || []); }
  $("inspect").checked = settings.inspectDrm !== false;
  $("multi").checked = !!settings.multi;
  [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  fillPresets(); load(); hello();
})();
