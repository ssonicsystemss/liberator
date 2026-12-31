"""LIBERATOR+ TOOLKIT: the web routes for remix, chop and melody. app.py plugs them in and lends what they need."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Callable

import numpy as np
from fastapi import APIRouter, Form, Header, HTTPException

from . import audio_io, chop, melody, remix, tune

VOCALS = ("final_vocal", "tuned_vocal")


def router(job: Callable, version: Callable, pitch: Callable, folder: Callable, wav: Callable, send_wav: Callable) -> APIRouter:
    """job(jid), version(jid, name) -> (result, audio), pitch(jid) -> tune.Analysis, folder(job) -> export folder,
    wav(audio, sr) -> preview bytes, send_wav(bytes, range header) -> response."""
    api = APIRouter(prefix="/api/jobs/{jid}")
    beats: dict[tuple, remix.Beat | None] = {}
    made: dict[str, dict] = {}            # the last remix of each song
    lock = threading.RLock()

    def beat_of(jid, bpm=None):
        with lock:
            if (jid, bpm) not in beats:
                res, inst = version(jid, "instrumental")
                beats[jid, bpm] = remix.find_beat(inst, res.sr, bpm)
            return beats[jid, bpm]

    def notes_of(jid):
        res, vocal = version(jid, "final_vocal")
        return melody.notes(vocal, res.sr, pitch(jid))

    def check_fmt(fmt):
        if fmt not in audio_io.EXPORT_FORMATS:
            raise HTTPException(400, f"Unknown format {fmt}")

    def check_bpm(bpm):
        if not (np.isfinite(bpm) and remix.BPM_MIN <= bpm <= remix.BPM_MAX):
            raise HTTPException(400, f"The bpm must be between {remix.BPM_MIN:.0f} and {remix.BPM_MAX:.0f}")

    def remixed(jid):
        if jid not in made:
            raise HTTPException(409, "Match the vocal to your track first")
        return made[jid]

    # ---------------- remix ----------------

    @api.post("/remix")
    def make_remix(jid: str, bpm: float = Form(...), key: str = Form("keep"), song_bpm: float = Form(0),
                   song_key: str = Form("auto"), first_beat: int = Form(0), vocal: str = Form("final_vocal")):
        """key: 'keep', or the key of the user's track. song_bpm 0 and song_key 'auto' mean: find it."""
        job(jid)
        check_bpm(bpm)
        if song_bpm:
            check_bpm(song_bpm)
        keys = tune.KEYS[1:]
        if key != "keep" and key not in keys or song_key != "auto" and song_key not in keys:
            raise HTTPException(400, "Unknown key")
        if vocal not in VOCALS:
            raise HTTPException(400, f"Unknown vocal {vocal}")
        res, audio = version(jid, vocal)
        beat = beat_of(jid, song_bpm or None)
        if beat is None:
            raise HTTPException(422, "No beat was found in this song. Type the song's bpm and try again")
        found, semis, cents = None, 0, 0.0
        if key != "keep":
            an = pitch(jid)
            found = an.key if song_key == "auto" else song_key
            if found == "chromatic":
                raise HTTPException(422, "No clear key was found in this song. Pick the song's key and try again")
            semis = remix.semitones(found, key)
            cents = -100 * an.tuning if abs(an.tuning) >= 0.03 else 0.0
        plan = remix.Plan(beat, bpm, first_beat % 4)
        out = remix.render(audio, res.sr, plan, semis + cents / 100)
        info = {"bpm": bpm, "song_bpm": round(beat.bpm, 2), "steady": beat.steady, "speed": round(plan.speed, 3),
                "octave": plan.octave, "semitones": semis, "cents": round(cents), "song_key": found,
                "key": remix.landed_key(found, semis) if found else None, "vocal": vocal, "first_beat": first_beat % 4,
                "seconds": round(out.shape[1] / res.sr, 2)}
        made[jid] = {"audio": out, "sr": res.sr, "plan": plan, "info": info}
        return info

    @api.get("/remix/audio")
    def remix_audio(jid: str, click: int = 0, range: str = Header("")):
        m = remixed(jid)
        if click not in m.setdefault("wav", {}):
            m["wav"][click] = wav(remix.with_clicks(m["audio"], m["sr"], m["info"]["bpm"]) if click else m["audio"], m["sr"])
        return send_wav(m["wav"][click], range)

    @api.post("/remix/save")
    def save_remix(jid: str, fmt: str = Form("wav24")):
        check_fmt(fmt)
        j, m = job(jid), remixed(jid)
        i = m["info"]
        base = " ".join(filter(None, [f"{j['name']} - {i['vocal']} {i['bpm']:g} bpm", i["key"]]))
        audio, peak = m["audio"], float(np.max(np.abs(m["audio"])))
        down = 0.0
        if peak > 1 and not fmt.endswith("f"):       # a stretched vocal can peak higher; turn it down, never clip it
            audio, down = audio * (0.99 / peak), 20 * np.log10(peak / 0.99)
        p = audio_io.save(_free(folder(j) / "remix", base, audio_io.EXPORT_FORMATS[fmt][2]), audio, m["sr"], fmt)
        return {"folder": str(p.parent), "file": p.name,
                "warning": f"turned down {down:.1f} db so it doesn't clip" if down else ""}

    # ---------------- chop ----------------

    @api.get("/peaks/{name}")
    def peaks(jid: str, name: str, rate: int = 200):
        """Loudest sample in each 1/rate s, 0..255 of the loudest in the song, for a waveform that can be zoomed."""
        res, a = version(jid, name)
        rate = int(np.clip(rate, 10, 1000))
        n = int(np.ceil(a.shape[1] / res.sr * rate))
        edges = np.minimum((np.arange(n) * res.sr / rate).astype(int), a.shape[1] - 1)
        p = np.maximum.reduceat(np.abs(a).max(0), edges)
        return {"rate": rate, "seconds": a.shape[1] / res.sr, "peaks": (255 * p / max(float(p.max()), 1e-6)).astype(int).tolist()}

    @api.get("/chops")
    def chops(jid: str, by: str = "phrases", detail: float = 50):
        if by not in ("phrases", "syllables") or not np.isfinite(detail):
            raise HTTPException(400, "Choose phrases or syllables")
        res, vocal = version(jid, "final_vocal")
        return {"pieces": chop.suggest(vocal, res.sr, by, detail), "notes": _plain(notes_of(jid))}

    @api.post("/chops/save")
    def save_chops(jid: str, pieces: str = Form(...), name: str = Form("final_vocal"), fmt: str = Form("wav24")):
        check_fmt(fmt)
        j = job(jid)
        res, a = version(jid, name)
        length = a.shape[1] / res.sr
        try:
            cuts = sorted([max(0.0, float(s)), min(length, float(e))] for s, e in json.loads(pieces))
            if not cuts or len(cuts) > 5000 or not np.isfinite(cuts).all():
                raise ValueError
        except (ValueError, TypeError):
            raise HTTPException(400, "The cuts could not be read")
        cuts = [c for c in cuts if c[1] - c[0] >= 0.02]
        if not cuts:
            raise HTTPException(400, "There is nothing long enough to save")
        out = _free(folder(j), f"chops {name.replace('_', ' ')}")
        paths = chop.save(out, j["name"], a, res.sr, cuts, notes_of(jid), fmt)
        return {"folder": str(out), "files": [p.name for p in paths]}

    # ---------------- melody ----------------

    def tune_for(jid, of):
        """Notes and tempo, for the vocal as it is in the song or as it was remixed."""
        ns = notes_of(jid)
        if not ns:
            raise HTTPException(422, "No sung notes were found in this vocal")
        if of == "remix":
            m = remixed(jid)
            return melody.moved(ns, m["plan"].warp, m["info"]["semitones"]), m["info"]["bpm"]
        beat = beat_of(jid)
        return ns, beat.bpm if beat else 120.0

    @api.get("/melody")
    def get_melody(jid: str, of: str = "song"):
        ns, bpm = tune_for(jid, of)
        return {"bpm": round(bpm, 2), "notes": _plain(ns)}

    @api.get("/melody/audio")
    def melody_audio(jid: str, of: str = "song", range: str = Header("")):
        ns, _ = tune_for(jid, of)
        if of == "remix":
            a, sr = remixed(jid)["audio"], remixed(jid)["sr"]
        else:
            res, a = version(jid, "final_vocal")
            sr = res.sr
        return send_wav(wav(melody.sketch(ns, a, sr), sr), range)

    @api.post("/melody/save")
    def save_melody(jid: str, of: str = Form("song")):
        ns, bpm = tune_for(jid, of)
        j = job(jid)
        base = f"{j['name']} - melody {round(bpm, 2):g} bpm" + (" remix" if of == "remix" else "")
        p = _free(folder(j) / "midi", base, ".mid")
        p = Path(f"{p}.mid")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(melody.midi_file(ns, bpm))
        return {"folder": str(p.parent), "file": p.name}

    return api


def _plain(ns):
    return [[round(n.start, 3), round(n.end, 3), n.pitch, n.velocity] for n in ns]


def _free(folder: Path, base: str, ext: str = "") -> Path:
    """folder/base, or folder/base (2) and so on when that is taken. Returned without ext; nothing is overwritten."""
    n, name = 1, base
    while (folder / f"{name}{ext}").exists():
        n += 1
        name = f"{base} ({n})"
    return folder / name
