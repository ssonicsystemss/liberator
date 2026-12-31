# LIBERATOR+
**sonicsystems** · *Free the voice.*

LIBERATOR+ turns a finished song into a clean, isolated vocal you can drop straight into FL Studio or any DAW, and lets you tune it and cut clips from it. It runs entirely on your PC: no uploads, no accounts.

## Use it
1. Double-click **`LIBERATOR+.exe`**. It opens in its own window. Keep the .exe in this folder; to start it from the Desktop or taskbar, make a shortcut to it. Closing the window quits LIBERATOR+, and it asks first if songs are still running or not exported yet. (`LIBERATOR+.bat` still works as a fallback and uses your browser.)
2. Drop a song (WAV, FLAC, MP3, AIFF, OGG, M4A) onto the big panel. Drop several to queue them.
3. Pick a quality:
   - **Quick**: one fast model. A 4-minute song takes about 2 minutes. Good for drafts.
   - **Studio** (recommended): two complementary models blended, with quieter gaps between phrases. The best measured quality. A 4-minute song takes about 10 minutes on a GTX 1660 SUPER.
   - **Raw**: the Studio blend with nothing else applied.
   Under **Options** you can add extras. Each is a trade-off, so they're off by default: *Extra clean* (less bleed, slightly thinner), *Dry vocal* (removes the song's reverb; echo or delay may only get quieter), *Low cut*, *Soften S sounds*, *Normalise level*, *Remove repeating sounds* (for a chop or FX that repeats every bar on the vocal; roughly halves it).
4. Press **Extract vocal**. The signal path lights up stage by stage. Afterwards each stage shows whether it was kept, or rolled back because it made things worse.
5. Preview: switch between *Original mix*, *Raw vocal*, *Final vocal* and *Instrumental*. By default the vocal keeps its original level, so it sits exactly right against the instrumental. Leave **Match loudness** ticked when comparing, so a louder version doesn't fool your ears. Click or drag in the preview to move around; arrow keys jump 5 seconds, or 0.1 with Shift.
6. Cut (optional): press **start here** and **end here**, or Shift-drag in the preview, then **save clip**. It saves the version you're listening to.
7. Tune (optional): set the **strength** from subtle to robotic and press **autotune**. The key is found for you; pick another if it's wrong. With a clip marked, the slider sets only that part. You can also draw the strength as a line over the whole song. The untuned vocal is always kept.
8. Export: choose WAV 24-bit (default), 16-bit, 32-bit float or FLAC, tick the versions you want and press **Export**. Files land on your Desktop in `LIBERATOR+\<song> (<mode>)\`, together with a processing report. **[ open folder ]** opens it.
9. Remix (optional): type your track's bpm, pick its key and press **match to my track**. LIBERATOR+ takes the beat from the song's drums, straightens a song that drifts, and moves the vocal onto your grid. Play it with the metronome to check. If it runs beside the clicks, type the song's own bpm; if the bar starts in the wrong place, shift it with **bar starts**. The saved file begins on a bar line. Small moves sound best: the further the bpm or key, the more you hear it.
10. Chop (optional): press **find cuts** for phrases or syllables. Click a piece to hear it, drag an edge to move a cut, double-click to add one. The pieces come from the version you're listening to and are named by note, with middle C as c4 (FL Studio calls the same key C5, Ableton C3).
11. Melody to midi (optional): press **find the notes**, listen (vocal left, notes right), save. It fits the song, or your remix if you made one. It follows one voice, so stacked harmonies confuse it.

Exports keep the song's sample rate and exact length, so they line up at bar one with the original in your DAW.

## Using it on a laptop
- **Windows laptop with an NVIDIA graphics card** (4 GB or more, e.g. RTX 3050 or newer): runs like the desktop.
- **Windows laptop without one** (Intel or AMD graphics only): runs on the processor with exactly the same sound, but much slower. On a 6-core desktop processor a 4-minute song took ≈13 min in Quick and ≈1 hour in Studio; laptops are typically 1–2× slower again. LIBERATOR+ notices this, shows a note and preselects Quick.
- **Mac**: not supported yet (the launcher and installer are Windows-only).
- Needs about 8 GB of free disk space and 16 GB of RAM (8 GB may be too little for Studio).

To set it up on the laptop, copy the LIBERATOR+ folder **without** `.venv`, `models`, `outputs` and `lab\data`. Then double-click `install.bat` on the laptop; it downloads about 5 GB once.

## Coming from LIBERATOR 0.4 or a LIBERATOR+ test version
Close the app first. Either way works:
- **Update in place:** unzip the new version over the old folder. From LIBERATOR 0.4 nothing needs installing; start `LIBERATOR+.exe`. From a LIBERATOR+ test version (0.1 or 0.2), run `install.bat` once, because those borrowed their engine and models from the LIBERATOR folder.
- **Fresh folder:** unzip next to the old folder and run `install.bat`. It reuses the old models instead of downloading them again, and the new folder doesn't depend on the old one afterwards.

There is nothing to uninstall: the old app is only its folder. Before you delete it, move out anything of your own that you kept in there.

## Install (first time only)
Double-click `install.bat` (or just `LIBERATOR+.exe`, which offers to run the installer if needed). It needs internet once to fetch about 5 GB of libraries and models. Requirements: Windows 10/11, an NVIDIA GPU with ≥4 GB VRAM (tested on a GTX 1660 SUPER 6 GB). It also runs on the CPU, but much more slowly.

For developers: Python 3.12 venv at `.venv`, exact versions in `requirements.lock`. Run the server with `.venv\Scripts\python -m liberator.app`, the app window with `-m liberator.desktop` (log: `outputs\liberator.log`). Rebuild the .exe with `.venv\Scripts\python launcher\build.py`.

## Limits
Separation can't recover what the mix destroyed. Clipped, heavily compressed or low-bitrate sources will keep some artifacts. Vocals that share the same notes and timbre as a synth lead can't be fully pulled apart. LIBERATOR+'s report says what it measured; it doesn't promise more than it can verify.
