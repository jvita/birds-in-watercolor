"""The cover's paintings: site/cover/{slug}.webp, cropped to the paint and sized for the cover.

Birds in the collection come from site/i (by iNaturalist id); birds painted only for the cover
(extra.py) come from work/img. Prints each photo credit, for the cover's credit line in site/index.html.
Usage: python pipeline/cover.py     (to change the birds, edit COVER here and the slideshow in index.html)
"""
import json

from PIL import Image

from common import SITE, work

COVER = ['brown_creeper', 'northern_gannet', 'common_loon', 'groove_billed_ani', 'red_breasted_nuthatch']


def main():
    birds = {b['slug']: b for b in json.loads((SITE / 'data.json').read_text())}
    out = SITE / 'cover'
    out.mkdir(exist_ok=True)
    for f in out.iterdir():
        if f.stem not in COVER:
            f.unlink()
    for slug in COVER:
        if slug in birds:
            src, rec = SITE / 'i' / f'{birds[slug]["id"]}.webp', birds[slug]
        else:
            src, rec = work('img') / f'{slug}.webp', json.loads((work('extra') / f'{slug}.json').read_text())
        im = Image.open(src).convert('RGBA')
        im = im.crop(im.getchannel('A').point(lambda a: 255 if a > 10 else 0).getbbox())   # just the paint
        im.thumbnail((900, 900), Image.LANCZOS)
        im.save(out / f'{slug}.webp', 'WEBP', quality=86, method=6)
        p = rec['photo']
        print(f'{slug:24} {im.size[0]}x{im.size[1]}  {rec["name"]}: {p["by"]} ({p["license"]}) {p["page"]}')


if __name__ == '__main__':
    main()
