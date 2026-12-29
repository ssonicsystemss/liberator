#!/bin/bash
cd /c/wow/liberator
P=.venv/Scripts/python.exe
BASE=avg_viperx_kim
F2="it/s\|%|\|WARNING - common\|cudart\|onnxruntime.ai\|RuntimeWarning\|lvl = "
$P lab/experiments.py exp5 $BASE 2>&1 | grep -v "$F2" | tail -1; echo "EXP5 DONE"
$P lab/experiments.py exp3 $BASE mel_band_roformer_vocals_fv4_gabox.ckpt 2>&1 | grep -v "$F2" | tail -1; echo "EXP3 DONE"
$P lab/experiments.py exp4 $BASE dereverb_mel_band_roformer_less_aggressive_anvuew_sdr_18.8050.ckpt denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt 2>&1 | grep -v "$F2" | tail -1; echo "EXP4 DONE"
