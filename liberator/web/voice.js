"use strict";
// Voice shape and harmonies. Loaded after app.js and uses its helpers and state.
Object.assign(VERSION_LABELS, { shaped_vocal: "shaped vocal", stacked_vocal: "vocal + layers", layers: "layers only" });
const LAYERS = [["doubles", "doubles", "two loose copies, left and right"],
  ["third_up", "third above"], ["third_down", "third below"], ["fifth_up", "fifth above"], ["fifth_down", "fifth below"],
  ["octave_up", "octave above"], ["octave_down", "octave below"]];
const voiceJobs = {};  // the last job details per song, to see when a song changes

for (const [v, name, note] of LAYERS) {
  const l = document.createElement("label");
  l.className = "tick";
  l.innerHTML = `<input type="checkbox" value="${v}"><span class="box" aria-hidden="true"></span>${name}${note ? ` <span class="dim">(${note})</span>` : ""}`;
  $("#layers").appendChild(l);
}
const tickedLayers = () => [...document.querySelectorAll("#layers input:checked")].map((i) => i.value);

function shapeText() {
  const v = +$("#shape").value, a = Math.abs(v);
  $("#shapeText").textContent = v === 0 ? "0 untouched" : `${v > 0 ? "+" : ""}${v} ${a < 35 ? "a little " : a < 70 ? "" : "much "}${v < 0 ? "deeper" : "brighter"}`;
}
const levelText = () => { const v = +$("#level").value; $("#levelText").textContent = `${v} ${v < 35 ? "tucked behind" : v < 70 ? "supporting" : "up front"}`; };
$("#shape").addEventListener("input", shapeText);
$("#shape").addEventListener("dblclick", () => { $("#shape").value = 0; shapeText(); });
$("#level").addEventListener("input", levelText);

function fillSources(select, names, have, keep) {
  const offered = names.filter((v) => have.includes(v));
  const was = select.value, had = [...select.options].map((o) => o.value);
  select.replaceChildren(...offered.map((v) => new Option(VERSION_LABELS[v], v)));
  const added = offered.filter((v) => !had.includes(v)).at(-1);  // something new was made: carry on from there
  select.value = keep && !added && offered.includes(was) ? was : offered.at(-1);
}
function renderVoice(j) {
  const same = voiceJobs.shown === j.id;
  voiceJobs.shown = j.id;
  fillSources($("#shapeFrom"), ["final_vocal", "tuned_vocal"], j.versions, same);
  fillSources($("#stackFrom"), ["final_vocal", "tuned_vocal", "shaped_vocal"], j.versions, same);
  if (!same) {
    $("#shape").value = j.shape?.amount ?? 0;
    $("#level").value = j.harmonies?.level ?? 50;
    const on = j.harmonies ? [...j.harmonies.voices, ...(j.harmonies.doubles ? ["doubles"] : [])] : ["doubles"];
    document.querySelectorAll("#layers input").forEach((i) => (i.checked = on.includes(i.value)));
  }
  shapeText();
  levelText();
  const s = j.shape, h = j.harmonies;
  say("#shapeStatus", s ? `made from the ${VERSION_LABELS[s.source]} at ${s.amount > 0 ? "+" : ""}${s.amount}. same notes.` : "");
  say("#stackStatus", h ? `made from the ${VERSION_LABELS[h.source]}${h.key ? `, in ${h.key}` : ""}. `
    + `"layers only" is the same without the lead, for your own mix.` + (h.stack_gain_db < 0 ? ` turned down ${-h.stack_gain_db} db so it doesn't clip.` : "") : "");
}
function say(where, text, err = false) {
  $(where).classList.toggle("err", err);
  $(where).textContent = text;
}
async function make(button, status, path, fields, version, busy) {
  const id = state.current, b = $(button), fd = new FormData();
  for (const [k, v] of Object.entries(fields)) fd.append(k, v);
  b.disabled = true;
  say(status, busy);
  try {
    const r = await fetch(`/api/jobs/${id}/${path}`, { method: "POST", body: fd });
    if (!r.ok) throw new Error((await r.json()).detail);
    state.rev++;
    if (state.current === id) await showResult(id, version);
  } catch (e) {
    if (state.current === id) say(status, e.message || "that didn't work", true);
  } finally { b.disabled = false; }
}
$("#makeShape").addEventListener("click", () => make("#makeShape", "#shapeStatus", "shape",
  { amount: $("#shape").value, source: $("#shapeFrom").value }, "shaped_vocal", "shaping... the first time on a song takes longest."));
$("#makeStack").addEventListener("click", () => {
  const on = tickedLayers();
  if (!on.length) return say("#stackStatus", "tick at least one layer.", true);
  make("#makeStack", "#stackStatus", "harmonies", { doubles: on.includes("doubles"), voices: on.filter((v) => v !== "doubles").join(","),
    level: $("#level").value, key: $("#key").value, source: $("#stackFrom").value }, "stacked_vocal", "stacking... the first time on a song takes longest.");
});
