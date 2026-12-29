# LIBERATOR

free the voice. drop in a song, get the vocal out.

runs on your own pc. no uploads, no accounts. made by sonicsystems.

![LIBERATOR](docs/screenshot.png)

## hear it

vocals pulled from full songs in studio mode, a few seconds each:

- [crystalclear](https://raw.githubusercontent.com/ssonicsystemss/liberator/main/docs/samples/crystalclear.mp3)
- [lostintime](https://raw.githubusercontent.com/ssonicsystemss/liberator/main/docs/samples/lostintime.mp3)
- [thick](https://raw.githubusercontent.com/ssonicsystemss/liberator/main/docs/samples/thick.mp3)

## install

you need windows 10 or 11, about 8 gb of free space, and ideally an nvidia card with 4 gb or more (gtx 16 series or newer). without one it still works, just much slower.

1. [download the zip](https://github.com/ssonicsystemss/liberator/archive/refs/heads/main.zip) and unpack it where you want to keep it.
2. double-click `install.bat`. it downloads about 5 gb, once. if it stops right after installing uv, run it again.
3. double-click `LIBERATOR.exe`. keep it in its folder; make a shortcut if you want it on your desktop.

windows may warn about an unknown publisher, because the files aren't signed.

## use

drop a song, pick quick or studio, extract, listen, export. files land on your desktop in a folder called LIBERATOR, lined up with the original so they drop straight into your daw.

more: [guide](docs/GUIDE.md) / [benchmarks](BENCHMARKS.md) / [how it works](ARCHITECTURE.md)

## credits

the separation models are made by viperx, kimberley jensen, gabox and anvuew, and run through [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator). they are downloaded during install, not included here, and have their own terms: see [licenses](LICENSES.md). meant for personal use.
