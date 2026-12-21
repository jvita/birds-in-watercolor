# Birds in watercolor

A bird-of-the-day field journal. Every day it opens on three birds, one each for morning, afternoon
and evening, drawn from a collection of 1,154 species. Each bird has a watercolor painting, a few
notes and a recording of its song. The whole thing is written in fountain-pen ink on a notebook page.

The paintings are made by a small program from real, openly licensed photographs. No generative AI
was used for any painting, word or sound: see `site/about.html` for how it works.

## The site

`site/` is the finished website: plain static files, with no build step and no server code.

```
site/
  index.html      the cover
  journal.html    the journal: today's three birds, any other day by arrows, keys or #YYYY-MM-DD/N
  about.html      what the journal is and how it is made
  style.css       shared look: the font, the notebook page, the ink
  paper.js        the paper's grain
  paint.js        paints each painting in, layer by layer, as it appears
  data.json       the collection: names, notes, sizes and credits for every bird
  i/{id}.webp     paintings, by iNaturalist taxon id
  a/{id}.webp     each painting's layers, for paint.js
  s/{id}.mp3      songs
  cover/, how/    the cover's paintings and the about page's step-by-step frames
  fonts/          La Belle Aurore (SIL Open Font License)
```

To view it locally, run `python3 -m http.server -d site 8000` and open <http://localhost:8000>.
It must be served over HTTP, because the journal fetches `data.json`, which browsers won't do from
a `file://` page. To publish it, upload `site/` to any static host (GitHub Pages, Cloudflare Pages,
Netlify, ...). It is about 420 MB, mostly paintings and songs.

The day's birds are a pure function of the date. The collection is walked three birds a day, in the
fixed order of `data.json`, so everyone sees the same birds on the same day. No bird repeats within a year.

## The pipeline

`pipeline/` holds the Python scripts that built the collection. You only need them to change the
collection, not to run the site. Each step is resumable and caches what it downloads in `work/`
(several GB, not in git; set `BIRDS_WORK` to put it elsewhere).

| Step | Script | What it does |
| --- | --- | --- |
| 1 | `species.py` | Birds with openly licensed, research-grade song recordings on iNaturalist |
| 2 | `meta.py` | Names, Wikipedia's opening paragraph, sizes (`sizes.py`; weights the article lacks from AVONET, `avonet.py`), status, candidate photos |
| 3 | `segment.py` | Picks a usable photo and cuts out the bird and perch (BiRefNet, Depth Anything V2; GPU) |
| 3b | `eyes.py` | Finds the eyes (SAM 3; GPU; needs access to `facebook/sam3` on Hugging Face). Optional: without it the painter finds them itself. Run it on `work/originals` too |
| 4 | `paint.py` | Paints each bird (`watercolor.py`) and makes the paper transparent |
| 4b | `anim.py` | Maps each painting's layers, so the site can paint it in (no GPU) |
| 5 | `songs.py` | Picks a clean song excerpt for each bird, screened with BirdNET |
| 6 | `build.py` | Writes `site/data.json`, `site/i/` and `site/s/` |

Occasional tools:

- `resong.py INAT_ID:BAD_SOUND_ID`: replace a song that someone heard a problem in. It adds a
  speech check (Silero VAD) and never reuses the bad recording. Afterwards, run `build.py`.
- `extra.py INAT_ID WIKIPEDIA_TITLE`: paint a bird that isn't in the collection, such as the cover's gannets.
- `cover.py`: the cover's paintings (`site/cover/`) and their maps from `anim.py`. It prints the photo
  credits for `index.html`.
- `stages.py painted_bunting`: the about page's ten frames (`site/how/`).
- `watercolor.py FOLDER SLUG SEED OUT.jpg`: paint one bird from its photo and mattes.

Hand-kept inputs, all in `pipeline/`:

- `exclude.txt`: paintings rejected on review, for example a second bird, a back view, or blur.
- `resong_skip.json`: recordings never to use.
- `originals.json`: the ten birds painted during prototyping. They keep their hand-picked
  photos, paintings and songs.

### Setup

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

You also need `ffmpeg` on the PATH for the songs, and a CUDA GPU for segmentation. BirdNET downloads
its model on first use. The painter (`watercolor.py`, `paint.py`) needs only numpy, OpenCV,
scikit-image and SciPy.

The scripts identify themselves to Wikimedia and iNaturalist with a generic User-Agent
(`BIRDS_USER_AGENT` overrides it). They pause between requests to stay within both services'
published rate limits.

### Tests

```
.venv/bin/python -m pytest      # text rules, and that every bird in the site is complete
.venv/bin/ruff check pipeline tests
```

## License

The code, the page designs and the project's own text are in the public domain under
[CC0 1.0](LICENSE): use them for anything, with no need to credit. The photographs behind the
paintings, the song recordings, the Wikipedia notes and the font belong to their authors and keep
their own open licenses. See [CREDITS.md](CREDITS.md).
