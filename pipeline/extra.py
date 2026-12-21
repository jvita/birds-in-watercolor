"""Paint a bird that isn't in the journal's collection (for example, for the cover), the same way as
every other painting: an openly licensed photo (the Wikipedia lead image first, then iNaturalist's
curated taxon photos, then the species' Commons category), checked and cut out by segment.py's rules
(BiRefNet, Depth Anything V2) and painted by watercolor.py (no AI). Needs a CUDA GPU.

Usage: python pipeline/extra.py INAT_ID WIKIPEDIA_TITLE [N]   e.g. extra.py 3802 Northern_gannet
       (N: pass over the first N usable photos, if the painting of the first one doesn't read well)
Writes work/src/, work/mask_*/, work/paint/{slug}.jpg, work/img/{slug}.webp and
work/extra/{slug}.json (the photo credit).
"""
import json
import sys
import urllib.parse

from common import WORK, commons_photo, credit_name, inat_photo, slugify, work
from common import get_json as get


def photos(tid, title):
    """The iNaturalist taxon and every usable photo for it, best first."""
    t = get(f'https://api.inaturalist.org/v1/taxa/{tid}', f'extra_taxon_{tid}', pause=1.0)['results'][0]
    p = get('https://en.wikipedia.org/w/api.php?' + urllib.parse.urlencode({
        'action': 'query', 'format': 'json', 'formatversion': 2, 'redirects': 1, 'titles': title.replace('_', ' '),
        'prop': 'pageimages', 'piprop': 'name'}), f'extra_wp_{slugify(title)}', pause=2.0)['query']['pages'][0]
    out = []
    if p.get('pageimage'):
        d = get('https://commons.wikimedia.org/w/api.php?' + urllib.parse.urlencode({
            'action': 'query', 'format': 'json', 'formatversion': 2, 'titles': 'File:' + p['pageimage'],
            'prop': 'imageinfo', 'iiprop': 'url|size|extmetadata|mime', 'iiurlwidth': 1920}),
            f'extra_cm_{slugify(p["pageimage"])[:60]}', pause=2.0)
        fi = d['query']['pages'][0].get('imageinfo', [None])[0]
        out.append(fi and commons_photo(fi, 'wikipedia'))
    out += [inat_photo(tp['photo']) for tp in t.get('taxon_photos', [])]
    out = [o for o in out if o]
    # more choice: photos filed under the species' own Commons category (openly licensed by the site's rules)
    d = get('https://commons.wikimedia.org/w/api.php?' + urllib.parse.urlencode({
        'action': 'query', 'format': 'json', 'formatversion': 2, 'generator': 'categorymembers',
        'gcmtitle': f'Category:{t["name"]}', 'gcmtype': 'file', 'gcmlimit': 60,
        'prop': 'imageinfo', 'iiprop': 'url|size|extmetadata|mime', 'iiurlwidth': 1920}),
        f'extra_cat_{slugify(t["name"])}', pause=2.0)
    if 'error' in d:
        (work('cache') / f'extra_cat_{slugify(t["name"])}.json').unlink()
        raise SystemExit(f'Commons: {d["error"].get("info")}')
    for pg in sorted(d.get('query', {}).get('pages', []), key=lambda x: x.get('index', 0)):
        fi = pg.get('imageinfo', [None])[0]
        if fi and not any(fi['descriptionurl'] == o['page'] for o in out):
            ph = commons_photo(fi, 'commons')
            if ph:
                out.append(ph)
    return t, out


def main(tid, title, skip_usable=0):
    skip_usable = int(skip_usable)
    import cv2
    import numpy as np
    from PIL import Image

    import eyes
    import segment
    from watercolor import paint, paper_to_alpha, save_jpg, seed_for
    t, cands = photos(int(tid), title)
    name = title.replace('_', ' ')
    name = name[0].upper() + name[1:].lower()
    slug = slugify(name)
    print(name, len(cands), 'candidate photos', flush=True)
    models = segment.load_models()
    chosen = None
    for i, p in enumerate(cands):
        path = segment.fetch(segment.photo_url(p), work('photo_cache', mkdir=True) / f'{slug}_{i}.jpg')
        if not path:
            continue
        im = Image.open(path).convert('RGB')
        a, st = segment.check(segment.birefnet(models, im))
        print(f'  photo {i} ({p["src"]}, {p["license"]}): {st.get("why") or "usable"}', flush=True)
        if a is not None:
            if skip_usable:
                skip_usable -= 1
                continue
            chosen = (i, p, im, a)
            break
    if not chosen:
        sys.exit('no usable photo')
    i, p, im, a = chosen
    fg, _ = segment.depth_fg(models, im, a)
    segment.save_cutout(slug, im, a, fg)
    del models
    sam = eyes.load_model()                    # optional: without it the painter finds the eyes itself
    if sam is not None:
        cv2.imwrite(str(work('eyes', mkdir=True) / f'{slug}.png'),
                    eyes.find(sam, np.asarray(im), (np.asarray(a) * 255).astype(np.uint8)))
    jpg = work('paint', mkdir=True) / f'{slug}.jpg'
    save_jpg(jpg, paint(WORK, slug, seed_for(slug)))
    paper_to_alpha(jpg, work('img', mkdir=True) / f'{slug}.webp')
    rec = {'slug': slug, 'inat_id': int(tid), 'name': name, 'sci': t['name'],
           'wiki': 'https://en.wikipedia.org/wiki/' + title,
           'photo': {'by': credit_name(p['artist']) or 'unknown', 'license': p['license'], 'page': p['page']}}
    (work('extra', mkdir=True) / f'{slug}.json').write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    print('painted', slug, rec['photo'])


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(*sys.argv[1:4])
