#!/bin/bash
cd /c/wow/liberator
until grep -q "E2 DONE" lab/results_exp1_hard.log 2>/dev/null; do sleep 20; done
P=.venv/Scripts/python.exe
V=model_bs_roformer_ep_317_sdr_12.9755.ckpt
K=vocals_mel_band_roformer.ckpt
F=mel_band_roformer_vocals_fv4_gabox.ckpt
B=mel_band_roformer_vocals_becruily.ckpt
F2="it/s\|%|\|WARNING - common\|cudart\|onnxruntime.ai"
echo "EXP2 START"; $P lab/experiments.py exp2 $V $K 2>&1 | grep -v "$F2" | tail -2
$P lab/experiments.py exp2 $V $K $F 2>&1 | grep -v "$F2" | tail -1
$P lab/experiments.py exp2 $V $B 2>&1 | grep -v "$F2" | tail -1; echo "EXP2 DONE"
$P lab/experiments.py exp5 $V 2>&1 | grep -v "$F2" | tail -1; echo "EXP5 DONE"
$P lab/experiments.py exp3 $V $K 2>&1 | grep -v "$F2" | tail -1; echo "EXP3 DONE"
$P lab/experiments.py exp4 $V dereverb_mel_band_roformer_less_aggressive_anvuew_sdr_18.8050.ckpt denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt 2>&1 | grep -v "$F2" | tail -1; echo "EXP4 DONE"
