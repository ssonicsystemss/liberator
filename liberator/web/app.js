"use strict";
const $ = (s) => document.querySelector(s);
const state = { files: [], mode: "STUDIO", jobs: [], current: null, shown: null, version: "final_vocal", vis: {}, poll: null, started: {} };

const VERSION_LABELS = {
  original: "original", raw_vocal: "raw vocal", purified_vocal: "purified", restored_vocal: "restored",
  final_vocal: "final vocal", instrumental: "instrumental",
};
const EXPORTABLE = ["final_vocal", "raw_vocal", "purified_vocal", "restored_vocal", "instrumental"];
const STAGES = [["analyze", "analyze"], ["core", "separate"], ["purify", "purify"], ["restore", "restore"], ["master", "master"], ["verify", "verify"]];
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const clock = (sec) => { sec = Math.max(0, Math.floor(sec)); return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`; };

// ---------- mode + options ----------
async function loadModes() {
  const { modes, options, device } = await (await fetch("/api/modes")).json();
  if (device && !device.gpu) {
    const note = $("#deviceNote");
    note.textContent = `${device.reason || "no nvidia graphics card found"}, so this runs on the processor: same sound, much slower. `
      + "a 4-minute song takes roughly 15-30 min in quick and 1-2 hours in studio. quick is recommended here.";
    note.hidden = false;
    state.mode = "QUICK";
  }
  const box = $("#modes");
  for (const [name, m] of Object.entries(modes)) {
    const l = document.createElement("label");
    l.className = "mode tick";
    l.innerHTML = `<input type="radio" name="mode" value="${name}" ${name === state.mode ? "checked" : ""}>
      <span class="box" aria-hidden="true"></span><b>${esc(name.toLowerCase())}</b><span class="desc">${esc(m.description)}</span>`;
    l.querySelector("input").addEventListener("change", () => (state.mode = name));
    box.appendChild(l);
  }
  const ob = $("#opts");
  for (const [key, text] of Object.entries(options)) {
    const [title, ...rest] = text.split(": ");
    const l = document.createElement("label");
    l.className = "opt tick";
    l.innerHTML = `<input type="checkbox" value="${key}"><span class="box" aria-hidden="true"></span><b>${esc(title)}</b><span class="desc">${esc(rest.join(": "))}</span>`;
    ob.appendChild(l);
  }
}
const chosenOptions = () => [...document.querySelectorAll("#opts input:checked")].map((i) => i.value);

// ---------- import ----------
const drop = $("#drop"), fileInput = $("#file");
function setFiles(list) {
  state.files = [...list];
  if (!state.files.length) return;
  drop.classList.add("loaded");
  $("#dropTitle").textContent = state.files.length === 1 ? state.files[0].name : `${state.files.length} songs ready`;
  $("#dropSub").textContent = "click to choose different files.";
  $("#go").disabled = false;
}
fileInput.addEventListener("change", () => setFiles(fileInput.files));
drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); } });
["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", (e) => setFiles(e.dataTransfer.files));
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => e.preventDefault());

$("#go").addEventListener("click", async () => {
  $("#go").disabled = true;
  for (const f of state.files) {
    const fd = new FormData();
    fd.append("file", f);
    fd.append("mode", state.mode);
    fd.append("options", chosenOptions().join(","));
    const r = await fetch("/api/jobs", { method: "POST", body: fd });
    if (!r.ok) { setStatus((await r.json()).detail || "upload failed", true); continue; }
    const { id } = await r.json();
    if (!state.current || state.shown === state.current) { state.current = id; state.shown = null; }
  }
  state.files = [];
  $("#dropTitle").textContent = "drop another song";
  $("#dropSub").textContent = "it joins the queue.";
  drop.classList.remove("loaded");
  startPolling();
});

// ---------- ledger ----------
function setStatus(msg, err = false) {
  const s = $("#status");
  s.classList.toggle("err", err);
  s.textContent = msg;
}
function stageFromMessage(msg) {
  const m = (msg || "").toLowerCase();
  if (m.startsWith("analyze") || m.startsWith("reading")) return "analyze";
  for (const [s] of STAGES) if (m.startsWith(s)) return s;
  return null;
}
function ledgerLine(label, mark, note, on, caret) {
  const head = `${label} `.padEnd(16, ".");
  const body = `${head} ${mark.padEnd(5)} ${note}`;
  return `<span class="${on ? "on" : ""}">${esc(body)}${caret ? '<span class="caret" aria-hidden="true"></span>' : ""}</span>`;
}
function bar(p, width = 32) {
  const k = Math.round(Math.min(1, Math.max(0, p)) * width);
  return `[${"#".repeat(k)}${".".repeat(width - k)}] ${String(Math.round(p * 100)).padStart(3)}%`;
}
function renderRunning(j) {
  const cur = stageFromMessage(j.message);
  const idx = cur ? STAGES.findIndex(([s]) => s === cur) : -1;
  const lines = STAGES.map(([s, label], i) => {
    if (j.status === "queued") return ledgerLine(label, "--", "", false, false);
    if (i < idx) return ledgerLine(label, "ok", "", true, false);
    if (i === idx) return ledgerLine(label, "run", "", true, true);
    return ledgerLine(label, "--", "", false, false);
  });
  const t0 = state.started[j.id] || (state.started[j.id] = Date.now());
  lines.push("", esc(`${bar(j.progress || 0)}   ${clock((Date.now() - t0) / 1000)} elapsed`));
  $("#ledger").innerHTML = lines.join("\n");
  $("#dropCaret").hidden = true;
}
function renderDone(report) {
  const st = report.stages || [];
  const by = (s) => st.filter((x) => x.stage === s);
  const flags = report.source_analysis?.flags || [];
  const core = by("core");
  const notes = {
    analyze: ["ok", flags.length ? flags.join(", ").replace(/_/g, " ") : "no problems found"],
    core: ["ok", core.length > 1 ? `${core.length} models blended` : "1 model"],
  };
  for (const s of ["purify", "restore"]) {
    const items = by(s);
    const kept = items.filter((x) => x.accepted);
    notes[s] = !items.length ? ["skip", "not needed in this mode"]
      : kept.length ? ["ok", `kept ${kept.map((x) => (x.name || "").split(":")[0].replace(/_/g, " ")).join(", ")}`]
      : ["undo", "rolled back; it did not help"];
  }
  const m = by("master").filter((x) => x.applied);
  notes.master = m.length ? ["ok", m.map((x) => x.name.replace(/_/g, " ")).join(", ")] : ["skip", "voice left untouched"];
  const rolled = st.filter((x) => x.accepted === false && x.applied).length;
  notes.verify = ["ok", rolled ? `${rolled} stage${rolled > 1 ? "s" : ""} rolled back` : "nothing harmed the voice"];
  const lines = STAGES.map(([s, label]) => ledgerLine(label, notes[s][0], notes[s][1], notes[s][0] !== "skip", false));
  lines.push("", esc(`${bar(1)}   ${clock(report.seconds_total)} total`));
  $("#ledger").innerHTML = lines.join("\n");
}

// ---------- polling ----------
function startPolling() {
  if (state.poll) return;
  state.poll = setInterval(tick, 700);
  tick();
}
async function tick() {
  state.jobs = await (await fetch("/api/jobs")).json();
  renderQueue();
  const j = state.jobs.find((x) => x.id === state.current) || state.jobs.find((x) => x.status === "running") || state.jobs.at(-1);
  if (!j) return;
  state.current = j.id;
  if (j.status === "running" || j.status === "queued") {
    setStatus(j.status === "queued" ? `${j.name}: waiting in queue` : `${j.name}: ${j.message}`);
    renderRunning(j);
  } else if (j.status === "error") {
    setStatus(`${j.name}: ${j.message}`, true);
  } else if (j.status === "done" && state.shown !== j.id) {
    await showResult(j.id);
  }
  if (state.jobs.every((x) => x.status === "done" || x.status === "error")) { clearInterval(state.poll); state.poll = null; }
}
function renderQueue() {
  const q = $("#queue");
  q.hidden = state.jobs.length < 2;
  q.innerHTML = "";
  for (const j of state.jobs) {
    const b = document.createElement("button");
    b.className = "qitem";
    b.setAttribute("aria-current", j.id === state.current);
    const st = { queued: "waiting", running: `${Math.round(j.progress * 100)}%`, done: "ready", error: "failed" }[j.status];
    b.textContent = `${j.id === state.current ? ">" : " "} ${`${j.name} `.padEnd(34, ".")} ${(j.label || j.mode).toLowerCase().padEnd(10)} ${st}`;
    b.addEventListener("click", () => { state.current = j.id; state.shown = null; tick(); if (!state.poll) startPolling(); });
    q.appendChild(b);
  }
}

// ---------- results ----------
async function showResult(id) {
  const j = await (await fetch(`/api/jobs/${id}`)).json();
  state.shown = id;
  renderDone(j.report);
  setStatus(`${j.name}: done. listen below, then export.`);
  $("#monitor").hidden = false;
  $("#exportStep").hidden = false;
  $("#expResult").textContent = "";
  const vs = $("#versions");
  vs.innerHTML = "";
  const order = ["original", "raw_vocal", "purified_vocal", "restored_vocal", "final_vocal", "instrumental"];
  const avail = order.filter((v) => j.versions.includes(v) && !(v !== "raw_vocal" && v !== "final_vocal" && v.endsWith("_vocal") && sameAsPrev(j.report, v)));
  for (const v of avail) {
    const b = document.createElement("button");
    b.setAttribute("role", "tab");
    b.textContent = VERSION_LABELS[v];
    b.dataset.v = v;
    b.addEventListener("click", () => selectVersion(v));
    vs.appendChild(b);
  }
  const st = $("#stems");
  st.innerHTML = "";
  for (const v of EXPORTABLE.filter((x) => avail.includes(x))) {
    const l = document.createElement("label");
    l.className = "tick";
    l.innerHTML = `<input type="checkbox" value="${v}" ${["final_vocal", "raw_vocal", "instrumental"].includes(v) ? "checked" : ""}><span class="box" aria-hidden="true"></span>${VERSION_LABELS[v]}`;
    st.appendChild(l);
  }
  renderReport(j.report);
  state.vis = {};
  selectVersion("final_vocal");
}
function sameAsPrev(report, v) {
  const stage = v === "purified_vocal" ? "purify" : "restore";
  return !(report.stages || []).some((s) => s.stage === stage && s.accepted);
}

async function selectVersion(v) {
  state.version = v;
  document.querySelectorAll("#versions button").forEach((b) => b.setAttribute("aria-selected", b.dataset.v === v));
  const p = $("#player");
  const t = p.currentTime || 0, playing = !p.paused;
  p.src = `/api/jobs/${state.current}/audio/${v}?match=${$("#match").checked ? 1 : 0}`;
  p.addEventListener("loadedmetadata", () => { p.currentTime = Math.min(t, p.duration || 0); if (playing) p.play(); }, { once: true });
  if (!state.vis[v]) {
    const w = Math.max($("#spec").clientWidth, 900);  // never request a thumbnail if layout isn't ready yet
    state.vis[v] = await (await fetch(`/api/jobs/${state.current}/visual/${v}?width=${w}`)).json();
  }
  draw(state.vis[v]);
}
// redraw whenever the scope gets its real size (first layout, window resize)
new ResizeObserver(() => { const v = state.vis[state.version]; if (v) draw(v); }).observe($(".scope"));
$("#match").addEventListener("change", () => selectVersion(state.version));

function draw(vis) {
  if (!$("#spec").clientWidth) return;  // not laid out yet; the ResizeObserver will call again
  const c = $("#spec"), w = (c.width = c.clientWidth * devicePixelRatio), h = (c.height = 200 * devicePixelRatio);
  const ctx = c.getContext("2d");
  const rows = vis.spec.length, cols = vis.spec[0].length;
  const img = ctx.createImageData(cols, rows);
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    const g = Math.round(255 * Math.pow(vis.spec[y][x] / 255, 1.7)), i = (y * cols + x) * 4;  // ink on black: grayscale only
    img.data[i] = img.data[i + 1] = img.data[i + 2] = g;
    img.data[i + 3] = 255;
  }
  const off = new OffscreenCanvas(cols, rows);
  off.getContext("2d").putImageData(img, 0, 0);
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(off, 0, 0, w, h);
  const wc = $("#wave"), ww = (wc.width = wc.clientWidth * devicePixelRatio), wh = (wc.height = 56 * devicePixelRatio);
  const wx = wc.getContext("2d");
  wx.fillStyle = "#000"; wx.fillRect(0, 0, ww, wh);
  wx.fillStyle = "#fff";
  const n = vis.peaks.length;
  for (let i = 0; i < n; i++) {
    const p = Math.min(1, vis.peaks[i]) * (wh / 2 - 2);
    wx.fillRect((i / n) * ww, wh / 2 - p, Math.max(1, ww / n - 0.5), Math.max(1, p * 2));
  }
  const r = $("#ruler");
  r.innerHTML = "";
  for (let k = 0; k <= 4; k++) { const s = document.createElement("span"); s.textContent = clock((vis.duration * k) / 4); r.appendChild(s); }
}

const player = $("#player");
$("#play").addEventListener("click", () => (player.paused ? player.play() : player.pause()));
player.addEventListener("play", () => ($("#play").textContent = "[ pause ]"));
player.addEventListener("pause", () => ($("#play").textContent = "[ play ]"));
player.addEventListener("timeupdate", () => {
  const f = player.duration ? player.currentTime / player.duration : 0;
  $("#playhead").style.left = `${f * 100}%`;
  $("#time").textContent = `${clock(player.currentTime)} / ${clock(player.duration || 0)}`;
});
$(".scope").addEventListener("click", (e) => {
  const r = e.currentTarget.getBoundingClientRect();
  if (player.duration) player.currentTime = ((e.clientX - r.left) / r.width) * player.duration;
});
window.addEventListener("keydown", (e) => {
  if (e.code === "Space" && !["INPUT", "SELECT", "BUTTON", "SUMMARY"].includes(document.activeElement.tagName) && !$("#monitor").hidden) {
    e.preventDefault(); player.paused ? player.play() : player.pause();
  }
});

// ---------- export ----------
$("#export").addEventListener("click", async () => {
  const versions = [...document.querySelectorAll("#stems input:checked")].map((i) => i.value);
  const box = $("#expResult");
  if (!versions.length) { box.textContent = "tick at least one version to export."; return; }
  const fd = new FormData();
  fd.append("fmt", document.querySelector('input[name="fmt"]:checked').value);
  fd.append("versions", versions.join(","));
  box.textContent = "exporting...";
  const r = await fetch(`/api/jobs/${state.current}/export`, { method: "POST", body: fd });
  const j = await r.json();
  if (!r.ok) { box.textContent = j.detail; return; }
  box.textContent = [`exported ${j.files.length} files`, ...j.files.map((f) => `  -> ${f}`), `in ${j.folder}`, ...(j.warnings || []).map((w) => `note: ${w}`), ""].join("\n");
  const open = document.createElement("button");
  open.className = "btn";
  open.textContent = "[ open folder ]";
  open.addEventListener("click", () => { const f = new FormData(); f.append("path", j.folder); fetch("/api/open-folder", { method: "POST", body: f }); });
  box.append(open);
});

// ---------- report ----------
function renderReport(rep) {
  const rows = [];
  const fmt = (o) => Object.entries(o).filter(([k]) => !["stage", "name", "verify", "accepted", "applied", "model"].includes(k))
    .map(([k, v]) => `${k.replace(/_/g, " ")}: ${Array.isArray(v) ? v.join(", ") : v}`).join("; ");
  for (const s of rep.stages) {
    const what = s.name || s.model || s.method || "";
    let outcome = s.applied === false ? "skipped" : "applied";
    if ("accepted" in s && s.applied !== false) outcome = s.accepted ? `<span class="kept">kept</span>` : `rolled back: ${esc((s.verify?.reasons || []).join("; "))}`;
    if (s.stage === "core") outcome = "applied";
    rows.push(`<tr><td>${esc(s.stage)}</td><td>${esc(what)}</td><td>${outcome}</td><td>${esc(fmt(s))}</td></tr>`);
  }
  const a = rep.source_analysis;
  $("#reportBody").innerHTML = `<p>source: ${a.sample_rate} hz, ${a.duration_s} s, ${a.lufs} lufs, true peak ${a.true_peak_dbtp} dbtp.
    ${a.flags.length ? "flags: " + esc(a.flags.join(", ").replace(/_/g, " ")) + "." : ""}</p>
    <table><thead><tr><th>stage</th><th>step</th><th>outcome</th><th>measurements</th></tr></thead><tbody>${rows.join("")}</tbody></table>`;
}

// idle ledger: show the signal path before anything runs
$("#ledger").innerHTML = STAGES.map(([, label]) => ledgerLine(label, "--", "", false, false)).join("\n");
loadModes();
fetch("/api/jobs").then((r) => r.json()).then((js) => { if (js.length) { state.current = js.at(-1).id; startPolling(); } });
