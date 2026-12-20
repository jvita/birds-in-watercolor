"""Step 3: for each species, pick a photo the painter can use and cut the bird (and its perch) out.

For each candidate photo in meta.json order (Wikipedia lead image first, then iNaturalist's curated
taxon photos), download it at <=1920 px and run BiRefNet. The photo is accepted only if the matte
shows one clear, whole bird of useful size:
  - bird covers 1.5%-55% of the frame and is at least 280 px across
  - no second large subject (another bird) - pieces > 12% of the main bird reject the photo
  - the bird isn't cut off by the frame
  - the matte is confident (few half-transparent pixels)
Then Depth Anything V2 gives the foreground matte: everything about as near as the bird and touching
it (the perch). Needs a CUDA GPU.
Writes work/src/{slug}.jpg, work/mask_birefnet/{slug}.png, work/mask_depth_fg/{slug}.png and
work/seg/{slug}.json. Resumable: species with a seg/{slug}.json are skipped.
Usage: python pipeline/segment.py [LIMIT]
"""
import io
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import torch
from PIL import Image
from scipy import ndimage as ndi

from common import retry_wait, urlopen, work

DEPTH_TOL = 0.12      # how much farther than the bird (in normalized depth) still counts as its perch


def fetch(url, path):
    """Download a photo to path (at most 1920 px), or return None if it can't be had."""
    if path.exists():
        return path
    for i in range(4):
        try:
            with urlopen(url) as r:
                b = r.read()
            if 'wikimedia' in url:
                time.sleep(1.0)
            im = Image.open(io.BytesIO(b)).convert('RGB')
            if max(im.size) > 1920:
                im.thumbnail((1920, 1920), Image.LANCZOS)
            im.save(path, quality=93)
            return path
        except Exception as e:
            if i == 3:
                print('  download failed', url, e, flush=True)
                return None
            wait = retry_wait(e, i, 10)
            print(f'  retry {url[:90]} {str(e)[:60]} wait {wait}', flush=True)
            time.sleep(wait)


def photo_url(p):
    """Wikimedia throttles original files hard; its cached standard thumbnail sizes are fine."""
    u = p['url'].split('?')[0]
    m = re.match(r'(https://upload\.wikimedia\.org/wikipedia/commons)/(\w/\w\w)/([^/]+)$', u)
    if not m:
        return p['url']
    w = next((x for x in (1920, 1280, 960, 500) if x < p['w']), None)
    return f'{m.group(1)}/thumb/{m.group(2)}/{m.group(3)}/{w}px-{m.group(3)}' if w else p['url']


def load_models():
    """BiRefNet (the bird) and Depth Anything V2 (the foreground), on the GPU."""
    from torchvision import transforms
    from transformers import AutoModelForImageSegmentation, pipeline
    m = AutoModelForImageSegmentation.from_pretrained('ZhengPeng7/BiRefNet', trust_remote_code=True).to('cuda').eval().half()
    tf = transforms.Compose([transforms.Resize((1024, 1024)), transforms.ToTensor(),
                             transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])])
    depth = pipeline('depth-estimation', model='depth-anything/Depth-Anything-V2-Large-hf', device=0)
    return m, tf, depth


def birefnet(models, im):
    m, tf, _ = models
    with torch.no_grad():
        p = m(tf(im)[None].cuda().half())[-1].sigmoid().float().cpu()[0, 0].numpy()
    return cv2.resize(p, im.size, interpolation=cv2.INTER_LINEAR)


def check(a):
    """Whether a BiRefNet matte shows one clear, whole bird: (cleaned matte, or None, and the stats)."""
    h, w = a.shape
    bird = a > 0.5
    lab, n = ndi.label(bird)
    if n == 0:
        return None, {'why': 'empty'}
    areas = ndi.sum(bird, lab, range(1, n + 1))
    k = int(np.argmax(areas)) + 1
    A1 = areas[k - 1]
    st = {'frac': round(float(bird.mean()), 4)}
    others = sorted([x for i, x in enumerate(areas) if i + 1 != k], reverse=True)
    st['second'] = round(float(others[0] / A1), 3) if others else 0.0
    main = lab == k
    ys, xs = np.nonzero(main)
    S = max(np.ptp(ys), np.ptp(xs))
    st['size'] = int(S)
    # keep small pieces near the bird (a separate toe or tail streamer), drop the rest
    near = cv2.dilate(main.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(0.08 * S) | 1,) * 2)).astype(bool)
    keep = np.isin(lab, [i for i in np.unique(lab[near]) if i > 0])
    soft = cv2.dilate(keep.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
    a = np.where(soft, a, 0).astype(np.float32)
    # border contact: bird pixels on the outer frame, relative to the bird's size
    e = 3
    edge = np.concatenate([main[:e].ravel(), main[-e:].ravel(), main[:, :e].ravel(), main[:, -e:].ravel()]).sum() / e
    st['edge'] = round(float(edge / S), 3)
    region = a[max(ys.min() - 10, 0):ys.max() + 10, max(xs.min() - 10, 0):xs.max() + 10]
    st['fuzzy'] = round(float(((region > 0.12) & (region < 0.88)).sum() / A1), 3)
    why = ('size in frame' if not 0.015 <= st['frac'] <= 0.55 else
           'too small' if S < 280 else
           'second subject' if st['second'] > 0.12 else
           'cut off' if st['edge'] > 0.06 else
           'unsure matte' if st['fuzzy'] > 0.30 else None)
    st['why'] = why
    return (None if why else a), st


def depth_fg(models, im, ab):
    """The foreground matte: pixels about as near as the bird, in regions that touch it."""
    d = np.asarray(models[2](im)['predicted_depth'].squeeze().float().cpu().numpy(), np.float32)
    d = cv2.resize(d, im.size, interpolation=cv2.INTER_CUBIC)
    d = (d - d.min()) / (np.ptp(d) + 1e-6)
    bird = ab > 0.5
    db = np.percentile(d[bird], 25)
    fg = d >= db - DEPTH_TOL
    lab, _ = ndi.label(fg)
    ids = np.unique(lab[bird & fg])
    ids = ids[ids > 0]
    fg = ndi.binary_fill_holes(np.isin(lab, ids) | bird)
    soft = cv2.GaussianBlur(fg.astype(np.float32), (0, 0), 1.5)
    return np.clip(np.maximum(soft * (1 - bird), ab), 0, 1), float(fg.mean())


def save_cutout(slug, im, a, fg):
    im.save(work('src', mkdir=True) / f'{slug}.jpg', quality=95)
    cv2.imwrite(str(work('mask_birefnet', mkdir=True) / f'{slug}.png'), (a * 255).astype(np.uint8))
    cv2.imwrite(str(work('mask_depth_fg', mkdir=True) / f'{slug}.png'), (fg * 255).astype(np.uint8))


def main():
    seg, cache = work('seg', mkdir=True), work('photo_cache', mkdir=True)
    recs = json.loads(work('meta.json').read_text())
    recs = [r for r in recs if r['photos'] and not (seg / f'{r["slug"]}.json').exists()]
    if len(sys.argv) > 1:
        recs = recs[:int(sys.argv[1])]
    print(len(recs), 'to do', flush=True)
    models = load_models()
    pool = ThreadPoolExecutor(1)

    def first(r):   # prefetch the first two candidates
        return [pool.submit(fetch, photo_url(p), cache / f'{r["slug"]}_{i}.jpg') for i, p in enumerate(r['photos'][:2])]
    pending = {r['slug']: first(r) for r in recs[:6]}
    t0, ok = time.time(), 0
    for n, r in enumerate(recs):
        for r2 in recs[n + 1:n + 7]:
            if r2['slug'] not in pending:
                pending[r2['slug']] = first(r2)
        futs = pending.pop(r['slug'])
        tried, chosen = [], None
        for i, p in enumerate(r['photos'][:5]):
            path = futs[i].result() if i < len(futs) else fetch(photo_url(p), cache / f'{r["slug"]}_{i}.jpg')
            if not path:
                tried.append({'i': i, 'why': 'download'})
                continue
            im = Image.open(path).convert('RGB')
            a, st = check(birefnet(models, im))
            tried.append(dict(st, i=i, src=p['src']))
            if a is not None:
                chosen = (i, im, a)
                break
        res = {'slug': r['slug'], 'tried': tried, 'photo': None}
        if chosen:
            i, im, a = chosen
            fg, ff = depth_fg(models, im, a)
            save_cutout(r['slug'], im, a, fg)
            res.update(photo=i, fg_frac=round(ff, 3))
            ok += 1
        (seg / f'{r["slug"]}.json').write_text(json.dumps(res))
        if n % 25 == 0:
            print(f'{n} done, {ok} usable, {(time.time() - t0) / (n + 1):.1f} s each', flush=True)
    print('finished', ok, 'usable of', len(recs))


if __name__ == '__main__':
    main()
