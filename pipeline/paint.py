"""Step 4: paint every bird that segment.py cut out (watercolor.py; no AI), then make the paper
transparent and center the painting on a square sheet.
Writes work/paint/{slug}.jpg and work/img/{slug}.webp. Resumable: finished birds are skipped.
Usage: python pipeline/paint.py [WORKERS]       (default 3; each needs about 2 GB of memory)
"""
import sys
import time
from multiprocessing import Pool

from common import WORK, work
from watercolor import paint, paper_to_alpha, save_jpg, seed_for


def work_one(slug):
    jpg, webp = work('paint') / f'{slug}.jpg', work('img') / f'{slug}.webp'
    try:
        if not jpg.exists():
            save_jpg(jpg, paint(WORK, slug, seed_for(slug)))
        paper_to_alpha(jpg, webp)
        return slug, None
    except Exception as e:
        return slug, repr(e)[:200]


def main():
    work('paint', mkdir=True)
    work('img', mkdir=True)
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    todo = [p.stem for p in sorted(work('mask_depth_fg').glob('*.png')) if not (work('img') / f'{p.stem}.webp').exists()]
    print(len(todo), 'to paint', flush=True)
    t0, n = time.time(), 0
    with Pool(workers) as pool:
        for slug, err in pool.imap_unordered(work_one, todo):
            n += 1
            if err:
                print('FAIL', slug, err, flush=True)
            if n % 25 == 0:
                print(f'{n} painted, {(time.time() - t0) / n:.1f} s each', flush=True)
    print('finished', n)


if __name__ == '__main__':
    main()
