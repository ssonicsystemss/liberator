#!/bin/bash
# Wait for MUSDB18-HQ, extract test split, build clips, run Experiment 1 on the shortlist.
set -e
cd /c/wow/liberator
Z=lab/data/musdb18hq.zip
until [ "$(stat -c %s $Z)" = "22656664047" ]; do sleep 10; done
echo "download complete"
if [ "$(ls lab/data/musdb18hq/test 2>/dev/null | wc -l)" != "50" ]; then
  .venv/Scripts/python.exe -c "
import zipfile;z=zipfile.ZipFile('lab/data/musdb18hq.zip')
names=[n for n in z.namelist() if n.startswith('test/')]
z.extractall('lab/data/musdb18hq',members=names);print('extracted',len(names),flush=True)"
fi
[ "$(ls lab/data/musdb18hq/test | wc -l)" = "50" ] || { echo "Error: extraction incomplete"; exit 1; }
.venv/Scripts/python.exe lab/build_clips.py
.venv/Scripts/python.exe lab/bench.py exp1 \
  vocals_mel_band_roformer.ckpt mel_band_roformer_vocals_becruily.ckpt melband_roformer_big_beta4.ckpt \
  mel_band_roformer_vocals_fv4_gabox.ckpt bs_roformer_vocals_resurrection_unwa.ckpt model_bs_roformer_ep_317_sdr_12.9755.ckpt \
  MDX23C-8KFFT-InstVoc_HQ.ckpt UVR-MDX-NET-Voc_FT.onnx htdemucs_ft.yaml 2>&1 | grep --line-buffered -v "it/s\|%|\|WARNING - common"
echo "EXP1 DONE"
