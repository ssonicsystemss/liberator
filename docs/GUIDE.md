# LIBERATOR
**sonicsystems** · *Free the voice.*

LIBERATOR turns a finished song into a clean, isolated vocal you can drop straight into FL Studio or any DAW. It runs entirely on your PC: no uploads, no accounts.

## Use it
1. Double-click **`LIBERATOR.exe`**. It opens in its own window. Keep the .exe in this folder; to start it from the Desktop or taskbar, make a shortcut to it. Closing the window quits LIBERATOR, and it asks first if songs are still running or not exported yet. (`LIBERATOR.bat` still works as a fallback and uses your browser.)
2. Drop a song (WAV, FLAC, MP3, AIFF, OGG, M4A) onto the big panel. Drop several to queue them.
3. Pick a quality:
   - **Quick**: one fast model. A 4-minute song takes about 2 minutes. Good for drafts.
   - **Studio** (recommended): two complementary models blended, with quieter gaps between phrases. The best measured quality. A 4-minute song takes about 10 minutes on a GTX 1660 SUPER.
   - **Raw**: the Studio blend with nothing else applied.
   Under **Options** you can add extras. Each is a trade-off, so they're off by default: *Extra clean* (less bleed, slightly thinner), *Dry vocal* (removes the song's reverb; echo or delay may only get quieter), *Low cut*, *Soften S sounds*, *Normalise level*, *Remove repeating sounds* (for a chop or FX that repeats every bar on the vocal; roughly halves it).
4. Press **Extract vocal**. The signal path lights up stage by stage. Afterwards each stage shows whether it was kept, or rolled back because it made things worse.
5. Preview: switch between *Original mix*, *Raw vocal*, *Final vocal* and *Instrumental*. By default the vocal keeps its original level, so it sits exactly right against the instrumental. Leave **Match loudness** ticked when comparing, so a louder version doesn't fool your ears.
6. Export: choose WAV 24-bit (default), 16-bit, 32-bit float or FLAC, tick the versions you want and press **Export**. Files land on your Desktop in `LIBERATOR\<song> (<mode>)\`, together with a processing report. **[ open folder ]** opens it.

Exports keep the song's sample rate and exact length, so they line up at bar one with the original in your DAW.

## Using it on a laptop
- **Windows laptop with an NVIDIA graphics card** (4 GB or more, e.g. RTX 3050 or newer): runs like the desktop.
- **Windows laptop without one** (Intel or AMD graphics only): runs on the processor with exactly the same sound, but much slower. On a 6-core desktop processor a 4-minute song took ≈13 min in Quick and ≈1 hour in Studio; laptops are typically 1–2× slower again. LIBERATOR notices this, shows a note and preselects Quick.
- **Mac**: not supported yet (the launcher and installer are Windows-only).
- Needs about 8 GB of free disk space and 16 GB of RAM (8 GB may be too little for Studio).

To set it up on the laptop, copy the LIBERATOR folder **without** `.venv`, `models`, `outputs` and `lab\data`. Then double-click `install.bat` on the laptop; it downloads about 5 GB once.

## Install (first time only)
Double-click `install.bat` (or just `LIBERATOR.exe`, which offers to run the installer if needed). It needs internet once to fetch about 5 GB of libraries and models. Requirements: Windows 10/11, an NVIDIA GPU with ≥4 GB VRAM (tested on a GTX 1660 SUPER 6 GB). It also runs on the CPU, but much more slowly.

For developers: Python 3.12 venv at `.venv`, exact versions in `requirements.lock`. Run the server with `.venv\Scripts\python -m liberator.app`, the app window with `-m liberator.desktop` (log: `outputs\liberator.log`). Rebuild the .exe with `.venv\Scripts\python launcher\build.py`.

## Limits
Separation can't recover what the mix destroyed. Clipped, heavily compressed or low-bitrate sources will keep some artifacts. Vocals that share the same notes and timbre as a synth lead can't be fully pulled apart. LIBERATOR's report says what it measured; it doesn't promise more than it can verify.
