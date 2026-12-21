"""Step 3b: find each bird's eyes, so the painter puts them in the right place.

SAM 3 (Meta's promptable segmentation model) is asked for "bird eye" in the photo, cropped to the bird.
It returns the eye's outline, not just a point, and finds both eyes when the bird faces the camera
(owls). Only confident outlines on the bird itself are kept, at most two, and a second one only
if it is about as big as the first (SAM 3 sometimes takes a nostril for an eye). Needs a CUDA GPU, and access
to facebook/sam3 on Hugging Face (accept its license there, then log in with `hf auth login`).

Writes {folder}/eyes/{slug}.png: the eye outlines as a matte at the photo's size, empty when no eye
was found. The painter (watercolor.py) reads it if it is there and otherwise looks for a dark spot
near the crown itself, so this step is optional: without SAM 3 it says so and does nothing, and
the rest of the pipeline runs as before. Resumable: birds with a matte are skipped.
Usage: python pipeline/eyes.py [FOLDER]        (default work/; work/originals for the first ten)
"""
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image

from common import WORK

MIN_SCORE = 0.5        # SAM 3's confidence; wrong spots (a bill tip, a wing bar) score well below this
MAX_AREA = 0.03        # an eye is never this large a share of the bird
SECOND = 0.4           # a second eye (a bird facing the camera) is about as big as the first; nostrils are smaller


def load_model():
    """SAM 3 on the GPU, or None (with the reason printed) if it can't be had: no GPU, a transformers
    without SAM 3, or no access to facebook/sam3. Without it the painter finds the eyes itself."""
    try:
        from transformers import Sam3Model, Sam3Processor
        if not torch.cuda.is_available():
            raise RuntimeError('no CUDA GPU')
        return Sam3Processor.from_pretrained('facebook/sam3'), Sam3Model.from_pretrained('facebook/sam3').to('cuda').eval()
    except Exception as e:
        print(f'SAM 3 is not available ({str(e).splitlines()[0][:160]}); skipping the eyes:'
              ' the painter will look for them itself', flush=True)
        return None


def find(model, img, ab):
    """The eye matte (uint8, 0/255) at the photo's size, for the photo img (RGB uint8) and bird matte ab."""
    proc, net = model
    H, W = ab.shape
    out = np.zeros((H, W), np.uint8)
    ys, xs = np.nonzero(ab > 127)
    if len(ys) == 0:
        return out
    m = int(0.12 * max(np.ptp(ys), np.ptp(xs)))
    y0, y1, x0, x1 = max(ys.min() - m, 0), min(ys.max() + m + 1, H), max(xs.min() - m, 0), min(xs.max() + m + 1, W)
    inp = proc(images=Image.fromarray(img[y0:y1, x0:x1]), text='bird eye', return_tensors='pt').to('cuda')
    with torch.no_grad():
        res = proc.post_process_instance_segmentation(net(**inp), threshold=MIN_SCORE, mask_threshold=0.5,
                                                      target_sizes=inp['original_sizes'].tolist())[0]
    bird = ab[y0:y1, x0:x1] > 127
    found = []
    for mk, s in zip(res['masks'], res['scores'], strict=True):
        mk = mk.cpu().numpy().astype(bool)
        a = mk.sum()
        if a == 0 or a > MAX_AREA * bird.sum() or (mk & bird).sum() < 0.6 * a:
            continue
        if any((mk & f).sum() > 0.3 * min(a, f.sum()) for _, f in found):    # the same eye twice
            continue
        found.append((float(s), mk))
    found = sorted(sorted(found, key=lambda t: -t[0])[:2], key=lambda t: -t[1].sum())
    if len(found) == 2 and found[1][1].sum() < SECOND * found[0][1].sum():
        found = found[:1]                     # a nostril, not the other eye
    for _, mk in found:
        out[y0:y1, x0:x1][mk] = 255
    return out


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else WORK
    (folder / 'eyes').mkdir(exist_ok=True)
    todo = [p.stem for p in sorted((folder / 'mask_birefnet').glob('*.png')) if not (folder / 'eyes' / p.name).exists()]
    print(len(todo), 'to do', flush=True)
    model = load_model()
    if model is None:
        return
    t0, none = time.time(), 0
    for n, slug in enumerate(todo, 1):
        img = cv2.cvtColor(cv2.imread(str(folder / 'src' / f'{slug}.jpg')), cv2.COLOR_BGR2RGB)
        ab = cv2.imread(str(folder / 'mask_birefnet' / f'{slug}.png'), 0)
        e = find(model, img, ab)
        none += not e.any()
        cv2.imwrite(str(folder / 'eyes' / f'{slug}.png'), e)
        if n % 100 == 0:
            print(f'{n} done, {none} without an eye, {(time.time() - t0) / n:.2f} s each', flush=True)
    print('finished', len(todo), 'with', none, 'without an eye')


if __name__ == '__main__':
    main()
