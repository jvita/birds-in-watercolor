"""Choose a new song for particular species, after someone heard a problem the automatic screen missed.

Same choice as songs.py (iNaturalist recordings, BirdNET windows, same ranking), plus:
  - the recordings named on the command line are never used again (listed in pipeline/resong_skip.json)
  - the chosen excerpt must also pass Silero VAD, a speech detector: no 32 ms frame may score
    0.3 or more (BirdNET's "Human vocal" class misses short or distant speech)
Usage: python pipeline/resong.py INAT_ID[:BAD_SOUND_ID,...] ...      e.g. resong.py 3793:1610911
(the sound id is the number in the iNaturalist sound's URL). Then run build.py.
"""
import json
import os
import shutil
import subprocess
import sys

import numpy as np

import songs
from common import PIPELINE
from meta import candidates
from songs import SR_OUT, TMP, best_for, download, export, run_birdnet

SKIP_FILE = PIPELINE / 'resong_skip.json'
VAD_MAX = 0.3


def speech_max(clip):
    import torch
    from silero_vad import load_silero_vad
    m = load_silero_vad(onnx=True)
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'f32le', '-ar', str(SR_OUT), '-ac', '1', '-i', '-',
                          '-ar', '16000', '-f', 'f32le', '-'], input=clip.astype(np.float32).tobytes(),
                         capture_output=True, check=True).stdout
    x = torch.from_numpy(np.frombuffer(pcm, np.float32).copy())
    return max(float(m(x[i:i + 512], 16000)) for i in range(0, len(x) - 512, 512))


def main():
    import birdnet
    TMP.mkdir(parents=True, exist_ok=True)
    skip = json.loads(SKIP_FILE.read_text()) if SKIP_FILE.exists() else {}
    want = {}
    for a in sys.argv[1:]:
        tid, _, bad = a.partition(':')
        want[int(tid)] = True
        skip.setdefault(tid, [])
        skip[tid] = sorted(set(skip[tid]) | {b for b in bad.split(',') if b})
    SKIP_FILE.write_text(json.dumps(skip, indent=1))
    model = birdnet.load('acoustic', '2.4', 'tf', library='litert')
    for sp in [c for c in candidates() if c['inat_id'] in want]:
        tid = sp['inat_id']
        shutil.rmtree(f'{TMP}/{tid}', ignore_errors=True)
        seen = set(skip[str(tid)])
        meta, rejected = {}, set()
        for nmax in (songs.N1, songs.N2, 10):                # a few more rounds than songs.py allows
            meta.update(download(sp, nmax, seen))
            for k in rejected:
                meta.pop(k, None)
            files = [os.path.abspath(TMP / str(tid) / f'{k}.wav') for k in meta if (TMP / str(tid) / f'{k}.wav').exists()]
            df = run_birdnet(model, files) if files else None
            while df is not None:
                best = best_for(sp, meta, df)
                if best is None:
                    break
                sm = speech_max(best[4])
                print(f'  {tid}: recording {best[1]} passes BirdNET; speech score {sm:.2f}', flush=True)
                if sm < VAD_MAX:
                    break
                rejected.add(best[1])                        # speech in it: try the next best recording
                meta.pop(best[1])
            else:
                best = None
            if df is not None and best is not None:
                break
        if best is None:                                     # keep the old song rather than lose the bird;
            print(tid, sp['birdnet'], '-> no clean recording found; song left as it was')   # decide by hand
        else:
            export(sp, best)
            print(tid, sp['birdnet'], '->', f"recording {best[1]} ({best[2]['recordist']}, {best[2]['license']})")
        shutil.rmtree(f'{TMP}/{tid}', ignore_errors=True)


if __name__ == '__main__':
    main()
