"""Body mass from AVONET, for birds whose Wikipedia article doesn't give a weight.

AVONET (Tobias et al. 2022, Ecology Letters, doi:10.1111/ele.13898; CC BY 4.0) gives a mean body mass for every
bird species, in three taxonomies (eBird/Clements, BirdLife, BirdTree). Only masses from measurements are used:
those AVONET marks as inferred, genus averages or model estimates are left out, so a bird without a measured
mass simply shows no weight.

A species is found by its scientific name in any of the three taxonomies, else (when iNaturalist has moved it
to another genus) by its species name, allowing for a gender ending, within the same family or order, as long
as only one species there matches.
"""
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

from common import USER_AGENT, work

URL = 'https://ndownloader.figshare.com/files/34480856'     # AVONET Supplementary dataset 1.xlsx
SHEETS = ('AVONET2_eBird', 'AVONET1_BirdLife', 'AVONET3_BirdTree')
ESTIMATED = {'Inferred', 'EltonTraits_GenAvg', 'EltonTraits_Model'}
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}


def _sheets(path, names):
    """{sheet name: list of row dicts} for the named sheets of an .xlsx file, read with the standard library."""
    z = zipfile.ZipFile(path)
    shared = [''.join(t.text or '' for t in si.iter(f'{{{NS["m"]}}}t'))
              for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si', NS)]
    rels = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
    out = {}
    for s in ET.fromstring(z.read('xl/workbook.xml')).find('m:sheets', NS):
        if s.get('name') not in names:
            continue
        target = rels[s.get(f'{{{NS["r"]}}}id')].lstrip('/')
        rows = []
        for row in ET.fromstring(z.read(target if target.startswith('xl/') else 'xl/' + target)).iter(f'{{{NS["m"]}}}row'):
            cells = {}
            for c in row.findall('m:c', NS):
                v = c.find('m:v', NS)
                if v is None:
                    v = c.find('m:is/m:t', NS)
                if v is None:
                    continue
                cells[re.match(r'[A-Z]+', c.get('r'))[0]] = shared[int(v.text)] if c.get('t') == 's' else v.text
            rows.append(cells)
        head = rows[0]
        out[s.get('name')] = [{head[k]: v for k, v in r.items() if k in head} for r in rows[1:]]
    return out


def table():
    """[(taxonomy, species, family, order, mass in g)], measured masses only. Cached in work/avonet/mass.json."""
    cache = work('avonet', mkdir=True) / 'mass.json'
    if cache.exists():
        return json.loads(cache.read_text())
    xlsx = work('avonet') / 'avonet1.xlsx'
    if not xlsx.exists():
        with urllib.request.urlopen(urllib.request.Request(URL, headers={'User-Agent': USER_AGENT}), timeout=300) as r:
            xlsx.write_bytes(r.read())
    rows = []
    for name, recs in _sheets(xlsx, SHEETS).items():
        n = name[6]     # the digit in AVONET1/2/3: Species1, Family1, ...
        for r in recs:
            if r.get('Mass') and r.get(f'Species{n}') and r.get('Mass.Source') not in ESTIMATED:
                rows.append((name, r[f'Species{n}'], r[f'Family{n}'], r[f'Order{n}'], float(r['Mass'])))
    cache.write_text(json.dumps(rows))
    return rows


def _stem(epithet):
    return re.sub(r'(us|um|a|is|e|i)$', '', epithet.lower())


_index = None


def mass(sci, family, order):
    """AVONET's mean mass (g) for a species, or None."""
    global _index
    if _index is None:
        _index = table()
    for t in SHEETS:
        for r in _index:
            if r[0] == t and r[1] == sci:
                return r[4]
    ep = _stem(sci.split()[-1])
    for i, want in ((2, family), (3, order)):
        for t in SHEETS:
            hits = {r[1]: r[4] for r in _index if r[0] == t and (r[i] or '').lower() == (want or '').lower()
                    and _stem(r[1].split()[-1]) == ep}
            if len(hits) == 1:
                return next(iter(hits.values()))
    return None


def _num(v, d):
    s = f'{v:.{d}f}'
    return s.rstrip('0').rstrip('.') if '.' in s else s


def weight(sci, family, order):
    """'about 45 g (1.6 oz)', in the style of the figures copied from Wikipedia, or None."""
    g = mass(sci, family, order)
    if not g:
        return None
    if g < 1000:
        met = f'{_num(g, 1 if g < 10 else 0)} g'
        oz = g / 28.3495
        imp = f'{_num(oz, 2 if oz < 1 else 1 if oz < 10 else 0)} oz'
    else:
        met = f'{_num(g / 1000, 1 if g < 100000 else 0)} kg'
        lb = g / 453.592
        imp = f'{_num(lb, 1 if lb < 10 else 0)} lb'
    return f'about {met} ({imp})'
