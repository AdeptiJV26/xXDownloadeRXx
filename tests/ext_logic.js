// Tests for the extension's selection logic (Chrome-Extension/common.js), run by test_extension.py with Node.
const vm = require("vm"), fs = require("fs"), path = require("path"), assert = require("assert");
const code = fs.readFileSync(path.join(__dirname, "..", "Chrome-Extension", "common.js"), "utf8");
const ctx = { URL, RegExp, console };
vm.createContext(ctx); vm.runInContext(code, ctx);
const W = vm.runInContext("WDLP", ctx);
const results = [];
// values built inside the vm sandbox have another Array prototype, so compare them as JSON
const eq = (a, b) => assert.deepStrictEqual(JSON.parse(JSON.stringify(a)), JSON.parse(JSON.stringify(b)));
function test(name, fn) { try { fn(); results.push(["ok", name]); } catch (e) { results.push(["FAIL", name + " -> " + e.message]); } }
const on = rows => rows.filter(r => r.on);
const YT = "https://www.youtube.com/watch?v=abc123";
const HLS = "https://cdn.example.com/v/master.m3u8?token=1", MPD = "https://cdn.example.com/v/manifest.mpd?token=1";
const streams = [{ url: HLS, kind: "stream", ts: 1000, referer: YT }, { url: MPD, kind: "stream", ts: 2000, referer: YT }];

test("REPORTED CASE: page + HLS + DASH -> only the page is ticked", () => {
  const rows = W.buildPageRows({ url: YT, title: "My video" }, { streams }, { items: [] });
  assert.strictEqual(rows.length, 3);
  eq(on(rows).map(r => r.kind), ["page"]);
  assert.strictEqual(on(rows)[0].url, YT);
});
test("REPORTED CASE: even with everything ticked, only the page is sent", () => {
  const rows = W.buildPageRows({ url: YT, title: "My video" }, { streams }, { items: [] });
  rows.forEach(r => { r.on = true; });                       // 'Select all' / ticked by hand
  const { send, dropped } = W.dropRedundant(rows.filter(r => r.on && !r.drm));
  eq(send.map(r => r.url), [YT]);
  assert.strictEqual(dropped.length, 2);
  eq(W.sendItems(send).map(i => i.kind), ["page"]);
});
test("rows are ordered best first, manifests last", () => {
  const rows = W.buildPageRows({ url: YT, title: "t" }, { streams }, { items: [] });
  eq(rows.map(r => r.kind), ["page", "stream", "stream"]);
});
test("the video the person ticks replaces the choice (exclusive)", () => {
  const rows = W.buildPageRows({ url: YT, title: "t" }, { streams }, { items: [] });
  W.selectExclusive(rows, rows[1]);
  eq(on(rows), [rows[1]]);
});
test("an unknown site: the newest manifest is the one default", () => {
  const rows = W.buildPageRows({ url: "https://unknown-site.example/watch/1", title: "t" }, { streams }, { items: [] });
  eq(on(rows).map(r => r.url), [MPD]);
  assert.strictEqual(rows.find(r => r.kind === "webpage").on, false);
});
test("an unknown site with nothing detected: nothing is ticked for the person", () => {
  const rows = W.buildPageRows({ url: "https://unknown-site.example/watch/1", title: "t" }, { streams: [] }, { items: [] });
  assert.strictEqual(on(rows).length, 0);
  assert.strictEqual(rows.length, 1);
});
test("a media file beats a manifest; an embed beats a media file; a known page beats both", () => {
  const media = { url: "https://cdn.example.com/a.mp4", kind: "media", ts: 5, referer: "" };
  let rows = W.buildPageRows({ url: "https://unknown-site.example/", title: "t" }, { streams: [streams[0], media] }, { items: [] });
  eq(on(rows).map(r => r.kind), ["media"]);
  rows = W.buildPageRows({ url: "https://unknown-site.example/", title: "t" }, { streams: [streams[0], media] },
    { items: [{ url: "https://www.youtube.com/watch?v=zzz", type: "embed", conf: "high", label: "embedded player" }] });
  eq(on(rows).map(r => r.kind), ["embed"]);
  rows = W.buildPageRows({ url: YT, title: "t" }, { streams: [streams[0], media] },
    { items: [{ url: "https://www.youtube.com/watch?v=zzz", type: "embed", conf: "high" }] });
  eq(on(rows).map(r => r.kind), ["page"]);
});
test("a protected (DRM) stream is never ticked or sent", () => {
  const rows = W.buildPageRows({ url: "https://unknown-site.example/", title: "t" },
    { streams: [{ url: HLS, kind: "stream", ts: 1, drm: true }], drm: true }, { items: [] });
  assert.strictEqual(on(rows).length, 0);
  assert.ok(rows.drmNote);
});
test("scanned manifests found in the page are manifests too", () => {
  const rows = W.buildPageRows({ url: YT, title: "t" }, { streams: [] },
    { items: [{ url: "https://cdn.example.com/x.m3u8", type: "media", conf: "high", label: "video" }] });
  eq(rows.map(r => r.kind), ["page", "stream"]);
  assert.strictEqual(on(rows).length, 1);
});
test("the same address is listed once", () => {
  const rows = W.buildPageRows({ url: YT, title: "t" }, { streams: [streams[0], streams[0]] },
    { items: [{ url: HLS, type: "media", conf: "high" }] });
  assert.strictEqual(rows.length, 2);
});
test("dropRedundant: manifests chosen alone are respected", () => {
  const rows = W.buildPageRows({ url: "https://unknown-site.example/", title: "t" }, { streams }, { items: [] });
  const { send, dropped } = W.dropRedundant(rows.filter(r => r.kind === "stream"));
  assert.strictEqual(send.length, 2); assert.strictEqual(dropped.length, 0);
});
test("dropRedundant: an unknown page + a manifest keeps both (the manifest may be the real source)", () => {
  const rows = W.buildPageRows({ url: "https://unknown-site.example/", title: "t" }, { streams: [streams[0]] }, { items: [] });
  const { send, dropped } = W.dropRedundant(rows);
  assert.strictEqual(send.length, 2); assert.strictEqual(dropped.length, 0);
});
test("dropRedundant: media or embed with a manifest drops the manifest", () => {
  for (const kind of ["media", "embed"]) {
    const sel = [{ kind, url: "u1" }, { kind: "stream", url: "u2" }];
    const r = W.dropRedundant(sel);
    eq(r.send.map(x => x.url), ["u1"]); assert.strictEqual(r.dropped.length, 1);
  }
});
test("dropRedundant: links and tabs from the other views are never touched", () => {
  const sel = [{ kind: "link", url: "a" }, { kind: "stream", url: "b" }, { kind: "tab", url: "c" }];
  assert.strictEqual(W.dropRedundant(sel).send.length, 3);
});
test("dropRedundant: does not change the list it was given, and handles empty", () => {
  const sel = [{ kind: "page" }, { kind: "stream" }];
  W.dropRedundant(sel); assert.strictEqual(sel.length, 2);
  eq(W.dropRedundant([]), { send: [], dropped: [] });
});
test("sendItems carries the kind (known kinds only) and trims long titles", () => {
  const items = W.sendItems([{ url: "u", referer: "r", kind: "page", title: "x".repeat(500), playlist: false },
                             { url: "v", referer: "", kind: "weird", title: "v", playlist: true }]);
  assert.strictEqual(items[0].title.length, 200); assert.strictEqual(items[0].kind, "page");
  assert.strictEqual(items[1].kind, ""); assert.strictEqual(items[1].title, ""); assert.strictEqual(items[1].playlist, true);
});
test("isPrimary / isManifest", () => {
  assert.ok(W.isPrimary({ kind: "page" }) && W.isPrimary({ kind: "embed" }) && W.isPrimary({ kind: "media" }));
  assert.ok(!W.isPrimary({ kind: "webpage" }) && !W.isPrimary({ kind: "stream" }) && !W.isPrimary({ kind: "link" }));
  assert.ok(W.isManifest({ kind: "stream" }) && !W.isManifest({ kind: "media" }));
});
test("only http(s) pages are listed", () => {
  const rows = W.buildPageRows({ url: "chrome://extensions", title: "x" }, { streams: [] }, { items: [] });
  assert.strictEqual(rows.length, 0);
});

for (const [st, name] of results) console.log(st + "  " + name);
const bad = results.filter(r => r[0] !== "ok");
console.log(bad.length ? `\n${bad.length} FAILED` : `\nall ${results.length} extension tests passed`);
process.exit(bad.length ? 1 : 0);
