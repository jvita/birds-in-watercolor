"""Step 1: candidate species: birds with research-grade, openly licensed (CC0, CC BY, CC BY-SA) sound
recordings on iNaturalist, most-recorded first. Writes work/species_inat.json.
Usage: python pipeline/species.py
"""
import json
import time

from common import get_json, work


def main():
    out = []
    for page in range(1, 20):
        d = get_json('https://api.inaturalist.org/v1/observations/species_counts?taxon_id=3&quality_grade=research'
                     f'&sounds=true&sound_license=cc0,cc-by,cc-by-sa&per_page=500&page={page}', tries=5)
        for r in d['results']:
            t = r['taxon']
            out.append({'inat_id': t['id'], 'sci': t['name'], 'common': t.get('preferred_common_name'),
                        'rank': t['rank'], 'n_sounds': r['count'], 'wiki': t.get('wikipedia_url'),
                        'iconic': t.get('iconic_taxon_name')})
        print(page, len(out), flush=True)
        if len(d['results']) < 500:
            break
        time.sleep(1.5)
    work(mkdir=True)
    work('species_inat.json').write_text(json.dumps(out, indent=0, ensure_ascii=False))


if __name__ == '__main__':
    main()
