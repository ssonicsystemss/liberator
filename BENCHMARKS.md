# BENCHMARKS — reproducible measurements

Hardware: GTX 1660 SUPER 6 GB, i5-9600K, 16 GB RAM, Windows 11. Software: `requirements.lock`.
Reproduce: `bash lab/run_exp1.sh` (or `python lab/build_clips.py` then `python lab/bench.py exp1 <models…>`), then `python lab/summarize.py exp1`.
Raw rows: `lab/results/exp1/results.jsonl`. Separated audio for listening: `lab/results/exp1/<model>/<clip>.flac`.

## Metrics
- **uSDR** (dB, higher better): utterance-level SDR, the MDX'23/MVSEP definition, on 30 s stereo clips at 44.1 kHz.
- **SI-SDR** (dB): scale-invariant SDR, mono.
- **bleed_db** (lower = less instrumental leakage): mel-domain energy in the estimate *above* the reference, relative to reference energy. Our own definition, not comparable with MVSEP "bleedless".
- **missing_db** (lower = fuller vocal): mel-domain reference energy *absent* from the estimate.
- **RTF**: processing seconds / audio seconds (lower = faster); includes model I/O, excludes model loading.
- **VRAM**: peak PyTorch allocation (ONNX models: torch allocation only, so understated).

## Clip sets
- **Set A** (14 clips): 30 s vocal-active excerpts from 14 MUSDB18-HQ *test* songs (rock, pop, folk, electronic, hip-hop; male and female). Deterministic selection (seed 7).
- **Set E** (10 clips): two Set A vocals over procedurally generated hardstyle, rawstyle, frenchcore, trance and DnB instrumentals, hard-clipped loud master (trance unclipped). Reference = pre-clip vocal.
- **Set E2** (10 clips): harder variant added after Exp 1 (see EXPERIMENTS.md). Vocal 9 dB below the instrumental, a formant-filtered synth lead in the vocal register, reverb, heavy saturation and clipping.

## Experiment 1 — baseline separation (2026-11-26), 216 runs, 0 failures

### Set A — real mixes (n = 14)
| Model | uSDR mean | uSDR median | SI-SDR | bleed_db | missing_db | RTF | VRAM MB |
|---|---|---|---|---|---|---|---|
| BS-RoFormer viperx 1297 (`model_bs_roformer_ep_317_sdr_12.9755`) | **12.64** | **12.64** | **12.74** | −13.17 | **−10.67** | 1.37 | 1620 |
| Mel-Band RoFormer Kim (`vocals_mel_band_roformer`) | 12.31 | 11.93 | 12.35 | −13.46 | −10.08 | **0.22** | 2017 |
| Mel-Band RoFormer Gabox FV4 | 12.00 | 11.77 | 12.04 | −14.06 | −9.44 | 0.22 | 2017 |
| Mel-Band RoFormer becruily | 11.97 | 11.78 | 12.00 | −12.95 | −10.10 | 0.36 | 2017 |
| Mel-Band RoFormer unwa Big Beta 4 | 11.93 | 11.58 | 11.98 | −12.45 | −10.53 | 0.76 | 2675 |
| MDX23C InstVoc HQ | 11.53 | 11.70 | 11.51 | −13.32 | −9.39 | 0.83 | 1482 |
| MDX-Net Voc FT (ONNX) | 10.17 | 9.88 | 10.74 | **−17.87** | −6.03 | 0.10 | 142* |
| HT-Demucs FT | 9.19 | 9.55 | 8.98 | −12.78 | −7.62 | 0.29 | 1043 |
| BS-RoFormer unwa Resurrection | 7.14 | 6.71 | 6.28 | −16.24 | −4.64 | 0.39 | 1738 |

### Set E — synthetic electronic (n = 10)
| Model | uSDR mean | bleed_db | missing_db |
|---|---|---|---|
| BS-RoFormer viperx 1297 | **20.53** | −16.40 | **−14.62** |
| Mel-Band becruily | 19.63 | −16.24 | −13.61 |
| Mel-Band Kim | 19.59 | −16.65 | −13.49 |
| Mel-Band Gabox FV4 | 19.51 | **−18.45** | −12.07 |
| Mel-Band unwa Big Beta 4 | 19.08 | −15.34 | −13.77 |
| MDX23C InstVoc HQ | 17.11 | −15.35 | −11.91 |
| MDX-Net Voc FT | 15.67 | −18.77 | −8.70 |
| BS-RoFormer Resurrection | 14.05 | −16.04 | −8.52 |
| HT-Demucs FT | 12.93 | −16.42 | −9.18 |

### Set E2 — hard synthetic electronic (n = 10)
| Model | uSDR mean | uSDR median | bleed_db | missing_db |
|---|---|---|---|---|
| BS-RoFormer viperx 1297 | **12.13** | **12.35** | −12.13 | **−10.02** |
| Mel-Band Kim | 11.97 | 12.32 | **−13.10** | −9.04 |
| Mel-Band becruily | 11.86 | 12.13 | −11.86 | −9.76 |
| Mel-Band Gabox FV4 | 11.81 | 12.10 | −12.83 | −9.06 |
| Mel-Band unwa Big Beta 4 | 11.57 | 11.82 | −11.91 | −9.38 |
| MDX23C InstVoc HQ | 9.38 | 9.50 | −12.20 | −7.00 |
| HT-Demucs FT | 6.09 | 6.24 | −10.20 | −4.98 |
| MDX-Net Voc FT | 5.63 | 6.36 | −7.43 | −6.01 |
| BS-RoFormer Resurrection | 4.30 | 6.68 | −6.37 | −5.99 |

Per style (mean of top-5 RoFormers): DnB hardest (≈ 8.9 dB), trance/hardstyle/frenchcore ≈ 12–13 dB, rawstyle easiest (≈ 13.7 dB). Resurrection and MDX-Net drop to ≤ 0.6 dB on some DnB/trance clips, because they keep the vocal-like formant lead as "vocal".

### Paired comparison, viperx 1297 vs Kim (same clips)
| Set | Mean uSDR diff (viperx − Kim) | SD | Range | viperx better on |
|---|---|---|---|---|
| A | +0.34 dB | 0.87 | −2.22 … +1.47 | 12 / 14 |
| E | +0.95 dB | 0.47 | +0.34 … +1.90 | 10 / 10 |
| E2 | +0.15 dB | 0.33 | — | 7 / 10 (Kim wins both rawstyle clips) |

Best model per clip (uSDR): viperx 22/24, Big Beta 4 1/24, Kim 1/24.

\* ONNX VRAM not captured by the PyTorch counter.

### Caveats (read before trusting these numbers)
1. **Possible training-set contamination.** Community models may have been trained on MUSDB18 including the test split. All vocals in Sets A/E/E2 come from MUSDB test songs. A model that saw these vocals during training would be flattered. Mitigation planned: test on non-MUSDB vocals (owner's own tracks, T14).
2. Set E turned out *easier* than real mixes (≈ +7 dB SDR for every model), so it doesn't represent real hardstyle difficulty. Set E2 was added for that reason.
3. SDR/bleed are objective proxies. Naturalness and artifacts need listening tests (T13).

## End-to-end validation on a full song (T12, 2026-11-26)
`python -m tests.e2e_full_song`: "Side Effects Project – Sing With Me" (MUSDB18-HQ test, 4:04, electronic/hip-hop). Raw results in `outputs/e2e/e2e_results.json`.
| Case | Processing time | × real-time | Exact length | raw vocal + instrumental = mix | uSDR vs reference |
|---|---|---|---|---|---|
| STUDIO, 44.1 kHz WAV | 579 s | 2.37 | yes | yes (max error −150 dB) | 17.65 dB |
| QUICK, 48 kHz 256 kb/s MP3 (decode + resample path) | 110 s | 0.45 | yes (48 kHz kept) | yes (−145 dB) | – |
| RAW, WAV | 527 s | 2.16 | yes | yes | 17.65 dB |
| QUICK + extra clean, dry, low cut, soften S, normalise | 360 s | 1.48 | yes | yes | – |
All exports: 24-bit PCM, source sample rate, frame count identical to the source. Full-song time is higher than the clip RTFs suggest (≈1.7) because of per-song model loading and the overlap-add at song length. Optimisation backlog: T25.

## Experiment 6 — repeating-sound suppression (2026-11-26)
Raw rows: `lab/results/exp6/results.jsonl` (34 clips), `lab/results/exp6/fullsong.jsonl` (5 full songs). Reproduce: `python lab/exp6_repeat.py medium 4 1.0 18 1.5`, `python lab/exp6_fullsong.py`. Summary in EXPERIMENTS.md (target −6.5 dB; normal full songs −0.29 dB SDR mean, −0.55 worst).
