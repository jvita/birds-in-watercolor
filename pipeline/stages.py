"""The about page's ten frames, showing how one bird is painted: the photograph, the cut-out, the
simplified shapes, the value plan, then each layer of paint as watercolor.paint lays it down.

The frames come from watercolor.paint itself (its on_step hook), with the bird's own inputs and seed,
so they are the very painting the journal shows; the last frame is checked against it. Every frame
uses the final painting's paper color and crop, so they line up.
Usage: python pipeline/stages.py SLUG      -> site/how/{1..10}.webp     (the page uses painted_bunting)
"""
import json
import sys

import cv2
import numpy as np

from common import ORIGINALS, PIPELINE, SITE, WORK
from watercolor import F32, TARGET, load, paint, paper_color, scale_and_frame, seed_for, unpaint

SIZE = 540


def source(slug):
    """(folder with src/ and mask_*/, seed, the full-size painting the site shows)"""
    seeds = {b['slug']: b['seed'] for b in json.loads((PIPELINE / 'originals.json').read_text())}
    if slug in seeds:
        return ORIGINALS, seeds[slug], ORIGINALS / 'paint' / f'{slug}.jpg'
    return WORK, seed_for(slug), WORK / 'paint' / f'{slug}.jpg'


def raw_photo(folder, slug):
    """The photograph itself, framed exactly as watercolor.prepare frames it, but without blanking
    everything outside the bird and perch. Also returns where the frame is inside the photo."""
    img, ab, _ = load(folder, slug)
    img, ab, _, (y0, x0, ch, cw), pad = scale_and_frame(img, ab, TARGET)
    valid = np.ones(ab.shape, F32)
    if pad:
        img = cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        valid = cv2.copyMakeBorder(valid, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        y0 += pad
        x0 += pad
    sl = (slice(y0, y0 + ch), slice(x0, x0 + cw))
    return img[sl], valid[sl]


def to_rgba(im, paper, alpha=None):
    """A frame on transparent paper: pigment over paper, or the given alpha (photo frames)."""
    col, a = unpaint(im, paper) if alpha is None else (im, alpha)
    return np.dstack([np.clip(col, 0, 1), np.clip(a, 0, 1)])


def main(slug):
    folder, seed, shown = source(slug)
    photo, valid = raw_photo(folder, slug)
    frames = [('photo', photo, valid)]
    final = paint(folder, slug, seed, on_step=lambda name, im, alpha=None: frames.append((name, im, alpha)))
    frames.append(('final', final, None))
    assert len(frames) == 10, [f[0] for f in frames]
    pub = cv2.cvtColor(cv2.imread(str(shown)), cv2.COLOR_BGR2RGB).astype(F32) / 255
    diff = np.abs(pub - final).mean() * 255
    print(f'{slug}: seed {seed}; last frame vs {shown.name}: mean difference {diff:.2f} of 255')
    if diff >= 2:                                            # more than JPEG rounding
        sys.exit('the last frame is not the painting the site shows')

    h, w = final.shape[:2]
    paper = paper_color(final)
    # one crop for every frame: the final painting's paint plus the bird and perch, squared
    m = np.max([to_rgba(im, paper, a)[..., 3] for name, im, a in frames if name != 'photo'], axis=0)
    ys, xs = np.where(m > 14 / 255)
    pad = int(0.02 * max(h, w))
    y1, y2, x1, x2 = max(ys.min() - pad, 0), min(ys.max() + pad + 1, h), max(xs.min() - pad, 0), min(xs.max() + pad + 1, w)
    s = max(y2 - y1, x2 - x1)
    y1, x1 = (y1 + y2) // 2 - s // 2, (x1 + x2) // 2 - s // 2
    sy1, sx1, sy2, sx2 = max(y1, 0), max(x1, 0), min(y1 + s, h), min(x1 + s, w)   # the crop, inside the canvas
    yy, xx = np.mgrid[0:s, 0:s].astype(F32)
    edge = np.clip(np.minimum.reduce([xx, yy, s - 1 - xx, s - 1 - yy]) / (0.06 * s), 0, 1) ** 1.5
    out = SITE / 'how'
    out.mkdir(exist_ok=True)
    for k, (name, im, a) in enumerate(frames, 1):
        sq = np.zeros((s, s, 4), F32)                       # clear paper where the crop runs past the canvas
        sq[sy1 - y1:sy2 - y1, sx1 - x1:sx2 - x1] = to_rgba(im, paper, a)[sy1:sy2, sx1:sx2]
        if name in ('photo', 'cut'):                         # no straight edges where the photo, canvas or frame ends
            inside = np.zeros((s, s), np.uint8)
            inside[sy1 - y1:sy2 - y1, sx1 - x1:sx2 - x1] = valid[sy1:sy2, sx1:sx2] > 0.5
            d = cv2.distanceTransform(inside, cv2.DIST_L2, 5) / (0.06 * s)
            sq[..., 3] *= np.clip(d, 0, 1) ** 1.5 * edge
        sq = cv2.resize(sq, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
        bgra = (np.dstack([sq[..., 2], sq[..., 1], sq[..., 0], sq[..., 3]]) * 255).astype(np.uint8)
        cv2.imwrite(str(out / f'{k}.webp'), bgra, [cv2.IMWRITE_WEBP_QUALITY, 88])
        print(k, name)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
