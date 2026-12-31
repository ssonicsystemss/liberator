# LIBERATOR+

free the voice. drop in a song, get the vocal out, tune it, cut it.

runs on your own pc. no uploads, no accounts. made by sonicsystems.

![LIBERATOR+](docs/screenshot.png)

## hear it

vocals pulled from full songs in studio mode, a few seconds each:

- [crystalclear](https://raw.githubusercontent.com/ssonicsystemss/liberator/main/docs/samples/crystalclear.mp3)
- [lostintime](https://raw.githubusercontent.com/ssonicsystemss/liberator/main/docs/samples/lostintime.mp3)
- [thick](https://raw.githubusercontent.com/ssonicsystemss/liberator/main/docs/samples/thick.mp3)

## new in 1.0

LIBERATOR is now LIBERATOR+. same extraction, plus:

- **tune**: autotune, one dial from subtle to robotic. it finds the key by itself.
- **strength line**: tune only the parts you want, as hard as you want.
- **cut**: mark a start and end, save that part as a clip.
- **move around**: click or drag in the preview. it used to jump back to the start.
- song names with a dot in them no longer make exports overwrite each other.

## added since

- **remix**: type your track's bpm and key, the vocal comes out matching. it takes the beat from the song's drums.
- **chop**: cut the vocal into phrases or syllables, move any cut, save the pieces named by note.
- **melody to midi**: play the sung melody on any instrument.

## install

you need windows 10 or 11, about 8 gb of free space, and ideally an nvidia card with 4 gb or more (gtx 16 series or newer). without one it still works, just much slower.

1. [download the zip](https://github.com/ssonicsystemss/liberator/archive/refs/heads/main.zip) and unpack it where you want to keep it.
2. double-click `install.bat`. it downloads about 5 gb, once. if it stops, run it again.
3. double-click `LIBERATOR+.exe`. keep it in its folder; make a shortcut if you want it on your desktop.

windows may warn about an unknown publisher, because the files aren't signed.

had LIBERATOR before? close it, unpack this over the old folder and start `LIBERATOR+.exe`. nothing to uninstall. [more on moving over](docs/GUIDE.md#coming-from-liberator-04-or-a-liberator-test-version)

## use

drop a song, pick quick or studio, extract, listen, tune, export. files land on your desktop in a folder called LIBERATOR+, lined up with the original so they drop straight into your daw.

more: [guide](docs/GUIDE.md) / [benchmarks](BENCHMARKS.md) / [how it works](ARCHITECTURE.md)

## credits

the separation models are made by viperx, kimberley jensen, gabox and anvuew, and run through [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator). they are downloaded during install, not included here, and have their own terms: see [licenses](LICENSES.md). meant for personal use.
