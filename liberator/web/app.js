"use strict";
const $ = (s) => document.querySelector(s);
const state = { files: [], mode: "STUDIO", jobs: [], current: null, shown: null, version: "final_vocal", vis: {}, rev: 0, clip: null, stopAt: null, line: { base: 50, pts: [] }, undo: [], editing: null, poll: null, started: {} };

const VERSION_LABELS = {
  original: "original", raw_vocal: "raw vocal", purified_vocal: "purified", restored_vocal: "restored",
  final_vocal: "final vocal", tuned_vocal: "tuned vocal", instrumental: "instrumental",
  lead_vocal: "lead", backing_vocals: "backing", dry_vocal: "dry vocal", reverb_only: "reverb only",
};
const LAYER_VERSIONS = ["lead_vocal", "backing_vocals", "dry_vocal", "reverb_only"];
const EXPORTABLE = ["final_vocal", "tuned_vocal", "raw_vocal", "purified_vocal", "restored_vocal", ...LAYER_VERSIONS, "instrumental"];
const STAGES = [["analyze", "analyze"], ["core", "separate"], ["purify", "purify"], ["restore", "restore"], ["master", "master"], ["verify", "verify"]];
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const clock = (sec) => { sec = Math.max(0, Math.floor(sec)); return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`; };

// ---------- mode + options ----------
async function loadModes() {
  const { modes, options, keys, device } = await (await fetch("/api/modes")).json();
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
  for (const k of ["auto", ...keys]) $("#key").add(new Option(k === "chromatic" ? "every note (no key)" : k, k));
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
async function showResult(id, version = "final_vocal") {
  const j = await (await fetch(`/api/jobs/${id}`)).json();
  state.shown = id;
  renderDone(j.report);
  setStatus(`${j.name}: done. listen below, then export.`);
  $("#monitor").hidden = false;
  $("#splitStep").hidden = false;
  $("#tuneStep").hidden = false;
  $("#exportStep").hidden = false;
  $("#expResult").textContent = "";
  const vs = $("#versions");
  vs.innerHTML = "";
  const order = ["original", "raw_vocal", "purified_vocal", "restored_vocal", "final_vocal", ...LAYER_VERSIONS, "tuned_vocal", "instrumental"];
  const avail = order.filter((v) => j.versions.includes(v) && !(["purified_vocal", "restored_vocal"].includes(v) && sameAsPrev(j.report, v)));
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
    l.innerHTML = `<input type="checkbox" value="${v}" ${["final_vocal", "tuned_vocal", "raw_vocal", "instrumental", ...LAYER_VERSIONS].includes(v) ? "checked" : ""}><span class="box" aria-hidden="true"></span>${VERSION_LABELS[v]}`;
    st.appendChild(l);
  }
  renderReport(j.report);
  state.vis = {};
  if (state.editFor !== id) {  // another song: its own clip and strength line
    Object.assign(state, { editFor: id, clip: null, stopAt: null, undo: [], editing: null,
      line: { base: j.tune?.strength ?? 50, pts: j.tune?.curve || [] } });
    $("#laneUndo").disabled = true;
    $("#clipResult").textContent = "";
    showClip();
  }
  renderTune(j.tune);
  watchSplits(id, j.layers || {});
  selectVersion(version);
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
  p.src = `/api/jobs/${state.current}/audio/${v}?match=${$("#match").checked ? 1 : 0}&r=${state.rev}`;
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
$("#play").addEventListener("click", () => { state.stopAt = null; (player.paused ? player.play() : player.pause()); });
player.addEventListener("play", () => ($("#play").textContent = "[ pause ]"));
player.addEventListener("pause", () => ($("#play").textContent = "[ play ]"));
const scope = $(".scope");
let edgeFrom = null;
let dragTo = null;  // seconds under the pointer while dragging; the song jumps there on release
function showPosition() {
  const t = dragTo ?? player.currentTime, d = player.duration || 0;
  $("#playhead").style.left = `${d ? (t / d) * 100 : 0}%`;
  $("#time").textContent = `${clock(t)} / ${clock(d)}`;
  scope.setAttribute("aria-valuemax", Math.floor(d));
  scope.setAttribute("aria-valuenow", Math.floor(t));
  scope.setAttribute("aria-valuetext", `${clock(t)} of ${clock(d)}`);
  if (state.stopAt !== null && player.currentTime >= state.stopAt) { state.stopAt = null; player.pause(); }
  drawLane();
}
for (const ev of ["timeupdate", "seeked", "loadedmetadata"]) player.addEventListener(ev, showPosition);
(function follow() { if (!player.paused) showPosition(); requestAnimationFrame(follow); })();  // smooth line while playing
const seek = (t) => { state.stopAt = null; if (player.duration) { player.currentTime = Math.min(Math.max(0, t), player.duration); showPosition(); } };
const timeAt = (e) => {
  const r = scope.getBoundingClientRect();
  return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * player.duration;
};
scope.addEventListener("pointerdown", (e) => {
  if (e.button !== 0 || !player.duration) return;
  scope.setPointerCapture(e.pointerId);
  const edge = e.target.dataset.edge;
  if (edge || e.shiftKey) {  // edgeFrom: the end of the clip that stays put
    edgeFrom = edge ? (edge === "start" ? state.clip.end : state.clip.start) : timeAt(e);
    return;
  }
  dragTo = timeAt(e);
  showPosition();
});
scope.addEventListener("pointermove", (e) => { if (edgeFrom !== null) setClip(edgeFrom, timeAt(e)); else if (dragTo !== null) { dragTo = timeAt(e); showPosition(); } });
scope.addEventListener("pointerup", () => { edgeFrom = null; if (dragTo !== null) { const t = dragTo; dragTo = null; seek(t); } });
scope.addEventListener("pointercancel", () => { edgeFrom = dragTo = null; showPosition(); });
scope.addEventListener("keydown", (e) => {
  const step = e.shiftKey ? 0.1 : 5;
  const to = { ArrowLeft: player.currentTime - step, ArrowRight: player.currentTime + step, Home: 0, End: player.duration }[e.key];
  if (to !== undefined) { e.preventDefault(); seek(to); }
});
window.addEventListener("keydown", (e) => {
  if (e.code === "Space" && !["INPUT", "SELECT", "BUTTON", "SUMMARY"].includes(document.activeElement.tagName) && !$("#monitor").hidden) {
    e.preventDefault(); player.paused ? player.play() : player.pause();
  }
});

// ---------- split ----------
const splitBox = (kind) => document.querySelector(`.split[data-kind="${kind}"]`);
function renderSplits(all) {
  state.layers = all;
  for (const box of document.querySelectorAll(".split")) {
    const s = all[box.dataset.kind], say = box.querySelector(".status");
    const busy = s?.status === "queued" || s?.status === "running";
    box.querySelector("button").disabled = busy || s?.status === "done";
    say.hidden = !s;
    say.classList.toggle("err", s?.status === "error");
    if (!s) continue;
    say.textContent = s.status === "done" ? `done. ${s.message || "both are in the list above, ready to play and export."}`
      : s.status === "running" && s.progress ? `${bar(s.progress)} ${s.message}` : s.message;
  }
}
// Follows the running splits of one song until they end or another song is shown.
let splitWatch = 0;
async function watchSplits(id, all) {
  const me = ++splitWatch;
  renderSplits(all);
  while (Object.values(all).some((s) => s.status === "queued" || s.status === "running")) {
    await new Promise((r) => setTimeout(r, 700));
    if (me !== splitWatch || state.current !== id) return;
    let j;
    try { j = await (await fetch(`/api/jobs/${id}`)).json(); } catch { continue; }
    if (me !== splitWatch || state.current !== id) return;
    const ended = Object.keys(j.layers).find((k) => j.layers[k].status === "done" && all[k]?.status !== "done");
    all = j.layers;
    renderSplits(all);
    if (ended) return showResult(id, player.paused ? all[ended].info.versions[0] : state.version);
  }
}
for (const box of document.querySelectorAll(".split")) box.querySelector("button").addEventListener("click", async () => {
  const id = state.current, kind = box.dataset.kind, fd = new FormData();
  fd.append("kind", kind);
  box.querySelector("button").disabled = true;
  try {
    const r = await fetch(`/api/jobs/${id}/split`, { method: "POST", body: fd });
    const j = await r.json();
    if (state.current !== id) return;
    if (!r.ok) throw new Error(j.detail);
    const now = await (await fetch(`/api/jobs/${id}`)).json();
    if (state.current === id) watchSplits(id, now.layers);
  } catch (e) { if (state.current === id) renderSplits({ ...state.layers, [kind]: { status: "error", message: e.message || "the split could not start." } }); }
});

// ---------- tune ----------
const EDGE = 0.05;  // seconds a clip's strength takes to ramp in and out
const lane = $("#lane");
function valueAt(line, t) {
  const p = line.pts;
  if (!p.length) return line.base;
  if (t <= p[0][0]) return p[0][1];
  for (let i = 1; i < p.length; i++) if (t <= p[i][0]) {
    const [a, u] = p[i - 1], [b, v] = p[i];
    return b === a ? v : u + ((v - u) * (t - a)) / (b - a);
  }
  return p.at(-1)[1];
}
// the line as points, with one at each end of the song
const points = (line) => (line.pts.length ? line.pts.map((p) => [...p]) : [[0, line.base], [player.duration, line.base]]);
function withClip(line, c, v) {
  const a = Math.max(0, c.start - EDGE), b = Math.min(player.duration, c.end + EDGE);
  const pts = points(line).filter(([t]) => t < a || t > b);
  pts.push([a, a > 0 ? valueAt(line, a) : v], [c.start, v], [c.end, v], [b, b < player.duration ? valueAt(line, b) : v]);
  return { base: line.base, pts: pts.sort((x, y) => x[0] - y[0]) };
}
// An edit starts from a copy of the line and ends in commitLine(), so one drag is one undo.
function editLine(change) {
  state.editing = state.editing || state.line;
  state.line = change(state.editing);
  $("#laneUndo").disabled = false;
  drawLane();
}
function commitLine() {
  if (state.editing) { state.undo.push(state.editing); state.editing = null; }
}
$("#laneUndo").addEventListener("click", () => {
  commitLine();
  if (state.undo.length) state.line = state.undo.pop();
  $("#laneUndo").disabled = !state.undo.length;
  showStrength();
});
function strengthText() {
  const s = +$("#strength").value;
  $("#strengthText").textContent = `${s} ${s === 0 ? "off" : s < 40 ? "subtle" : s < 80 ? "clear" : "robotic"}`;
}
function showStrength() {
  const c = state.clip;
  if (c) $("#strength").value = Math.round(valueAt(state.line, (c.start + c.end) / 2));
  else if (!state.line.pts.length) $("#strength").value = state.line.base;
  $("#laneNote").textContent = c ? "the slider sets the marked clip only." : "the slider sets the whole song. mark a clip above to set just that part,";
  strengthText();
  drawLane();
}
$("#strength").addEventListener("input", () => {
  const v = +$("#strength").value;
  strengthText();
  editLine((line) => (state.clip ? withClip(line, state.clip, v) : { base: v, pts: [] }));
});
$("#strength").addEventListener("change", commitLine);

function drawLane() {
  if (!lane.clientWidth) return;
  const k = devicePixelRatio, d = player.duration || 1;
  const w = lane.clientWidth * k, h = 90 * k, pad = 8 * k;
  if (lane.width !== Math.round(w)) lane.width = Math.round(w);
  if (lane.height !== Math.round(h)) lane.height = Math.round(h);
  const c = lane.getContext("2d"), X = (t) => (t / d) * w, Y = (s) => h - pad - (s / 100) * (h - 2 * pad);
  c.fillStyle = "#000"; c.fillRect(0, 0, w, h);
  if (state.clip) { c.fillStyle = "#2a2a2a"; c.fillRect(X(state.clip.start), 0, Math.max(k, X(state.clip.end - state.clip.start)), h); }
  const p = points(state.line);
  c.strokeStyle = "#fff"; c.lineWidth = 1.5 * k;
  c.beginPath();
  c.moveTo(0, Y(p[0][1]));
  for (const [t, s] of p) c.lineTo(X(t), Y(s));
  c.lineTo(w, Y(p.at(-1)[1]));
  c.stroke();
  c.fillStyle = "#fff";
  if (state.line.pts.length) for (const [t, s] of p) c.fillRect(X(t) - 3 * k, Y(s) - 3 * k, 6 * k, 6 * k);
  c.fillStyle = "#8a8a8a";
  c.font = `${11 * k}px "Courier New", monospace`;
  c.fillText("robotic", 4 * k, 12 * k);
  c.fillText("off", 4 * k, h - 4 * k);
  c.fillRect(X(dragTo ?? player.currentTime), 0, k, h);
}
let held = -1;  // index of the point being dragged
const laneAt = (e) => {
  const r = lane.getBoundingClientRect(), f = (v) => Math.min(1, Math.max(0, v));
  return [f((e.clientX - r.left) / r.width) * player.duration, Math.round(100 * f(1 - (e.clientY - r.top - 8) / (r.height - 16)))];
};
function nearPoint(e) {
  const r = lane.getBoundingClientRect();
  let best = -1, dist = 12;
  points(state.line).forEach(([t, s], i) => {
    const d = Math.hypot((t / player.duration) * r.width - (e.clientX - r.left), 8 + (1 - s / 100) * (r.height - 16) - (e.clientY - r.top));
    if (d < dist) { best = i; dist = d; }
  });
  return best;
}
lane.addEventListener("pointerdown", (e) => {
  if (e.button !== 0 || !player.duration) return;
  lane.setPointerCapture(e.pointerId);
  commitLine();
  held = nearPoint(e);
  if (held < 0) {
    const p = laneAt(e), pts = points(state.line);
    held = pts.findIndex(([t]) => t > p[0]);
    if (held < 0) held = pts.length;
    editLine((line) => ({ base: line.base, pts: [...pts.slice(0, held), p, ...pts.slice(held)] }));
    commitLine();
  }
});
lane.addEventListener("pointermove", (e) => {
  if (held < 0) return;
  let [t, s] = laneAt(e);
  editLine((line) => {
    const pts = points(line), last = pts.length - 1;
    if (held === 0 || held === last) t = pts[held][0];  // the two ends only move up and down
    else t = Math.min(pts[held + 1][0], Math.max(pts[held - 1][0], t));
    pts[held] = [t, s];
    return { base: line.base, pts };
  });
});
for (const ev of ["pointerup", "pointercancel"]) lane.addEventListener(ev, () => { held = -1; commitLine(); showStrength(); });
lane.addEventListener("dblclick", (e) => {
  const i = nearPoint(e);
  if (i <= 0 || i >= points(state.line).length - 1) return;
  editLine((line) => ({ base: line.base, pts: points(line).filter((_, k) => k !== i) }));
  commitLine();
  showStrength();
});
new ResizeObserver(drawLane).observe(lane);
player.addEventListener("loadedmetadata", showClip);
function renderTune(t) {
  $("#keyNote").textContent = t ? `sounds like ${t.detected_key === "chromatic" ? "no clear key" : t.detected_key}` : "auto listens for it";
  $("#tuneStatus").classList.remove("err");
  $("#tuneStatus").textContent = t ? `tuned ${t.curve ? "along your line" : `at ${t.strength}`} to ${t.key === "chromatic" ? "every note" : t.key}. moved ${t.mean_shift_cents} cents on average. the untuned vocal is still there.` : "";
}
$("#tune").addEventListener("click", async () => {
  const id = state.current, say = $("#tuneStatus"), b = $("#tune");
  const fd = new FormData();
  commitLine();
  fd.append("strength", state.line.base);
  if (state.line.pts.length) fd.append("curve", JSON.stringify(state.line.pts));
  fd.append("key", $("#key").value);
  b.disabled = true;
  say.classList.remove("err");
  say.textContent = "tuning... the first time on a song takes longest.";
  try {
    const r = await fetch(`/api/jobs/${id}/tune`, { method: "POST", body: fd });
    if (!r.ok) throw new Error((await r.json()).detail);
    state.rev++;
    if (state.current === id) await showResult(id, "tuned_vocal");
  } catch (e) {
    if (state.current === id) { say.classList.add("err"); say.textContent = e.message || "tuning failed"; }
  } finally { b.disabled = false; }
});

// ---------- clip: one marked stretch, shared by cut and tune ----------
const fine = (t) => `${Math.floor(t / 60)}:${(Math.floor((t % 60) * 10 + 1e-6) / 10).toFixed(1).padStart(4, "0")}`;
function setClip(a, b) {
  const d = player.duration || 0;
  commitLine();
  if (a === null || !d) state.clip = null;
  else {
    const [start, end] = [Math.min(a, b), Math.max(a, b)].map((t) => Math.min(d, Math.max(0, t)));
    state.clip = { start, end };
  }
  showClip();
}
function showClip() {
  const c = state.clip, d = player.duration || 1, el = $("#clip");
  el.hidden = $("#clipTools").hidden = !c;
  if (c) {
    el.style.left = `${(c.start / d) * 100}%`;
    el.style.width = `${((c.end - c.start) / d) * 100}%`;
    $("#clipFrom").value = fine(c.start);
    $("#clipTo").value = fine(c.end);
  }
  showStrength();
}
$("#clipStart").addEventListener("click", () => {
  const t = player.currentTime, c = state.clip;
  setClip(t, c && c.end > t ? c.end : player.duration);
});
$("#clipEnd").addEventListener("click", () => {
  const t = player.currentTime, c = state.clip;
  setClip(c && c.start < t ? c.start : 0, t);
});
$("#clipClear").addEventListener("click", () => { setClip(null); $("#clipResult").textContent = ""; });
$("#clipPlay").addEventListener("click", () => { seek(state.clip.start); state.stopAt = state.clip.end; player.play(); });
for (const [id, edge] of [["#clipFrom", "start"], ["#clipTo", "end"]]) $(id).addEventListener("change", (e) => {
  const m = e.target.value.trim().match(/^(?:(\d+):)?(\d+(?:[.,]\d+)?)$/);
  if (!m) return showClip();  // not a time: put the old one back
  const c = { ...state.clip, [edge]: (+m[1] || 0) * 60 + parseFloat(m[2].replace(",", ".")) };
  setClip(c.start, c.end);
});
$("#clipSave").addEventListener("click", async () => {
  const box = $("#clipResult"), b = $("#clipSave"), fd = new FormData();
  fd.append("version", state.version);
  fd.append("start", state.clip.start);
  fd.append("end", state.clip.end);
  fd.append("fmt", document.querySelector('input[name="fmt"]:checked').value);
  b.disabled = true;
  try {
    const r = await fetch(`/api/jobs/${state.current}/clip`, { method: "POST", body: fd });
    const j = await r.json();
    box.textContent = r.ok ? `saved ${VERSION_LABELS[state.version]}, ${j.seconds} s\n  -> ${j.file}\nin ${j.folder}\n` : j.detail;
    if (r.ok) box.append(openButton(j.folder));
  } catch { box.textContent = "the clip could not be saved."; }
  finally { b.disabled = false; }
});
function openButton(folder) {
  const open = document.createElement("button");
  open.className = "btn";
  open.textContent = "[ open folder ]";
  open.addEventListener("click", () => { const f = new FormData(); f.append("path", folder); fetch("/api/open-folder", { method: "POST", body: f }); });
  return open;
}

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
  box.append(openButton(j.folder));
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
