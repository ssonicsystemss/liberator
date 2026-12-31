"""Server side of voice shape and harmonies: makes the versions shaped_vocal, layers and stacked_vocal on request."""
from __future__ import annotations

import weakref

import numpy as np
from fastapi import APIRouter, Form, HTTPException

from . import tune, voice

SOURCES = ("final_vocal", "tuned_vocal", "shaped_vocal")


def router(get_job, get_version, base_pitch, lock) -> APIRouter:
    """get_job(jid) and get_version(jid, name) come from the app; base_pitch(jid) is the final vocal's analysis."""
    api = APIRouter()
    made_from: dict[tuple, weakref.ref] = {}     # (job, version) -> the audio it was made from
    pitch_of: list[tuple] = []                   # the last few (audio, analysis) of tuned vocals

    def pitch(jid, name):
        """Pitch analysis that fits this version. Shaping never moves the pitch marks, so it shares its source's."""
        res, audio = get_version(jid, name)
        base = base_pitch(jid)
        if name == "shaped_vocal":
            source = made_from[jid, name]()      # gone if the tuned vocal was made again since
            audio = audio if source is None else source
        if audio is res.versions["final_vocal"]:
            return base
        for ref, an in pitch_of:
            if ref() is audio:
                return an
        an = tune.analyse(audio, np.zeros((2, 1024), np.float32), res.sr)
        an.key, an.tuning = base.key, base.tuning
        pitch_of.append((weakref.ref(audio), an))
        del pitch_of[:-3]
        return an

    def check_source(name, allowed):
        if name not in allowed:
            raise HTTPException(400, f"Can't start from {name}")

    def finish(jid, res, step, info):
        res.report[step] = info
        get_job(jid).update({"versions": list(res.versions), step: info})
        return info

    @api.post("/api/jobs/{jid}/shape")
    def shape(jid: str, amount: int = Form(0), source: str = Form("final_vocal")):
        """Deeper or brighter voice, same notes."""
        check_source(source, SOURCES[:2])
        if not -100 <= amount <= 100:
            raise HTTPException(400, "The shape must be between -100 and 100")
        get_job(jid)
        with lock:
            res, audio = get_version(jid, source)
            res.versions["shaped_vocal"] = voice.shape(audio, res.sr, pitch(jid, source), amount)
            made_from[jid, "shaped_vocal"] = weakref.ref(audio)
            return finish(jid, res, "shape", {"amount": amount, "source": source})

    @api.post("/api/jobs/{jid}/harmonies")
    def harmonies(jid: str, doubles: bool = Form(False), voices: str = Form(""), level: int = Form(50),
                  key: str = Form("auto"), source: str = Form("final_vocal")):
        """Extra layers from the same vocal: `layers` holds them alone, `stacked_vocal` is the lead plus the layers."""
        check_source(source, SOURCES)
        names = [v for v in voices.split(",") if v]
        if any(v not in voice.VOICES for v in names):
            raise HTTPException(400, "Unknown harmony")
        if not names and not doubles:
            raise HTTPException(400, "Tick at least one layer")
        if key != "auto" and key not in tune.KEYS:
            raise HTTPException(400, f"Unknown key {key}")
        if not 1 <= level <= 100:
            raise HTTPException(400, "The level must be between 1 and 100")
        get_job(jid)
        with lock:
            res, audio = get_version(jid, source)
            an = pitch(jid, source) if names else None
            if names and not an.segments:
                raise HTTPException(422, "No sung notes were found in this vocal, so there is nothing to harmonise")
            if names and key in ("auto", "chromatic"):   # harmonies need a scale to walk along
                key = an.key
            extra = voice.layers(audio, res.sr, an, key, doubles, names, level)
            stacked = audio + extra
            peak = float(np.abs(stacked).max())
            if peak > 0.98:                      # both by the same amount, so lead and layers still add up
                stacked *= 0.98 / peak
            res.versions["layers"], res.versions["stacked_vocal"] = extra, stacked
            return finish(jid, res, "harmonies", {
                "doubles": doubles, "voices": names, "level": level, "key": key if names else None, "source": source,
                "stack_gain_db": round(min(0.0, 20 * np.log10(0.98 / max(peak, 1e-9))), 1)})

    return api
