# ARCHITECTURE

## Strategy
LIBERATOR+ is an **orchestration and verification layer** around existing open neural separators, plus original DSP where nothing suitable exists (see `DECISIONS.md` D-001). It is not a new separation network.

## Data flow
```
song file ──► audio_io.load ──► ANALYZE ──► CORE (1..n models) ──► [ensemble] ──► raw_vocal
  (original untouched,                │                                             │
   copied into job folder)            ▼                                             ▼
                               source report               instrumental = mix − raw_vocal (exact)
raw_vocal ──► PURIFY stages ──► VERIFY gate ──► RESTORE stages ──► VERIFY gate ──► MASTER ──► loudness gain ──► final_vocal
                 (each candidate is kept only if VERIFY accepts it; otherwise rolled back)
```
Every arrow keeps `[2, n_samples]` float32 at the **source sample rate and exact source length**, so every export lines up with the original song in a DAW.

## Modules (`liberator/`)
| Module | Role | Notes |
|---|---|---|
| `audio_io.py` | Load WAV/FLAC/AIFF/OGG natively, MP3/M4A via ffmpeg; export 16/24-bit, 32f WAV, FLAC | Never resamples on export. |
| `analyze.py` | LUFS, true peak (4× oversampled), crest factor, clipping runs, stereo correlation, lossy low-pass cliff, reverb-decay proxy | Flags drive reporting; future: drive model selection. |
| `separate.py` | Wrapper around python-audio-separator. Disables its peak normalisation in-process (gain-exact), resamples to 44.1 kHz only when needed and back, pads/trims to exact length. One model resident at a time (6 GB VRAM). | `run_model` for any model; `separate` for vocals. |
| `ensemble.py` | avg_wave, max_spec, min_spec, band_split | Estimates are aligned, so waveform averaging is phase-safe. |
| `purify.py` | gap_expander, spectral_bleed_suppress, secondary_pass | Kept only where Exp 3 shows a benefit. |
| `restore.py` | Subtractive model restoration (de-reverb, de-noise) with parallel blend | Generative/vocoder methods excluded by rule. |
| `master.py` | adaptive high-pass (pYIN lowest f0), resonance cut-only EQ, adaptive de-esser, conditional gentle compression, pure-gain loudness with true-peak ceiling | All zero-phase/STFT, zero latency. |
| `tune.py` | Autotune: pYIN pitch track, key and tuning detection, TD-PSOLA, strength as one value or a line over time. | Runs on request after extraction, on the CPU. Makes `tuned_vocal`; never changes `final_vocal`. |
| `remix.py` | Beat from the song's drums (one exact tempo, or tracked beats when it drifts), WSOLA stretch onto a straight grid, key change by resampling with the vowel shape put back. | On request, on the CPU. Second 0 of the result is a bar line. The first beat of the bar is a guess the user can move. |
| `chop.py` | Suggests cuts at pauses (phrases) or at the dips between vowels (syllables); saves pieces named by note. | Only a start: every cut can be edited in the app. |
| `melody.py` | Least-cost path from the `tune.py` pitch track to steady notes, and a MIDI writer. | One voice at a time. |
| `toolkit.py` + `web/tools.js` | Routes and interface for these three. | Results are saved from their own steps and never change the other versions. |
| `verify.py` | Reference-free proxies and accept/reject rule, level-matched | Validity of proxies measured in Exp 3/4. |
| `metrics.py` | uSDR, SI-SDR, mel-domain bleed/missing, proxies | Lab and VERIFY. |
| `pipeline.py` | Mode configs, controller, export, JSON report | Modes are data, defined by benchmarks. |
| `desktop.py` + `LIBERATOR+.exe` | Own window (Edge WebView2 via pywebview), single instance, close warning, log file | Same server and models; the .exe only starts it. |
| `app.py` + `web/` | FastAPI on 127.0.0.1:7861, one GPU worker thread + FIFO queue, preview (level-matched A/B), spectrogram/waveform, export, open folder | Offline. No telemetry. |

## Lab (`lab/`)
`build_clips.py` (benchmark set), `synth_edm.py` (electronic stress instrumentals), `bench.py` (Exp 1), `experiments.py` (Exp 2–5), `summarize.py` (tables). Raw results in `lab/results/<exp>/results.jsonl`; separated estimates kept as 24-bit FLAC for listening.

## Resource model
- GPU: models run sequentially; a model is unloaded before the next loads. Peak VRAM per model is logged in every report.
- Disk: job folders in `outputs/jobs/<id>/` hold the original copy and report; exports go to `Desktop/LIBERATOR+/<song> (<mode>)/`, clips in its `clips` folder.
