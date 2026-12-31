"""LIBERATOR+ local app server (FastAPI). Runs fully offline on 127.0.0.1.

One GPU worker thread processes a FIFO queue (batch processing = several uploads queued).
Uploaded originals are copied into the job folder and never modified.
"""
from __future__ import annotations

import io
import json
import queue
import re
import shutil
import threading
import time
import traceback
import uuid
import webbrowser
from pathlib import Path

import numpy as np
import soundfile as sf
import librosa
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import audio_io, layers, pipeline, tune
from .analyze import loudness_lufs

ROOT = Path(__file__).resolve().parents[1]
JOBS_DIR = ROOT / "outputs" / "jobs"
def _desktop() -> Path:
    """The user's real Desktop folder (follows OneDrive/folder redirection), via the Windows Known Folder API."""
    try:
        import ctypes
        from ctypes import wintypes
        from uuid import UUID

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD), ("Data4", wintypes.BYTE * 8)]

        u = UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641")  # FOLDERID_Desktop
        g = GUID(u.fields[0], u.fields[1], u.fields[2], (wintypes.BYTE * 8).from_buffer_copy(u.bytes[8:]))
        p = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
            path = Path(p.value)
            ctypes.windll.ole32.CoTaskMemFree(p)
            if path.is_dir():
                return path
    except Exception:
        pass
    home = Path.home() / "Desktop"
    return home if home.is_dir() else ROOT / "outputs"


EXPORT_DIR = _desktop() / "LIBERATOR+"
WEB = Path(__file__).parent / "web"
ALLOWED = {".wav", ".flac", ".mp3", ".aif", ".aiff", ".ogg", ".m4a"}

app = FastAPI(title="LIBERATOR+")
app.mount("/static", StaticFiles(directory=WEB), name="static")

JOBS: dict[str, dict] = {}
RESULTS: dict[str, pipeline.Result] = {}
PITCH: dict[str, tune.Analysis] = {}  # one pitch analysis per finished job, so turning the dial again is quick
TUNE_LOCK = threading.Lock()
Q: "queue.Queue[str | tuple[str, str]]" = queue.Queue()  # a job id, or (job id, layer kind) for a split after extraction


def _worker():
    while True:
        jid = Q.get()
        if isinstance(jid, tuple):
            try:
                _split(*jid)
            finally:
                Q.task_done()
            continue
        job = JOBS[jid]
        job.update(status="running", started=time.time())

        def prog(p, msg):
            job["progress"], job["message"] = round(p, 3), msg

        try:
            res = pipeline.run(job["source"], job["mode"], job.get("custom"), progress=prog)
            RESULTS[jid] = res
            job.update(status="done", report=json.loads(json.dumps(res.report, default=pipeline._json_default)),
                       versions=[k for k in res.versions], finished=time.time())
            (Path(job["dir"]) / "report.json").write_text(json.dumps(job["report"], indent=1))
        except Exception as e:
            job.update(status="error", message=_friendly(e), detail=traceback.format_exc(limit=3))
        finally:
            Q.task_done()


def _split(jid: str, kind: str):
    """Take a finished vocal apart (layers.py). Runs on the worker, because only one model fits on the card at a time."""
    job, res = JOBS[jid], RESULTS[jid]
    st = job["layers"][kind]
    first_time = not (layers.MODEL_DIR / layers.LAYERS[kind]["model"]).exists()
    st.update(status="running", message="downloading the model, once..." if first_time else "loading the model...")

    def prog(p):
        st.update(progress=round(p, 3), message="separating")

    try:
        made, info = layers.split(res.versions[layers.source_version(kind, res.report)], res.sr, kind, prog)
        res.versions.update(made)
        res.report.setdefault("layers", {})[kind] = info
        job["versions"] = list(res.versions)
        st.update(status="done", progress=1.0, message=info["note"], info=info)
    except Exception as e:
        offline = first_time and not (layers.MODEL_DIR / layers.LAYERS[kind]["model"]).exists()
        st.update(status="error", message="The model for this could not be downloaded. Check your internet connection and try again."
                  if offline else _friendly(e))


def _friendly(e: Exception) -> str:
    s = str(e)
    if "out of memory" in s.lower():
        return "The graphics card ran out of memory. Close other GPU programs, or choose Quick mode, and try again."
    if "decode" in s.lower():
        return "This file could not be read as audio. Try exporting it again as WAV or FLAC."
    return f"Processing stopped: {s[:240]}"


threading.Thread(target=_worker, daemon=True).start()


@app.get("/", response_class=HTMLResponse)
def index():
    # Version the asset URLs by file time so a normal reload always picks up interface changes.
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for name in ("style.css", "app.js"):
        html = html.replace(f"/static/{name}\"", f"/static/{name}?v={int((WEB / name).stat().st_mtime)}\"")
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@app.get("/api/modes")
def modes():
    return {"modes": {k: {"description": v["description"]} for k, v in pipeline.MODES.items()},
            "options": pipeline.OPTION_TEXT, "keys": tune.KEYS, "device": _device()}


GPU_FALLBACK_REASON: str | None = None  # set by check_gpu() when a GPU exists but can't be used


def check_gpu() -> None:
    """Run before PyTorch is imported in this process. Probes the GPU in a child process; if the card is too old for
    this PyTorch build (needs compute capability 7.5+, i.e. GTX 16 / RTX 20 or newer) or has < 3 GB memory, hide it
    so everything runs on the processor instead of crashing with 'no kernel image'."""
    global GPU_FALLBACK_REASON
    import os
    import subprocess
    import sys

    probe = ("import json,torch\nok=torch.cuda.is_available()\n"
             "print(json.dumps({'ok':ok,'name':torch.cuda.get_device_name(0) if ok else '',"
             "'cap':list(torch.cuda.get_device_capability(0)) if ok else [],"
             "'mem':torch.cuda.get_device_properties(0).total_memory if ok else 0,'arch':torch.cuda.get_arch_list() if ok else []}))")
    try:
        out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=120).stdout.strip().splitlines()[-1]
        info = json.loads(out)
    except Exception:
        return
    if not info["ok"]:
        return
    major, minor = info["cap"]
    # A build for sm_XY also runs on sm_XZ with Z >= Y (same major version).
    supported = any(a.startswith(f"sm_{major}") and int(a[len(f"sm_{major}"):] or 0) <= minor for a in info["arch"])
    if not supported:
        GPU_FALLBACK_REASON = f"{info['name']} is too old for the installed engine"
    elif info["mem"] < 3 * 2**30:
        GPU_FALLBACK_REASON = f"{info['name']} has under 3 gb of memory"
    if GPU_FALLBACK_REASON:
        os.environ["CUDA_VISIBLE_DEVICES"] = "-1"


def _device() -> dict:
    """Which processor will do the work. Measured CPU-only speed (i5-9600K, 2026-11-26): Quick 3.3x, Studio ~15x
    the song's length; same output as on the GPU."""
    try:
        import torch
        if torch.cuda.is_available():
            return {"gpu": True, "name": torch.cuda.get_device_name(0)}
    except Exception:
        pass
    why = GPU_FALLBACK_REASON or "no nvidia graphics card found"
    return {"gpu": False, "name": "processor", "reason": why}


@app.post("/api/jobs")
async def create_job(file: UploadFile = File(...), mode: str = Form("STUDIO"), options: str = Form("")):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(400, f"{ext or 'This file type'} is not supported. Use WAV, FLAC, MP3, AIFF, OGG or M4A.")
    if mode not in pipeline.MODES:
        raise HTTPException(400, f"Unknown mode {mode}")
    opts = [o for o in options.split(",") if o]
    bad = [o for o in opts if o not in pipeline.OPTION_TEXT]
    if bad:
        raise HTTPException(400, f"Unknown option {bad[0]}")
    custom = json.dumps({"base": mode, "options": opts}) if opts else ""
    label = mode if not opts else f"{mode}+{len(opts)}"
    mode = "CUSTOM" if opts else mode
    jid = uuid.uuid4().hex[:10]
    d = JOBS_DIR / jid
    d.mkdir(parents=True)
    src = d / f"original{ext}"
    with src.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    JOBS[jid] = {"id": jid, "name": Path(file.filename).stem, "mode": mode, "label": label, "source": str(src), "dir": str(d),
                 "status": "queued", "progress": 0.0, "message": "Waiting in queue",
                 "custom": json.loads(custom) if custom else None, "created": time.time()}
    Q.put(jid)
    return {"id": jid}


@app.get("/api/jobs")
def list_jobs():
    return [_public(j) for j in sorted(JOBS.values(), key=lambda j: j["created"])]


@app.get("/api/jobs/{jid}")
def get_job(jid: str):
    return _public(_job(jid), full=True)


def _public(j, full=False):
    keys = ["id", "name", "mode", "label", "status", "progress", "message", "versions", "tune", "layers"]
    if full:
        keys += ["report"]
    return {k: j.get(k) for k in keys}


def _job(jid):
    if jid not in JOBS:
        raise HTTPException(404, "No such job")
    return JOBS[jid]


def _version(jid, version):
    res = RESULTS.get(jid)
    if res is None or version not in res.versions:
        raise HTTPException(404, "That version is not available yet")
    return res, res.versions[version]


PREVIEWS: list[tuple] = []  # the last few (audio, match, wav bytes), so jumping around doesn't encode the song again
PREVIEW_LOCK = threading.Lock()


@app.get("/api/jobs/{jid}/audio/{version}")
def audio(jid: str, version: str, match: int = 0, range: str = Header("")):
    """16-bit WAV preview. match=1 -> level-matched to -18 LUFS so A/B compares quality, not loudness.
    Serves byte ranges: without them the player cannot jump to another point in the song."""
    res, a = _version(jid, version)
    with PREVIEW_LOCK:
        wav = next((w for src, m, w in PREVIEWS if src is a and m == match), None)
        if wav is None:
            wav = _preview_wav(a, res.sr, match)
            PREVIEWS.append((a, match, wav))
            del PREVIEWS[:-3]
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-store"}
    want = re.fullmatch(r"bytes=(\d*)-(\d*)", range.strip())
    if not want or want.groups() == ("", ""):
        return Response(wav, media_type="audio/wav", headers=headers)
    first, last = want.groups()
    n = len(wav)
    if first:
        lo, hi = int(first), min(int(last or n - 1), n - 1)
    else:  # "bytes=-500": the last 500
        lo, hi = max(0, n - int(last)), n - 1
    if lo > hi:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{n}"})
    return Response(wav[lo:hi + 1], 206, {**headers, "Content-Range": f"bytes {lo}-{hi}/{n}"}, "audio/wav")


def _preview_wav(a: np.ndarray, sr: int, match: int) -> bytes:
    if match:
        l = loudness_lufs(a, sr)
        if l > -69:
            a = a * 10 ** ((-18.0 - l) / 20)
    buf = io.BytesIO()
    sf.write(buf, np.clip(a.T, -1, 1), sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


@app.get("/api/jobs/{jid}/visual/{version}")
def visual(jid: str, version: str, width: int = 900):
    """Waveform peaks + log-frequency spectrogram (uint8) for canvas drawing."""
    res, a = _version(jid, version)
    mono = a.mean(0)
    n = len(mono)
    w = max(100, min(width, 2000))
    edges = np.linspace(0, n, w + 1).astype(int)
    peaks = [float(np.max(np.abs(mono[edges[i]:edges[i + 1]])) if edges[i + 1] > edges[i] else 0) for i in range(w)]
    y = librosa.resample(mono, orig_sr=res.sr, target_sr=22050) if res.sr != 22050 else mono
    hop = max(256, len(y) // w)
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=hop))
    freqs = librosa.fft_frequencies(sr=22050, n_fft=2048)
    bands = np.geomspace(40, 11000, 129)
    rows = []
    for lo, hi in zip(bands[:-1], bands[1:]):
        m = (freqs >= lo) & (freqs < hi)
        rows.append(S[m].mean(0) if m.any() else S[np.argmin(np.abs(freqs - lo))])
    D = 20 * np.log10(np.stack(rows) + 1e-7)
    D = np.clip((D + 90) / 90, 0, 1)
    D = (D * 255).astype(np.uint8)[::-1]
    return JSONResponse({"peaks": peaks, "spec": D.tolist(), "duration": n / res.sr})


@app.post("/api/jobs/{jid}/tune")
def tune_vocal(jid: str, strength: int = Form(50), key: str = Form("auto"), curve: str = Form("")):
    """Autotune the final vocal into its own version. The untuned versions are never changed.
    curve: optional JSON [[seconds, strength], ...] for a strength that changes over the song."""
    try:
        points = [[float(t), float(s)] for t, s in json.loads(curve)] if curve else None
        if points is not None and (not points or len(points) > 2000 or not np.isfinite(points).all()):
            raise ValueError
    except (ValueError, TypeError):
        raise HTTPException(400, "The strength line could not be read")
    job = _job(jid)
    res, vocal = _version(jid, "final_vocal")
    if key != "auto" and key not in tune.KEYS:
        raise HTTPException(400, f"Unknown key {key}")
    with TUNE_LOCK:
        if jid not in PITCH:
            PITCH[jid] = tune.analyse(vocal, res.versions["instrumental"], res.sr)
        an = PITCH[jid]
        if not an.segments:
            raise HTTPException(422, "No sung notes were found in this vocal")
        tuned, info = tune.apply(vocal, res.sr, an, strength, key, points)
        info["detected_key"] = an.key
        res.versions["tuned_vocal"] = tuned
        res.report["tune"] = info
        job.update(versions=list(res.versions), tune=info)
    return info


@app.post("/api/jobs/{jid}/split")
def split_vocal(jid: str, kind: str = Form(...)):
    """Queue a split of the finished vocal: kind "lead" (lead / backing) or "reverb" (dry voice / reverb)."""
    job = _job(jid)
    if kind not in layers.LAYERS:
        raise HTTPException(400, f"Unknown split {kind}")
    if jid not in RESULTS:
        raise HTTPException(409, "This job has not finished yet")
    done = job.setdefault("layers", {})
    if done.get(kind, {}).get("status") not in ("queued", "running", "done"):  # the same split twice gives the same files
        done[kind] = {"status": "queued", "progress": 0.0, "message": "waiting for the song before it"}
        Q.put((jid, kind))
    return done[kind]


@app.post("/api/jobs/{jid}/export")
def export(jid: str, fmt: str = Form("wav24"), versions: str = Form("final_vocal,raw_vocal,instrumental")):
    job = _job(jid)
    res = RESULTS.get(jid)
    if res is None:
        raise HTTPException(409, "This job has not finished yet")
    out = EXPORT_DIR / f"{job['name']} ({job['label']})"
    paths = pipeline.export(res, out, job["name"], fmt=fmt, which=tuple(v for v in versions.split(",") if v))
    job["exports"] = [str(p) for p in paths]
    return {"folder": str(out), "files": [p.name for p in paths],
            "warnings": res.report.get("export_warnings", [])}


@app.post("/api/jobs/{jid}/clip")
def clip(jid: str, version: str = Form(...), start: float = Form(...), end: float = Form(...), fmt: str = Form("wav24")):
    """Save one stretch of one version as its own file. Never overwrites an earlier clip."""
    job = _job(jid)
    res, a = _version(jid, version)
    if fmt not in audio_io.EXPORT_FORMATS:
        raise HTTPException(400, f"Unknown format {fmt}")
    if not (np.isfinite(start) and np.isfinite(end)):
        raise HTTPException(400, "Those times could not be read")
    i, j = max(0, round(start * res.sr)), min(a.shape[1], round(end * res.sr))
    if j - i < 0.05 * res.sr:
        raise HTTPException(400, "The clip is too short. Move its start and end further apart.")
    part = a[:, i:j].copy()
    k = int(0.003 * res.sr)  # 3 ms fades, so a cut in the middle of a sound doesn't click
    if i > 0:
        part[:, :k] *= np.linspace(0, 1, k, dtype=np.float32)
    if j < a.shape[1]:
        part[:, -k:] *= np.linspace(1, 0, k, dtype=np.float32)
    stamp = "-".join(f"{int(t // 60)}m{t % 60:04.1f}s" for t in (int(i / res.sr * 10) / 10, int(j / res.sr * 10) / 10))
    out = EXPORT_DIR / f"{job['name']} ({job['label']})" / "clips"
    base = f"{job['name']} - {version} {stamp}"
    ext, n, name = audio_io.EXPORT_FORMATS[fmt][2], 1, base
    while (out / f"{name}{ext}").exists():
        n += 1
        name = f"{base} ({n})"
    p = audio_io.save(out / name, part, res.sr, fmt)
    return {"folder": str(out), "file": p.name, "seconds": round((j - i) / res.sr, 2)}


@app.get("/api/jobs/{jid}/download/{filename}")
def download(jid: str, filename: str):
    job = _job(jid)
    for p in job.get("exports", []):
        if Path(p).name == filename:
            return FileResponse(p, filename=filename)
    raise HTTPException(404, "Export the file first")


@app.post("/api/open-folder")
def open_folder(path: str = Form(...)):
    p = Path(path).resolve()
    if EXPORT_DIR.resolve() not in p.parents and p != EXPORT_DIR.resolve():
        raise HTTPException(400, "Only LIBERATOR+ export folders can be opened")
    import os
    os.startfile(str(p))  # noqa: S606 (Windows Explorer)
    return {"ok": True}


SHOW_WINDOW = None  # set by desktop.py: brings the app window to the front


@app.post("/api/show")
def show_window():
    if SHOW_WINDOW is None:
        return {"shown": False}
    SHOW_WINDOW()
    return {"shown": True}


def _already_running(port: int) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/modes", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def main(port: int = 7861, open_browser: bool = True):
    import uvicorn
    if _already_running(port):
        # One instance is the design: it queues songs, and a second copy would only compete for the same GPU.
        print("LIBERATOR+ is already running. Opening it in your browser. Drop several songs there to queue them.")
        if open_browser:
            webbrowser.open(f"http://127.0.0.1:{port}")
        return
    check_gpu()  # must run before anything imports torch in this process
    if GPU_FALLBACK_REASON:
        print(f"Note: {GPU_FALLBACK_REASON}; LIBERATOR+ will use the processor (same sound, slower).")
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    if open_browser:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    import sys
    main(open_browser="--no-browser" not in sys.argv)
