"use strict";
// remix, chop and melody. Shares $, state, clock, esc, openButton and VERSION_LABELS with app.js.
const songs = {};  // what was typed and found, per song, so going back to a song brings it back
let song = null;   // the one on screen
const NOTE_NAMES = ["c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b"];
const noteName = (p) => NOTE_NAMES[p % 12] + (Math.floor(p / 12) - 1);
const api = async (path, body) => {
  const r = await fetch(`/api/jobs/${song.id}/${path}`, body ? { method: "POST", body } : {});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "that did not work");
  return j;
};
const form = (o) => { const f = new FormData(); for (const [k, v] of Object.entries(o)) f.append(k, v); return f; };
const chosenFormat = () => document.querySelector('input[name="fmt"]:checked').value;
const number = (s) => parseFloat(s.trim().replace(",", "."));

// Run one slow request: one press at a time, and an answer for a song no longer on screen is kept but not shown.
async function busy(button, line, text, work) {
  const mine = song;
  button.disabled = true;
  line.classList.remove("err");
  line.textContent = text;
  try { await work(mine); }
  catch (e) { if (song === mine) { line.classList.add("err"); line.textContent = e.message; } }
  finally { button.disabled = false; }
}
function saved(box, lines, folder) {
  box.textContent = [...lines, `in ${folder}`, ""].join("\n");
  box.append(openButton(folder));
}

// one sound at a time
const sounds = ["#player", "#rxPlayer", "#chPlayer", "#miPlayer"].map($);
for (const s of sounds) s.addEventListener("play", () => sounds.forEach((o) => o !== s && o.pause()));
for (const [b, p] of [["#rxPlay", "#rxPlayer"], ["#miPlay", "#miPlayer"]]) {
  $(b).addEventListener("click", () => ($(p).paused ? $(p).play() : $(p).pause()));
  $(p).addEventListener("play", () => ($(b).textContent = "[ pause ]"));
  $(p).addEventListener("pause", () => ($(b).textContent = "[ play ]"));
}

window.addEventListener("song", ({ detail: j }) => {
  const fresh = !song || song.id !== j.id;
  if (fresh) {
    if (song) song.fields = readFields();
    sounds.slice(1).forEach((s) => { s.pause(); s.removeAttribute("src"); });
    song = songs[j.id] = songs[j.id] || { id: j.id, undo: [], px: 60 };
  }
  for (const s of ["#remixStep", "#chopStep", "#midiStep"]) $(s).hidden = false;
  const pick = $("#rxVocal"), old = fresh ? null : pick.value;
  pick.innerHTML = "";
  for (const v of ["tuned_vocal", "final_vocal"]) if (j.versions.includes(v)) pick.add(new Option(VERSION_LABELS[v], v));
  if (old && [...pick.options].some((o) => o.value === old)) pick.value = old;
  if (!$("#rxKey").options.length) {
    const keys = [...$("#key").options].map((o) => o.value).filter((k) => !["auto", "chromatic"].includes(k));
    $("#rxKey").add(new Option("keep the song's key", "keep"));
    $("#rxSongKey").add(new Option("auto", "auto"));
    for (const k of keys) { $("#rxKey").add(new Option(k, k)); $("#rxSongKey").add(new Option(k, k)); }
  }
  if (!fresh) return;
  for (const [k, v] of Object.entries(song.fields || { "#rxSongBpm": "", "#rxSongKey": "auto", "#rxFirst": "0" })) $(k).value = v;
  for (const r of ["#rxResult", "#chResult", "#miResult"]) $(r).textContent = "";
  for (const s of ["#rxStatus", "#chStatus", "#miStatus"]) { $(s).textContent = ""; $(s).classList.remove("err"); }
  showRemix(); showChops(); showMelody();
});
const readFields = () => Object.fromEntries(["#rxBpm", "#rxKey", "#rxSongBpm", "#rxSongKey", "#rxFirst"].map((k) => [k, $(k).value]));

// ---------- remix ----------
$("#rxGo").addEventListener("click", () => {
  const bpm = number($("#rxBpm").value), own = $("#rxSongBpm").value.trim() ? number($("#rxSongBpm").value) : 0;
  const say = $("#rxStatus");
  if (!bpm || Number.isNaN(own)) { say.classList.add("err"); say.textContent = bpm ? "the song's bpm is not a number." : "type your track's bpm first."; return; }
  busy($("#rxGo"), say, "listening for the beat, then moving the voice onto it. the first time on a song takes longest.", async (mine) => {
    const f = form({ bpm, key: $("#rxKey").value, song_bpm: own, song_key: $("#rxSongKey").value, first_beat: $("#rxFirst").value, vocal: $("#rxVocal").value });
    mine.remix = await api("remix", f);
    mine.remixRev = (mine.remixRev || 0) + 1;
    if ($("#miOf").value === "remix") mine.melody = null;
    if (song !== mine) return;
    $("#rxResult").textContent = "";
    showRemix(); showMelody();
  });
});
function showRemix() {
  const r = song.remix;
  $("#rxTools").hidden = !r;
  $("#miOfRow").hidden = !r;
  if (!r) $("#miOf").value = "song";
  $("#rxBpmNote").textContent = r ? `${r.steady ? "" : "about "}${r.song_bpm}${r.steady ? "" : ", and it drifts"}` : "";
  $("#rxKeyNote").textContent = r?.song_key ? `sounds like ${r.song_key}` : "";
  if (!r) return;
  const by = Math.round((r.speed - 1) * 1000) / 10, out = [];
  out.push(by ? `${Math.abs(by)}% ${by > 0 ? "faster" : "slower"}` : "same speed");
  if (r.octave) out.push(`counted at ${r.octave > 0 ? "half" : "double"} time, so it isn't stretched further than needed`);
  if (!r.steady) out.push("drift straightened");
  if (r.key) out.push(r.semitones ? `${Math.abs(r.semitones)} semitone${Math.abs(r.semitones) > 1 ? "s" : ""} ${r.semitones > 0 ? "up" : "down"}, now in ${r.key}` : `already in ${r.key}, which shares your key's notes`);
  if (r.cents) out.push(`tuning corrected by ${r.cents} cents`);
  $("#rxStatus").textContent = `at ${r.bpm} bpm: ${out.join("; ")}. if it runs beside the metronome, type the song's bpm and match again.`;
  loadRemix(0);
}
function loadRemix(at) {
  const p = $("#rxPlayer"), playing = !p.paused;
  p.src = `/api/jobs/${song.id}/remix/audio?click=${$("#rxClick").checked ? 1 : 0}&r=${song.remixRev}`;
  p.addEventListener("loadedmetadata", () => { p.currentTime = at; if (playing) p.play(); }, { once: true });
}
$("#rxClick").addEventListener("change", () => loadRemix($("#rxPlayer").currentTime));
$("#rxSave").addEventListener("click", () => busy($("#rxSave"), $("#rxResult"), "saving...", async (mine) => {
  const j = await api("remix/save", form({ fmt: chosenFormat() }));
  if (song === mine) saved($("#rxResult"), ["saved", `  -> ${j.file}`, ...(j.warning ? [`note: ${j.warning}`] : [])], j.folder);
}));

// ---------- a long strip, drawn only where it is in view ----------
function strip(scroll, wide, canvas, height, paint) {
  const s = {
    px: 60, seconds: 1,
    at: (e) => (e.clientX - canvas.getBoundingClientRect().left + scroll.scrollLeft) / s.px,
    fit() { wide.style.width = `${Math.max(scroll.clientWidth, s.seconds * s.px)}px`; s.draw(); },
    draw() {
      const w = scroll.clientWidth, k = devicePixelRatio;
      if (!w) return;
      canvas.style.width = `${w}px`; canvas.style.height = `${height}px`;
      if (canvas.width !== Math.round(w * k)) canvas.width = Math.round(w * k);
      if (canvas.height !== Math.round(height * k)) canvas.height = Math.round(height * k);
      const c = canvas.getContext("2d");
      c.setTransform(k, 0, 0, k, 0, 0);
      c.fillStyle = "#000"; c.fillRect(0, 0, w, height);
      c.font = '11px "Courier New", monospace';
      const from = scroll.scrollLeft / s.px;
      paint(c, w, (t) => (t - from) * s.px, from, from + w / s.px);
    },
    show(a, b) {  // bring a stretch into view
      const left = a * s.px, right = b * s.px;
      if (left < scroll.scrollLeft || right > scroll.scrollLeft + scroll.clientWidth) scroll.scrollLeft = left - scroll.clientWidth * 0.1;
    },
  };
  scroll.addEventListener("scroll", s.draw);
  new ResizeObserver(() => s.fit()).observe(scroll);
  return s;
}

// ---------- chop ----------
const chCanvas = $("#chCanvas"), chPlayer = $("#chPlayer");
let grab = null, hearing = null;  // the edges being dragged; the piece being played
const chView = strip($("#chScroll"), $("#chWide"), chCanvas, 130, (c, w, X, from, to) => {
  if (!song?.pieces || !song.peaks) return;
  const { peaks, rate } = song.peaks;
  song.pieces.forEach(([a, b], i) => {
    if (b < from || a > to) return;
    c.fillStyle = i === song.picked ? "#4a4a4a" : i % 2 ? "#1a1a1a" : "#262626";
    c.fillRect(X(a), 0, X(b) - X(a), 130);
  });
  c.fillStyle = "#fff";
  const step = Math.max(1, chView.px / rate);
  for (let x = 0; x < w; x += step) {
    const i = Math.floor((from + x / chView.px) * rate), j = Math.max(i + 1, Math.floor((from + (x + step) / chView.px) * rate));
    if (i >= peaks.length) break;
    let p = 0;
    for (let q = i; q < Math.min(j, peaks.length); q++) p = Math.max(p, peaks[q]);
    const h = Math.max(1, (p / 255) * 88);
    c.fillRect(x, 78 - h / 2, Math.max(1, step - 0.5), h);
  }
  song.pieces.forEach(([a, b], i) => {
    if (b < from || a > to) return;
    c.fillStyle = "#fff";
    c.fillRect(X(a), 0, 1, 130); c.fillRect(X(b) - 1, 0, 1, 130);
    const text = pieceNote(a, b) || "-", room = X(b) - X(a);
    if (room > 7 * text.length + 8) { c.fillStyle = i === song.picked ? "#fff" : "#8a8a8a"; c.fillText(text, X(a) + 5, 13); }
  });
  if (!chPlayer.paused) { c.fillStyle = "#fff"; c.fillRect(X(chPlayer.currentTime), 0, 2, 130); }
});
function pieceNote(a, b) {  // the note held longest, as it will be named in the file
  const held = {};
  for (const [s, e, p] of song.notes) { const o = Math.min(b, e) - Math.max(a, s); if (o > 0) held[p] = (held[p] || 0) + o; }
  const best = Object.keys(held).reduce((m, p) => (m === null || held[p] > held[m] ? p : m), null);
  return best !== null && held[best] >= 0.04 ? noteName(+best) : "";
}
$("#chGo").addEventListener("click", () => busy($("#chGo"), $("#chStatus"), "listening for places to cut...", async (mine) => {
  const by = $("#chBy").value;
  const [j, peaks] = await Promise.all([api(`chops?by=${by}&detail=${$("#chDetail").value}`), mine.peaks || api("peaks/final_vocal?rate=400")]);
  if (mine.pieces?.length) mine.undo.push({ pieces: mine.pieces, picked: mine.picked });
  Object.assign(mine, { pieces: j.pieces, notes: j.notes, peaks, picked: -1, by, px: by === "phrases" ? 60 : 160 });
  if (song === mine) { $("#chResult").textContent = ""; showChops(); }
}));
$("#chBy").addEventListener("change", () => { if (song.pieces) $("#chGo").click(); });
$("#chDetail").addEventListener("change", () => { if (song.pieces) $("#chGo").click(); });
function showChops() {
  $("#chEdit").hidden = !song.pieces;
  if (!song.pieces) return;
  const n = song.pieces.length;
  $("#chStatus").classList.remove("err");
  $("#chStatus").textContent = n ? `${n} piece${n > 1 ? "s" : ""}. edges you move and pieces you remove here change what is saved.` : "no singing was found to cut.";
  const p = song.picked, next = song.pieces[p + 1];
  $("#chJoin").disabled = p < 0 || !next;
  $("#chDrop").disabled = p < 0;
  $("#chUndo").disabled = !song.undo.length;
  $("#chSave").disabled = !n;
  chView.seconds = song.peaks.seconds; chView.px = song.px;
  chView.fit();
}
function change(pieces, picked = song.picked) {
  song.undo.push({ pieces: song.pieces, picked: song.picked });
  Object.assign(song, { pieces, picked });
  showChops();
}
$("#chUndo").addEventListener("click", () => { Object.assign(song, song.undo.pop()); showChops(); });
$("#chDrop").addEventListener("click", () => {
  const i = song.picked;
  if (i < 0) return;
  change(song.pieces.filter((_, k) => k !== i), Math.min(i, song.pieces.length - 2));
});
$("#chJoin").addEventListener("click", () => {
  const i = song.picked, p = song.pieces;
  change([...p.slice(0, i), [p[i][0], p[i + 1][1]], ...p.slice(i + 2)]);
  hear(i);
});
function zoom(by) {
  const mid = ($("#chScroll").scrollLeft + $("#chScroll").clientWidth / 2) / song.px;
  song.px = chView.px = Math.min(1600, Math.max($("#chScroll").clientWidth / chView.seconds, song.px * by));
  chView.fit();
  $("#chScroll").scrollLeft = mid * song.px - $("#chScroll").clientWidth / 2;
  chView.draw();
}
$("#chIn").addEventListener("click", () => zoom(2));
$("#chOut").addEventListener("click", () => zoom(0.5));

// Pieces are heard from the version chosen in step 4, the same one that is saved.
function hear(i) {
  song.picked = i;
  showChops();
  const [a, b] = song.pieces[i];
  chView.show(a, b);
  const src = `/api/jobs/${song.id}/audio/${state.version}?match=0&r=${state.rev}`;
  hearing = b;
  const go = () => { chPlayer.currentTime = a; chPlayer.play().catch(() => {}); };
  if (chPlayer.getAttribute("src") !== src) { chPlayer.src = src; chPlayer.addEventListener("loadedmetadata", go, { once: true }); }
  else if (chPlayer.readyState) go();
}
(function follow() {
  if (!chPlayer.paused) {
    if (hearing !== null && chPlayer.currentTime >= hearing) { hearing = null; chPlayer.pause(); }
    chView.draw();
  }
  if (!$("#miPlayer").paused) { miView.show($("#miPlayer").currentTime, $("#miPlayer").currentTime); miView.draw(); }
  requestAnimationFrame(follow);
})();
chPlayer.addEventListener("pause", chView.draw);

const pieceAt = (t) => song.pieces.findIndex(([a, b]) => t >= a && t < b);
function edgesNear(t) {  // where two pieces touch, both edges move together
  const reach = 6 / chView.px;
  let best = null;
  song.pieces.forEach((p, i) => [0, 1].forEach((side) => {
    const d = Math.abs(p[side] - t);
    if (d <= reach && (!best || d < best.d)) best = { d, i, side };
  }));
  if (!best) return null;
  const { i, side } = best, p = song.pieces, edges = [[i, side]];
  if (side === 1 && p[i + 1] && p[i + 1][0] - p[i][1] < 1e-3) edges.push([i + 1, 0]);
  if (side === 0 && p[i - 1] && p[i][0] - p[i - 1][1] < 1e-3) edges.push([i - 1, 1]);
  return edges;
}
chCanvas.addEventListener("pointerdown", (e) => {
  if (e.button !== 0 || !song.pieces) return;
  const t = chView.at(e), edges = edgesNear(t);
  if (edges) { chCanvas.setPointerCapture(e.pointerId); grab = { edges, before: song.pieces, moved: false }; return; }
  const i = pieceAt(t);
  if (i >= 0) hear(i);
});
chCanvas.addEventListener("pointermove", (e) => {
  if (!song?.pieces) return;
  if (!grab) { chCanvas.style.cursor = edgesNear(chView.at(e)) ? "ew-resize" : "pointer"; return; }
  const MIN = 0.03, p = grab.before;
  let lo = 0, hi = chView.seconds;
  for (const [i, side] of grab.edges) {  // stay inside this piece, and out of the ones beside it
    if (side === 0) { hi = Math.min(hi, p[i][1] - MIN); if (grab.edges.length === 1 && p[i - 1]) lo = Math.max(lo, p[i - 1][1]); }
    else { lo = Math.max(lo, p[i][0] + MIN); if (grab.edges.length === 1 && p[i + 1]) hi = Math.min(hi, p[i + 1][0]); }
  }
  const t = Math.min(hi, Math.max(lo, chView.at(e)));
  song.pieces = p.map((q, i) => { const r = [...q]; for (const [k, side] of grab.edges) if (k === i) r[side] = t; return r; });
  grab.moved = true;
  chView.draw();
});
for (const ev of ["pointerup", "pointercancel"]) chCanvas.addEventListener(ev, () => {
  if (!grab) return;
  const { before, moved, edges } = grab;
  grab = null;
  if (!moved) return;
  const now = song.pieces;
  song.pieces = before;
  change(now, edges[0][0]);
});
chCanvas.addEventListener("dblclick", (e) => {
  const t = chView.at(e), i = pieceAt(t);
  if (i < 0 || edgesNear(t)) return;
  const [a, b] = song.pieces[i];
  if (t - a < 0.03 || b - t < 0.03) return;
  change([...song.pieces.slice(0, i), [a, t], [t, b], ...song.pieces.slice(i + 1)], i);
});
$("#chScroll").addEventListener("keydown", (e) => {
  const n = song?.pieces?.length;
  if (!n) return;
  const to = { ArrowRight: Math.min(n - 1, song.picked + 1), ArrowLeft: Math.max(0, song.picked - 1), Enter: Math.max(0, song.picked) }[e.key];
  if (to !== undefined) { e.preventDefault(); hear(to); }
  else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); $("#chDrop").click(); }
});
$("#chSave").addEventListener("click", () => busy($("#chSave"), $("#chResult"), "saving...", async (mine) => {
  const j = await api("chops/save", form({ pieces: JSON.stringify(mine.pieces), name: state.version, fmt: chosenFormat() }));
  if (song !== mine) return;
  const some = j.files.slice(0, 4).map((f) => `  -> ${f}`);
  if (j.files.length > 4) some.push(`  -> and ${j.files.length - 4} more`);
  saved($("#chResult"), [`saved ${j.files.length} pieces of the ${VERSION_LABELS[state.version]}`, ...some], j.folder);
}));

// ---------- melody ----------
const miView = strip($("#miScroll"), $("#miWide"), $("#miCanvas"), 160, (c, w, X, from, to) => {
  const m = song?.melody;
  if (!m) return;
  const all = m.notes.map((n) => n[2]), lo = Math.min(...all) - 1, hi = Math.max(...all) + 1;
  const row = 156 / (hi - lo + 1), Y = (p) => 2 + (hi - p) * row;
  c.fillStyle = "#161616";
  for (let p = lo; p <= hi; p++) if ([1, 3, 6, 8, 10].includes(p % 12)) c.fillRect(0, Y(p), w, row);
  const beat = 60 / m.bpm;
  c.fillStyle = "#3a3a3a";
  if (m.of === "remix") for (let t = Math.ceil(from / (4 * beat)) * 4 * beat; t < to; t += 4 * beat) c.fillRect(X(t), 0, 1, 160);
  for (const [a, b, p] of m.notes) {
    if (b < from || a > to) continue;
    c.fillStyle = "#fff";
    c.fillRect(X(a), Y(p) + 0.5, Math.max(2, X(b) - X(a) - 1), Math.max(2, row - 1));
    if (row >= 9 && X(b) - X(a) > 26) { c.fillStyle = "#000"; c.fillText(noteName(p), X(a) + 3, Y(p) + row / 2 + 4); }
  }
  c.fillStyle = "#fff";
  c.fillRect(X($("#miPlayer").currentTime), 0, 1, 160);
});
$("#miGo").addEventListener("click", () => busy($("#miGo"), $("#miStatus"), "following the voice...", async (mine) => {
  const of = $("#miOf").value;
  mine.melody = { ...(await api(`melody?of=${of}`)), of };
  mine.melodyRev = (mine.melodyRev || 0) + 1;
  if (song === mine) { $("#miResult").textContent = ""; showMelody(); }
}));
$("#miOf").addEventListener("change", () => { if (song.melody) $("#miGo").click(); });
function showMelody() {
  const m = song.melody, p = $("#miPlayer");
  $("#miEdit").hidden = !m;
  if (!m) { p.pause(); $("#miStatus").textContent = ""; return; }
  $("#miStatus").classList.remove("err");
  $("#miStatus").textContent = `${m.notes.length} notes at ${m.bpm} bpm. vibrato and slides are smoothed into plain notes.`;
  p.src = `/api/jobs/${song.id}/melody/audio?of=${m.of}&r=${song.melodyRev}`;
  miView.seconds = m.notes.at(-1)[1] + 1;
  miView.fit();
}
$("#miPlayer").addEventListener("seeked", () => miView.draw());
$("#miCanvas").addEventListener("click", (e) => { $("#miPlayer").currentTime = Math.max(0, miView.at(e)); });
$("#miSave").addEventListener("click", () => busy($("#miSave"), $("#miResult"), "saving...", async (mine) => {
  const j = await api("melody/save", form({ of: mine.melody.of }));
  if (song === mine) saved($("#miResult"), ["saved", `  -> ${j.file}`, `set your project to ${mine.melody.bpm} bpm and start it where the vocal file starts.`], j.folder);
}));
