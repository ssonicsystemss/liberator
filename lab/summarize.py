"""Aggregate results.jsonl -> markdown tables (mean and median over clips, split by set A/E)."""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent


def table(exp: str, key: str = "model", metrics=("usdr", "usdr_gopt", "si_sdr", "bleed_db", "missing_db", "rtf", "peak_vram_mb")):
    rows = [json.loads(l) for l in (ROOT / "results" / exp / "results.jsonl").read_text().splitlines()]
    rows = [r for r in rows if "error" not in r]
    errs = [json.loads(l) for l in (ROOT / "results" / exp / "results.jsonl").read_text().splitlines() if "error" in l]
    out = []
    for setname, prefix in (("Set A — MUSDB18-HQ real mixes", "A"), ("Set E — synthetic electronic, loud-mastered", "E"), ("Set E2 — hard synthetic electronic (vocal -9 dB, formant lead, reverb)", "H"), ("All clips", "")):
        g = defaultdict(list)
        for r in rows:
            if r["clip"].startswith(prefix):
                g[r[key]].append(r)
        ms = [m for m in metrics if any(m in r for rs in g.values() for r in rs)]
        out.append(f"\n**{setname}** (n clips per row shown)\n")
        out.append("| " + key + " | n | " + " | ".join(f"{m} mean" if m.startswith(("usdr", "si")) else m for m in ms) + " | usdr median |")
        out.append("|" + "---|" * (len(ms) + 3))
        order = sorted(g, key=lambda k: -np.mean([r["usdr"] for r in g[k]]))
        for k in order:
            rs = g[k]
            cells = [f"{np.mean([r[m] for r in rs if m in r]):.2f}" if any(m in r for r in rs) else "–" for m in ms]
            out.append(f"| {k} | {len(rs)} | " + " | ".join(cells) + f" | {np.median([r['usdr'] for r in rs]):.2f} |")
    if errs:
        out.append("\nFailures: " + "; ".join(f"{e[key] if key in e else e.get('model')} on {e['clip']}: {e['error'][:120]}" for e in errs))
    return "\n".join(out)


def best_per_clip(exp="exp1", key="model"):
    rows = [json.loads(l) for l in (ROOT / "results" / exp / "results.jsonl").read_text().splitlines()]
    rows = [r for r in rows if "error" not in r]
    by = defaultdict(list)
    for r in rows:
        by[r["clip"]].append(r)
    wins = defaultdict(int)
    lines = []
    for c in sorted(by):
        b = max(by[c], key=lambda r: r["usdr"])
        wins[b[key]] += 1
        lines.append(f"{c}: {b[key]} ({b['usdr']:.2f})")
    return dict(wins), lines


if __name__ == "__main__":
    exp = sys.argv[1]
    key = sys.argv[2] if len(sys.argv) > 2 else ("model" if exp == "exp1" else "method")
    print(table(exp, key))
    w, lines = best_per_clip(exp, key)
    print("\nWins per", key, w)
