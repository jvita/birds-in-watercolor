"""Step 6: write the site's collection, from every species that has a painting, a song and notes:
site/data.json, site/i/{id}.webp (painting) and site/s/{id}.mp3 (song), by iNaturalist taxon id,
and site/a/{id}.webp (the map that paints the painting in; anim.py), where there is one.
Files of birds no longer in the collection are removed. Run it after any change upstream.

The ten birds of the prototype (pipeline/originals.json) keep the photos, paintings and songs chosen
for them by hand; their files are taken from the site as it is, or else from work/originals/.
Order: a fixed shuffle, nudged so that birds of one family never share a day or follow each other.
Opening paragraphs longer than ~600 characters are cut at a sentence end (the page says where
the notes come from, and links the full article).
Usage: python pipeline/build.py [--dry]      (--dry: only count, write nothing)
"""
import json
import random
import re
import shutil
import sys
from collections import Counter

from common import INAT_LICENSE_URLS, INAT_LICENSES, ORIGINALS, PIPELINE, SITE, credit_name, license_url, short_name, work
from sizes import metric

MAXLEN = 600


def clean_summary(s):
    """Wikipedia's opening paragraph without pronunciation brackets, cut at a sentence end if long."""
    def no_words(m):   # a bracket with only pronunciation left in it: '(listen)', '( ; IPA)'
        return '' if not re.search(r'[A-Za-z]{3}', re.sub(r'listen|pronunciation|IPA|;', '', m.group(0))) else m.group(0)
    s = re.sub(r'\s*\([^()]*?(?:;\s*|listen|pronunciation|IPA)[^()]*?\)', no_words, s)
    s = re.sub(r'\(\s*[,;]?\s*\)', '', s)
    s = re.sub(r'\s+([,.;])', r'\1', re.sub(r'\s{2,}', ' ', s)).strip()
    if len(s) > MAXLEN:
        ends = re.finditer(r'(?<!\b[A-Z])(?<!\bc)(?<!\bca)(?<!\be\.g)(?<!\bi\.e)\.(?=\s+[A-Z])', s)   # not 'J.', 'c.', 'e.g.'
        cut = [m.end() for m in ends if m.end() <= MAXLEN]
        if cut and cut[-1] > 180:
            s = s[:cut[-1]]
    return s


# American spelling for everything the journal shows (names, notes, sizes). Whole words only, so
# scientific names (Haemorhous, sulphuratus) and place names are untouched; "sulphur" stays, as in
# the American checklist names (Sulphur-bellied flycatcher), and bird names follow eBird (Gray heron).
_US = [(r'colour', 'color'), (r'favour', 'favor'), (r'behaviour', 'behavior'), (r'neighbour', 'neighbor'),
       (r'harbour', 'harbor'), (r'flavour', 'flavor'), (r'vapour', 'vapor'), (r'odour', 'odor'),
       (r'grey(?=$|[^a-z]|ish|er|est|s|ness|lag|necked|scale)', 'gray'), (r'moult', 'molt'),
       (r'centre', 'center'), (r'(kilo|centi|milli|)metre', r'\1meter'), (r'litre', 'liter'),
       (r'(recogni|characteri|organi|speciali|reali|minimi|maximi|utili|categori|summari|coloni|hybridi|naturali|'
        r'populari|mesmeri|camoufl)s(e|ed|es|ing|ation|ations)\b', r'\1z\2'),
       (r'whilst', 'while'), (r'amongst', 'among'), (r'travell(ed|er|ers|ing)', r'travel\1'),
       (r'manoeuvr', 'maneuver'), (r'programme', 'program'), (r'defence', 'defense'), (r'ageing', 'aging'),
       (r'sombre', 'somber'), (r'lustre', 'luster'), (r'fibre', 'fiber'), (r'calibre', 'caliber'),
       (r'artefact', 'artifact'), (r'plough', 'plow'), (r'aluminium', 'aluminum'), (r'jewellery', 'jewelry'),
       (r'catalogue', 'catalog'), (r'licence', 'license'), (r'practis(e|ed|es|ing)', r'practic\1'),
       (r'enrol(?!l)', 'enroll'), (r'fulfil(?!l)', 'fulfill'), (r'storey', 'story')]
_INWORD = ('colour', 'favour', 'behaviour', 'neighbour', 'flavour', 'grey', 'centre')   # also inside words:
_US = [(re.compile((r'' if any(a.startswith(w) for w in _INWORD) else r'\b') + a, re.I), b)  # multicoloured,
       for a, b in _US]                                                                       # epicentre


def american(t):
    """t in American spelling (see _US)."""
    if not t:
        return t
    def keep_case(rep):
        def f(m):
            r = m.expand(rep)
            return r[0].upper() + r[1:] if m.group(0)[0].isupper() else r
        return f
    for rx, rep in _US:
        t = rx.sub(keep_case(rep), t)
    return t


def order(birds, seed=2026):
    """A fixed shuffle in which birds of one family are never within five places of each other."""
    r = random.Random(seed)
    xs = birds[:]
    r.shuffle(xs)
    out = []
    while xs:   # greedy: the next bird whose family isn't among the last five placed
        recent = {b['family'] for b in out[-5:]}
        i = next((k for k, b in enumerate(xs[:200]) if b['family'] not in recent), 0)
        out.append(xs.pop(i))
    return out


def sync(src, dst):
    if not dst.exists() or dst.stat().st_size != src.stat().st_size or dst.stat().st_mtime < src.stat().st_mtime:
        shutil.copy2(src, dst)


def main():
    meta = json.loads(work('meta.json').read_text())
    originals = {b['slug']: b for b in json.loads((PIPELINE / 'originals.json').read_text())}
    excl = {line.strip() for line in open(PIPELINE / 'exclude.txt') if line.strip() and not line.startswith('#')}
    seen_wiki = {b['wiki'].split('#')[0] for b in originals.values()}
    birds, why = [], Counter()
    for r in sorted(meta, key=lambda r: -r['n_sounds']):   # of two species sharing one article, the better-recorded one
        slug = r['slug']
        if slug in originals:
            continue
        if slug in excl:
            why['excluded on review'] += 1
            continue
        if r['wiki'].split('#')[0] in seen_wiki:
            why['same article as another'] += 1
            continue
        segp, songp, img = work('seg') / f'{slug}.json', work('song') / f'{r["inat_id"]}.json', work('img') / f'{slug}.webp'
        if not img.exists():
            why['no painting'] += 1
            continue
        if not songp.exists():
            why['song pending'] += 1
            continue
        s = json.loads(songp.read_text())['song']
        if not s:
            why['no clean song'] += 1
            continue
        if not r['summary'] or len(r['summary']) < 80:
            why['no notes'] += 1
            continue
        p = r['photos'][json.loads(segp.read_text())['photo']]
        birds.append({
            'slug': slug, 'name': r['name'], 'sci': r['sci'], 'family': r['family'] or '',
            'familyName': r['familyName'] or '', 'order': r['order'], 'status': (r['status'] or '').capitalize(),
            'summary': clean_summary(r['summary']), 'wiki': r['wiki'], 'inat': r['inat'],
            'length': r['length'], 'wingspan': r['wingspan'], 'weight': r['weight'], 'weightFrom': r.get('weightFrom'),
            'photo': {'by': credit_name(p['artist']) or 'unknown', 'license': p['license'],
                      'licurl': p.get('licurl') or license_url(p['license']), 'page': p['page']},
            'song': {'by': short_name(s['recordist']), 'license': INAT_LICENSES[s['license']],
                     'licurl': INAT_LICENSE_URLS[s['license']], 'place': s.get('place') or 'the wild',
                     'date': s['date'], 'obs': re.sub(r'^http:', 'https:', s['obs']), 'seconds': s['duration_s']},
            '_src': (img, work('song') / f'{r["inat_id"]}.mp3'),
        })
        seen_wiki.add(r['wiki'].split('#')[0])
    by_slug = {r['slug']: r for r in meta}
    for slug in sorted(originals):              # in a fixed order, so every rebuild gives the same calendar
        b = {k: v for k, v in originals[slug].items() if k != 'seed'}
        if slug in by_slug:                     # their sizes follow the same rules as everyone else's
            b.update({k: by_slug[slug].get(k) for k in ('length', 'wingspan', 'weight', 'weightFrom')})
        b['_src'] = (ORIGINALS / 'img' / f'{slug}.webp', ORIGINALS / 'song' / f'{slug}.mp3')
        birds.append(b)
    allb = order(birds)
    print(len(allb), 'birds;', dict(why))
    if '--dry' in sys.argv:
        return
    keep = {'i': set(), 's': set(), 'a': set()}
    for sub in keep:
        (SITE / sub).mkdir(parents=True, exist_ok=True)
    for b in allb:
        b['id'] = int(b['inat'].rstrip('/').rsplit('/', 1)[1])
        for src, sub, ext in zip(b.pop('_src'), 'is', ('webp', 'mp3'), strict=True):
            dst = SITE / sub / f'{b["id"]}.{ext}'
            if src.exists():
                sync(src, dst)
            elif not dst.exists():
                raise SystemExit(f'missing {src} for {b["slug"]}')
            keep[sub].add(dst.name)
        amap = work('anim') / f'{b["slug"]}.webp'        # without one, the painting just appears
        if amap.exists():
            sync(amap, SITE / 'a' / f'{b["id"]}.webp')
            keep['a'].add(f'{b["id"]}.webp')
        for k in ('name', 'summary', 'familyName', 'status', 'length', 'wingspan', 'weight'):
            b[k] = american(b.get(k))
        for k, unit in (('length', 'cm'), ('wingspan', 'cm'), ('weight', 'g')):
            b[k] = metric(b.get(k), unit)
    for sub in keep:                            # files of birds no longer in the collection
        for f in (SITE / sub).iterdir():
            if f.name not in keep[sub]:
                f.unlink()
    (SITE / 'data.json').write_text(json.dumps(allb, ensure_ascii=False, separators=(',', ':')))


if __name__ == '__main__':
    main()
