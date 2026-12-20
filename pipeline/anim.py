"""The map that lets the journal animate a painting being painted, layer by layer.

For each bird, one small image holds two square tiles that line up with its painting
(site/i/{id}.webp). Per pixel, the left tile says
  R  how much of the mid-tone glaze is there (watercolor.paint's g2)
  G  how much of the dark glaze is there (g3)
  B  the share of the pigment that belongs to the bird
and the right tile
  R  the share that belongs to the perch (the rest is the loose washes and spatters around it)
  G  the distance from the bird (so the perch and the washes can spread out from it)
  B  the bird's flat shape (g1), for the value plan
No alpha: lossless WebP drops the color under fully transparent pixels.
The page rebuilds the in-between pictures from these and the painting itself: it starts from the
value plan (the gray study of lights and darks), then lays the wash, the glazes, the perch and the
surroundings over it. See site/paint.js.

Usage: python pipeline/anim.py [SLUG ...]    -> work/anim/{slug}.webp
       With no slugs: every bird in site/data.json and on the cover, 3 at a time (each needs about
       2 GB of memory). Resumable: finished maps are skipped. Afterwards, run build.py and cover.py.
"""
import json
import sys
import time
from multiprocessing import Pool

import cv2
import numpy as np

from common import ORIGINALS, PIPELINE, SITE, WORK, work
from cover import COVER
from watercolor import F32, paint, paper_color, seed_for, unpaint

SIZE = 500           # the map's size; its fields are smooth, so half the painting's size is plenty


def source(slug):
    """(folder with src/ and mask_*/, seed, the painting's jpg)"""
    seeds = {b['slug']: b['seed'] for b in json.loads((PIPELINE / 'originals.json').read_text())}
    if slug in seeds:
        return ORIGINALS, seeds[slug], ORIGINALS / 'paint' / f'{slug}.jpg'
    return WORK, seed_for(slug), WORK / 'paint' / f'{slug}.jpg'


def sheet_box(im):
    """Where watercolor.paper_to_alpha cuts the painting out and puts it on its square sheet:
    (y1, y2, x1, x2) of the cut, the sheet's side, and the cut's offset on the sheet."""
    h, w = im.shape[:2]
    _, a = unpaint(im, paper_color(im))
    yy, xx = np.mgrid[0:h, 0:w].astype(F32)
    e = np.minimum.reduce([xx, yy, w - 1 - xx, h - 1 - yy]) / (0.08 * min(h, w))
    a = (a * np.clip(e, 0, 1) ** 1.5 * 255).astype(np.uint8)
    ys, xs = np.where(a > 14)
    m = int(0.02 * max(h, w))
    y1, y2, x1, x2 = max(ys.min() - m, 0), min(ys.max() + m + 1, h), max(xs.min() - m, 0), min(xs.max() + m + 1, w)
    S = max(y2 - y1, x2 - x1)
    return (y1, y2, x1, x2), S, ((S - (y2 - y1)) // 2, (S - (x2 - x1)) // 2)


def make(slug):
    folder, seed, jpg = source(slug)
    parts = {}
    final = paint(folder, slug, seed, on_parts=parts.update)
    shown = cv2.cvtColor(cv2.imread(str(jpg)), cv2.COLOR_BGR2RGB).astype(F32) / 255
    if np.abs(shown - final).mean() * 255 >= 2:
        sys.exit(f'{slug}: the painting no longer matches {jpg.name}')

    b, p, a = (parts[k].mean(2) for k in ('bird', 'perch', 'around'))
    tot = b + p + a
    have = np.clip((tot - 0.004) / 0.03, 0, 1)            # where there is next to no paint, call it bird
    g1 = parts['g1']
    share_b = have * b / np.maximum(tot, 1e-6) + (1 - have) * g1
    share_p = have * p / np.maximum(tot, 1e-6)
    bird_m = (g1 > 0.5).astype(np.uint8)
    dist = cv2.distanceTransform(1 - bird_m, cv2.DIST_L2, 5) / max(g1.shape)
    aux = np.dstack([parts['g2'], parts['g3'], share_b, share_p, np.clip(dist / 0.5, 0, 1), g1]).astype(F32)

    (y1, y2, x1, x2), S, (oy, ox) = sheet_box(shown)
    sheet = np.zeros((S, S, 6), F32)
    sheet[..., 4] = 1                                      # off the painting: far from the bird
    sheet[oy:oy + y2 - y1, ox:ox + x2 - x1] = aux[y1:y2, x1:x2]
    sheet = np.dstack([cv2.resize(sheet[..., k], (SIZE, SIZE), interpolation=cv2.INTER_AREA) for k in range(6)])
    tiles = np.hstack([sheet[..., 0:3], sheet[..., 3:6]])
    out = work('anim', mkdir=True) / f'{slug}.webp'
    bgr = (np.clip(tiles[..., ::-1], 0, 1) * 255 + 0.5).astype(np.uint8)
    cv2.imwrite(str(out), bgr, [cv2.IMWRITE_WEBP_QUALITY, 101])   # lossless
    return out


def make_one(slug):
    try:
        make(slug)
        return slug, None
    except (Exception, SystemExit) as e:
        return slug, repr(e)[:200]


def main():
    if sys.argv[1:]:
        for s in sys.argv[1:]:
            print(make(s))
        return
    slugs = [b['slug'] for b in json.loads((SITE / 'data.json').read_text())]
    slugs += [s for s in COVER if s not in slugs]
    todo = [s for s in slugs if not (work('anim') / f'{s}.webp').exists()]
    print(len(todo), 'to map', flush=True)
    t0, n, fails = time.time(), 0, 0
    with Pool(3) as pool:
        for slug, err in pool.imap_unordered(make_one, todo):
            n += 1
            if err:
                fails += 1
                print('FAIL', slug, err, flush=True)
            if n % 50 == 0:
                print(f'{n} mapped, {(time.time() - t0) / n:.1f} s each', flush=True)
    print('finished', n, 'failed', fails)


if __name__ == '__main__':
    main()
