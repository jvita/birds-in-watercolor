"""Shared paths, HTTP access, licenses and credit formatting for the pipeline scripts."""
import html
import json
import os
import re
import time
import unicodedata
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIPELINE = ROOT / 'pipeline'
SITE = ROOT / 'site'
# everything the pipeline downloads or computes (several GB; not in git). Override with BIRDS_WORK.
WORK = Path(os.environ.get('BIRDS_WORK', ROOT / 'work'))
# the ten birds painted while the project was a prototype: inputs, paintings and songs kept as they were
ORIGINALS = WORK / 'originals'

# Wikimedia asks clients to identify themselves; one without contact details gets a lower rate
# limit, which the pauses below respect. Add your own contact URL or email here if you like.
USER_AGENT = os.environ.get('BIRDS_USER_AGENT', 'birds-in-watercolor/1.0')
# BirdNET 2.4's species list, installed with the birdnet package's model on first use
BIRDNET_LABELS = Path(os.path.expanduser('~/.local/share/birdnet/acoustic-models/v2.4/tf/labels/en_us.txt'))


def work(*parts, mkdir=False):
    """A path under WORK; with mkdir=True the directory is created."""
    p = WORK.joinpath(*parts)
    if mkdir:
        p.mkdir(parents=True, exist_ok=True)
    return p


def urlopen(url, timeout=60):
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': USER_AGENT}), timeout=timeout)


def retry_wait(err, attempt, base):
    """Seconds to wait before retrying: the server's Retry-After if it gave one, else a linear backoff."""
    ra = getattr(err, 'headers', None) and err.headers.get('Retry-After')
    return int(ra) if ra and ra.isdigit() else base * (attempt + 1)


def get_json(url, key=None, pause=0.0, tries=6):
    """GET a JSON document. With key, the response is cached in WORK/cache/{key}.json, so a rerun
    makes no requests. pause: seconds to wait after a real request (to respect rate limits)."""
    path = work('cache', mkdir=True) / f'{key}.json' if key else None
    if path and path.exists():
        return json.loads(path.read_text())
    for i in range(tries):
        try:
            with urlopen(url) as r:
                d = json.loads(r.read())
            break
        except Exception as e:
            if i == tries - 1:
                raise
            wait = retry_wait(e, i, 15)
            print('  retry', e, 'wait', wait, flush=True)
            time.sleep(wait)
    if path:
        path.write_text(json.dumps(d))
    time.sleep(pause)
    return d


def slugify(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode()
    s = re.sub(r"[’']", '', s.lower())
    return re.sub(r'[^a-z0-9]+', '_', s).strip('_')


def chunks(xs, n):
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


# ---------------------------------------------------------------- licenses
INAT_LICENSES = {'cc0': 'CC0', 'cc-by': 'CC BY 4.0', 'cc-by-sa': 'CC BY-SA 4.0'}
INAT_LICENSE_URLS = {'cc0': 'https://creativecommons.org/publicdomain/zero/1.0/',
                     'cc-by': 'https://creativecommons.org/licenses/by/4.0/',
                     'cc-by-sa': 'https://creativecommons.org/licenses/by-sa/4.0/'}


def commons_ok(lic):
    """Wikimedia Commons license names the site may use: public domain, CC0, CC BY, CC BY-SA."""
    low = lic.lower()
    return low.startswith(('cc by', 'cc-by', 'cc0', 'public domain', 'pd')) and 'nc' not in low and 'nd' not in low


def license_url(name):
    m = re.match(r'CC BY(-SA)? (\d\.\d)', name)
    if m:
        return f'https://creativecommons.org/licenses/by{"-sa" if m.group(1) else ""}/{m.group(2)}/'
    if name.startswith('CC0'):
        return INAT_LICENSE_URLS['cc0']
    return ''


# ---------------------------------------------------------------- photo candidates
MIN_PHOTO_SIDE = 700


def commons_photo(fi, src):
    """A photo record from a Commons imageinfo result, or None if it can't be used (license,
    format or size)."""
    md = fi.get('extmetadata', {})
    lic = md.get('LicenseShortName', {}).get('value', '')
    if not (commons_ok(lic) and fi.get('mime') == 'image/jpeg' and min(fi['width'], fi['height']) >= MIN_PHOTO_SIDE):
        return None
    return {'src': src, 'url': fi.get('thumburl') or fi['url'], 'page': fi['descriptionurl'],
            'artist': md.get('Artist', {}).get('value', ''), 'license': lic,
            'licurl': md.get('LicenseUrl', {}).get('value', ''), 'w': fi['width'], 'h': fi['height']}


def inat_photo(ph):
    """A photo record from an iNaturalist taxon photo, or None if it can't be used."""
    dims = ph.get('original_dimensions')
    if ph.get('license_code') not in INAT_LICENSES or not dims or min(dims.values()) < MIN_PHOTO_SIDE:
        return None
    return {'src': 'inat', 'url': ph['url'].replace('/square.', '/original.'),
            'page': f'https://www.inaturalist.org/photos/{ph["id"]}',
            'artist': re.sub(r'^\(c\)\s*', '', ph['attribution']).split(',')[0].strip(),
            'license': INAT_LICENSES[ph['license_code']], 'licurl': '',
            'w': dims['width'], 'h': dims['height']}


# ---------------------------------------------------------------- credits
def short_name(t):
    """A credit name without links, and without a bracketed alias when the name is long."""
    t = re.sub(r'\s*\([^()]*(https?://|www\.)[^()]*\)', '', t)
    t = re.sub(r'https?://\S+', '', t).strip(' ,;-')
    if len(t) > 26:
        u = re.sub(r'\s*\([^()]*\)', '', t).strip()
        t = u if len(u) >= 3 else t
    return t


def credit_name(h):
    """A photographer's name for the page, from Commons' HTML 'Artist' field (or plain text)."""
    t = html.unescape(re.sub(r'<[^>]+>', '', h or '')).strip()
    m = re.search(r'No machine-readable author provided\. (\S+) assumed', t)   # Commons' fallback wording
    t = m.group(1) if m else t
    t = short_name(re.sub(r'\s+', ' ', t))
    return t[:60].rsplit(' ', 1)[0] + '…' if len(t) > 64 else t
