"""Step 2: facts and photo choices for every candidate species. Resumable (caches every response).

Candidates: work/species_inat.json entries that BirdNET knows (scientific name, else common name) and that
have at least 2 permissively licensed research-grade sound observations.
Sources: iNaturalist taxa (names, order, family, licensed taxon photos), English Wikipedia (opening
paragraph, lead image, full text for size figures), Wikimedia Commons (photo author and license),
Wikidata (IUCN status), AVONET (body mass where the article gives none). Writes work/meta.json: a list of records (see rec below).
"""
import json
import re
import urllib.parse

import avonet
from common import BIRDNET_LABELS, chunks, commons_photo, inat_photo, slugify, work
from common import get_json as get
from sizes import sizes, wikitext_to_text


def candidates():
    """Species from species_inat.json that BirdNET knows, with at least two recordings."""
    L = [line.strip().split('_', 1) for line in open(BIRDNET_LABELS)]
    by_sci = {a: f'{a}_{b}' for a, b in L}
    by_com = {b.lower(): f'{a}_{b}' for a, b in L}
    out = []
    for x in json.loads(work('species_inat.json').read_text()):
        if x['rank'] != 'species' or x['n_sounds'] < 2:
            continue
        lab = by_sci.get(x['sci']) or by_com.get((x['common'] or '').lower())
        if lab:
            out.append(dict(x, birdnet=lab))
    return out


def main():
    cand = candidates()
    print(len(cand), 'candidates', flush=True)

    # --- iNaturalist taxa, 30 at a time
    taxa = {}
    for ids in chunks([c['inat_id'] for c in cand], 30):
        d = get('https://api.inaturalist.org/v1/taxa/' + ','.join(map(str, ids)),
                f'taxa_{ids[0]}_{len(ids)}', pause=1.0)
        for t in d['results']:
            taxa[t['id']] = t
    print('taxa', len(taxa), flush=True)

    # --- Wikipedia: resolve titles, intro, lead image, wikidata id (20 per request)
    title_of = {}
    for c in cand:
        t = taxa.get(c['inat_id'], {})
        u = t.get('wikipedia_url') or c.get('wiki')
        title_of[c['inat_id']] = urllib.parse.unquote(u.rsplit('/', 1)[1]).replace('_', ' ') if u else c['sci']
    pages = {}   # requested title -> page
    titles = sorted(set(title_of.values()))
    for i, ts in enumerate(chunks(titles, 20)):
        d = get('https://en.wikipedia.org/w/api.php?' + urllib.parse.urlencode({
            'action': 'query', 'format': 'json', 'formatversion': 2, 'redirects': 1, 'titles': '|'.join(ts),
            'prop': 'extracts|pageimages|pageprops|info', 'exintro': 1, 'explaintext': 1, 'exlimit': 20,
            'piprop': 'name|original', 'inprop': 'url'}), f'wp_{slugify(ts[0])[:60]}_{i}', pause=7.0)
        q = d['query']
        alias = {}
        for k in ('normalized', 'redirects'):
            for r in q.get(k, []):
                alias[r['from']] = r['to']
        byt = {p['title']: p for p in q['pages']}
        for t in ts:
            u = t
            for _ in range(3):
                u = alias.get(u, u)
            if u in byt and 'missing' not in byt[u]:
                pages[t] = byt[u]
    print('wikipedia pages', len(pages), flush=True)

    # --- article source for size figures (50 pages per request)
    full = {}
    pids = sorted({p['pageid'] for p in pages.values()})
    for ids in chunks(pids, 50):
        d = get('https://en.wikipedia.org/w/api.php?' + urllib.parse.urlencode({
            'action': 'query', 'format': 'json', 'formatversion': 2, 'prop': 'revisions', 'rvprop': 'content',
            'rvslots': 'main', 'pageids': '|'.join(map(str, ids))}), f'wpsrc_{ids[0]}_{len(ids)}', pause=7.0)
        for p in d['query']['pages']:
            if p.get('revisions'):
                full[p['pageid']] = wikitext_to_text(p['revisions'][0]['slots']['main']['content'])
    print('article sources', len(full), flush=True)

    # --- Wikidata IUCN status (50 per request)
    qids = sorted({p['pageprops']['wikibase_item'] for p in pages.values() if 'wikibase_item' in p.get('pageprops', {})})
    status_q = {}
    for ids in chunks(qids, 50):
        d = get('https://www.wikidata.org/w/api.php?' + urllib.parse.urlencode({
            'action': 'wbgetentities', 'format': 'json', 'ids': '|'.join(ids), 'props': 'claims'}),
            f'wd_{ids[0]}_{len(ids)}', pause=7.0)
        for q, e in d.get('entities', {}).items():
            c = e.get('claims', {}).get('P141')
            if c and 'datavalue' in c[0]['mainsnak']:
                status_q[q] = c[0]['mainsnak']['datavalue']['value']['id']
    labs = {}
    sq = sorted(set(status_q.values()))
    for ids in chunks(sq, 50):
        d = get('https://www.wikidata.org/w/api.php?' + urllib.parse.urlencode({
            'action': 'wbgetentities', 'format': 'json', 'ids': '|'.join(ids), 'props': 'labels', 'languages': 'en'}),
            f'wdl_{ids[0]}_{len(ids)}', pause=7.0)
        for q, e in d['entities'].items():
            labs[q] = e['labels']['en']['value']

    # --- Commons metadata for lead images (50 per request)
    files = sorted({'File:' + p['pageimage'] for p in pages.values() if p.get('pageimage')})
    info = {}
    for i, fs in enumerate(chunks(files, 50)):
        d = get('https://commons.wikimedia.org/w/api.php?' + urllib.parse.urlencode({
            'action': 'query', 'format': 'json', 'formatversion': 2, 'titles': '|'.join(fs),
            'prop': 'imageinfo', 'iiprop': 'url|size|extmetadata|mime', 'iiurlwidth': 1920}),
            f'cm_{i}_{slugify(fs[0])[:40]}', pause=7.0)
        alias = {r['from']: r['to'] for r in d['query'].get('normalized', [])}
        inv = {v: k for k, v in alias.items()}
        for p in d['query']['pages']:
            if 'imageinfo' in p:
                info[inv.get(p['title'], p['title'])] = p['imageinfo'][0]

    # --- assemble
    recs, seen, skipped = [], set(), 0
    for c in cand:
        t = taxa.get(c['inat_id'])
        p = pages.get(title_of[c['inat_id']])
        if not t or not p or not p.get('extract'):
            continue
        anc = {a['rank']: a for a in t.get('ancestors', [])}
        fam = anc.get('family', {})
        title = re.sub(r'\s*\(bird\)$', '', p['title'])
        lead = p['extract']
        sci = t['name']
        com = (t.get('preferred_common_name') or c['common'] or '')
        # the article must be about this species, not its genus or family
        if sci.lower() not in lead.lower() and title.lower() != com.lower() and title.lower() != sci.lower():
            skipped += 1
            continue
        if title.lower() == sci.lower():   # no English article title: iNaturalist's name, sentence case
            w = com.split(' ')
            name = ' '.join([w[0]] + [x if x[:1].isupper() and x.endswith("'s") else x.lower() for x in w[1:]]) if com else title
        else:
            name = title
        name = name[0].upper() + name[1:]
        slug = slugify(name)
        if slug in seen:
            slug = slugify(c['sci'])
        seen.add(slug)
        summary = next((s.strip() for s in p['extract'].split('\n') if len(s.strip()) > 60), p['extract'].strip())
        fi = info.get('File:' + p['pageimage']) if p.get('pageimage') else None
        photos = [ph for ph in [fi and commons_photo(fi, 'wikipedia')] +
                  [inat_photo(tp['photo']) for tp in t.get('taxon_photos', [])] if ph]
        qid = p.get('pageprops', {}).get('wikibase_item')
        sz = sizes(full.get(p['pageid'], ''))
        # an article that gives no weight leaves it to AVONET's measured mean, credited on the about page
        aw = None if sz['weight'] else avonet.weight(t['name'], fam.get('name'), anc.get('order', {}).get('name'))
        if aw:
            sz['weight'] = aw
        recs.append({
            'slug': slug, 'inat_id': c['inat_id'], 'name': name, 'sci': t['name'], 'birdnet': c['birdnet'],
            'n_sounds': c['n_sounds'], 'inat_obs': t.get('observations_count', 0),
            'order': anc.get('order', {}).get('name'), 'family': fam.get('name'),
            'familyName': fam.get('preferred_common_name') or fam.get('name'),
            'status': labs.get(status_q.get(qid, ''), ''), 'summary': summary,
            'wiki': p.get('fullurl') or 'https://en.wikipedia.org/wiki/' + urllib.parse.quote(p['title'].replace(' ', '_')),
            'inat': f'https://www.inaturalist.org/taxa/{c["inat_id"]}',
            **sz, 'weightFrom': 'avonet' if aw else ('wikipedia' if sz['weight'] else None), 'photos': photos,
        })
    work('meta.json').write_text(json.dumps(recs, indent=0, ensure_ascii=False))
    print('skipped (article not about the species)', skipped)
    print('records', len(recs), 'with photo', sum(1 for r in recs if r['photos']),
          'wiki photo', sum(1 for r in recs if r['photos'] and r['photos'][0]['src'] == 'wikipedia'))


if __name__ == '__main__':
    main()
