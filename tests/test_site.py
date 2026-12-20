"""The published site is complete: every bird has its painting, song and credits, and every page's
local links resolve."""
import json
import re

import pytest

from common import SITE

BIRDS = json.loads((SITE / 'data.json').read_text())


def test_enough_birds_for_a_year_without_repeats():
    assert len(BIRDS) >= 3 * 365
    assert len({b['id'] for b in BIRDS}) == len(BIRDS)


@pytest.mark.parametrize('b', BIRDS, ids=lambda b: b['slug'])
def test_bird_is_complete(b):
    assert (SITE / 'i' / f'{b["id"]}.webp').is_file()
    assert (SITE / 's' / f'{b["id"]}.mp3').is_file()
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


@pytest.mark.parametrize('page', sorted(p.name for p in SITE.glob('*.html')))
def test_local_links_resolve(page):
    html = (SITE / page).read_text()
    for ref in re.findall(r'(?:src|href)="(?![a-z]+:|\$\{)([^"#?]+)', html):
        assert (SITE / ref).exists(), ref
