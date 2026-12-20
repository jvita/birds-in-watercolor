"""The published site is complete: every bird has its painting, song, credits and the map that paints
it in, and every page's local links resolve."""
import json
import re

import pytest
from PIL import Image

from common import SITE

BIRDS = json.loads((SITE / 'data.json').read_text())


def test_enough_birds_for_a_year_without_repeats():
    assert len(BIRDS) >= 3 * 365
    assert len({b['id'] for b in BIRDS}) == len(BIRDS)


@pytest.mark.parametrize('b', BIRDS, ids=lambda b: b['slug'])
def test_bird_is_complete(b):
    assert (SITE / 'i' / f'{b["id"]}.webp').is_file()
    assert (SITE / 's' / f'{b["id"]}.mp3').is_file()
    with Image.open(SITE / 'a' / f'{b["id"]}.webp') as m:     # two square tiles side by side (anim.py)
        assert m.width == 2 * m.height
    for k in ('name', 'sci', 'summary', 'wiki'):
        assert b[k], k
    for credit in (b['photo'], b['song']):
        assert credit['by'] and credit['license']
    assert b['photo']['page'].startswith('https://') and b['song']['obs'].startswith('https://')
    assert 'NC' not in b['photo']['license'] and 'ND' not in b['photo']['license']


def test_no_orphan_files():
    ids = {str(b['id']) for b in BIRDS}
    assert {p.stem for p in (SITE / 'i').iterdir()} == ids
    assert {p.stem for p in (SITE / 's').iterdir()} == ids
    assert {p.stem for p in (SITE / 'a').iterdir()} == ids


def test_cover_paintings_have_maps():
    for f in (SITE / 'cover').glob('*.webp'):
        if not f.stem.endswith('-map'):
            with Image.open(f) as im, Image.open(f.with_name(f'{f.stem}-map.webp')) as m:
                assert abs(m.width / 2 / m.height - im.width / im.height) < 0.02, f.name


@pytest.mark.parametrize('page', sorted(p.name for p in SITE.glob('*.html')))
def test_local_links_resolve(page):
    html = (SITE / page).read_text()
    for ref in re.findall(r'(?:src|href)="(?![a-z]+:|\$\{)([^"#?]+)', html):
        assert (SITE / ref).exists(), ref
