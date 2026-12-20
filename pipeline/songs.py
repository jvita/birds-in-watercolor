"""Step 5: one clean song excerpt per species.

Per batch of species:
  1. up to N1 research-grade CC0 / CC BY / CC BY-SA recordings each (most-voted first), first 120 s,
     48 kHz mono WAV (a species none of whose first N1 passes gets a second round of N2 more)
  2. BirdNET 2.4 over the whole batch (3 s windows every 1.5 s)
  3. best window (up to 22 s): no human voice / engine / dog / other noise (>= 0.12), the species
     heard in >= 60% of it (>= 0.3), no other species >= 0.5; ranked by how surely the species is
     heard, how little else is, length and a clean noise floor
Writes work/song/{inat_id}.mp3 + work/song/{inat_id}.json (credit, license, place, BirdNET evidence),
or work/song/{inat_id}.json with "song": null. Raw recordings are deleted once the batch is done.
iNaturalist guidance: about 1 API request per second, media under 5 GB/hour - both respected.
Needs ffmpeg on the PATH. Resumable. Usage: python pipeline/songs.py [LIMIT]
"""
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse

import numpy as np

from common import BIRDNET_LABELS, urlopen, work
from meta import candidates

OUT, TMP = work('song'), work('song_tmp')
N1, N2, BATCH = 4, 6, 30           # recordings tried per species (first round, second round); species per batch
CLIP, MIN_LEN, MAX_LEN, SR_OUT = 22.0, 6.0, 120, 32000
LICENSES = ['cc0', 'cc-by', 'cc-by-sa']
_last_api = [0.0]
BYTES_LOG = work('cache') / 'media_bytes.log'     # (time, bytes) of every download, for the hourly/daily caps
PLACE_CACHE = work('cache') / 'places.json'


@functools.cache
def not_birds():
    """BirdNET's non-bird classes ('Human vocal_Human vocal', 'Dog_Dog', 'Engine_Engine', ...; not insects)."""
    labels = [line.strip() for line in open(BIRDNET_LABELS)]
    return {lab for lab in labels if lab.split('_', 1)[0] == lab.split('_', 1)[1]
            and not re.fullmatch(r'[A-Z][a-z]+ [a-z]+', lab.split('_')[0])}


@functools.cache
def _bytes():
    return [tuple(map(float, line.split())) for line in open(BYTES_LOG)] if BYTES_LOG.exists() else []


@functools.cache
def _places():
    return json.loads(PLACE_CACHE.read_text()) if PLACE_CACHE.exists() else {}


def api(url):
    for i in range(6):
        wait = 1.05 - (time.time() - _last_api[0])
        if wait > 0:
            time.sleep(wait)
        _last_api[0] = time.time()
        try:
            with urlopen(url) as r:
                return json.loads(r.read())
        except Exception as e:
            print('  api retry', e, flush=True)
            time.sleep(10 * (i + 1))
    raise RuntimeError(url)


def media(url):
    """Download a recording, keeping under iNaturalist's media limits (4 GB an hour, 20 GB a day)."""
    log = _bytes()
    now = time.time()
    while sum(n for t, n in log if now - t < 3600) > 4.0e9 or sum(n for t, n in log if now - t < 86400) > 20e9:
        time.sleep(60)
        now = time.time()
    for i in range(3):
        try:
            with urlopen(url, timeout=120) as r:
                b = r.read()
            log.append((time.time(), len(b)))
            with open(BYTES_LOG, 'a') as f:
                f.write(f'{time.time():.0f} {len(b)}\n')
            time.sleep(0.3)
            return b
        except Exception:
            if i == 2:
                raise
            time.sleep(5 * (i + 1))


def snr_score(x, sr):
    """Bird band (1.5-9 kHz) loud frames over the noise floor, minus low rumble (fetch_info.score)."""
    n, hop = 1024, 256
    w = np.hanning(n).astype(np.float32)
    fr = np.lib.stride_tricks.sliding_window_view(x, n)[::hop] * w
    S = (np.abs(np.fft.rfft(fr, axis=1)).T) ** 2
    f = np.fft.rfftfreq(n, 1 / sr)
    band = S[(f > 1500) & (f < 9000)].sum(0) + 1e-12
    low = S[(f > 50) & (f < 1000)].sum(0) + 1e-12
    db = 10 * np.log10(band)
    floor, peak = np.percentile(db, 15), np.percentile(db, 97)
    active = (db > floor + 10).mean()
    lowness = np.median(10 * np.log10(low / band))
    return (peak - floor) + 8 * min(active, 0.5) - max(lowness, 0) * 0.6


def observations(tid, page=1):
    r = api('https://api.inaturalist.org/v1/observations?' + urllib.parse.urlencode({
        'taxon_id': tid, 'sounds': 'true', 'quality_grade': 'research', 'sound_license': ','.join(LICENSES),
        'order_by': 'votes', 'per_page': 30, 'page': page}))['results']
    out = []
    for o in r:
        for s in o['sounds']:
            if s.get('file_url') and s.get('license_code') in LICENSES:
                out.append({'id': s['id'], 'url': s['file_url'], 'license': s['license_code'],
                            'recordist': o['user'].get('name') or o['user']['login'],
                            'date': o.get('observed_on'), 'obs': o['uri'], 'place_ids': o.get('place_ids') or []})
    return out


def download(sp, n_max, skip):
    d = f'{TMP}/{sp["inat_id"]}'
    os.makedirs(d, exist_ok=True)
    meta_path = f'{d}/meta.json'
    meta = json.load(open(meta_path)) if os.path.exists(meta_path) else {}
    if '_obs' not in sp:
        sp['_obs'] = observations(sp['inat_id'])
    got = 0
    for c in sp['_obs']:
        if got >= n_max:
            break
        key = str(c['id'])
        if key in meta or key in skip:
            continue
        skip.add(key)
        wav = f'{d}/{key}.wav'
        try:
            raw = media(c['url'])
            src = f'{d}/{key}.src'
            open(src, 'wb').write(raw)
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-t', str(MAX_LEN), '-ac', '1', '-ar', '48000', wav],
                           check=True, timeout=120)
            os.remove(src)
            dur = os.path.getsize(wav) / (48000 * 2)
        except Exception as e:
            print('  skip', c['url'], str(e)[:80], flush=True)
            for f in (wav, f'{d}/{key}.src'):
                if os.path.exists(f):
                    os.remove(f)
            continue
        if dur < MIN_LEN:
            os.remove(wav)
            continue
        meta[key] = dict(c, seconds=round(dur, 1))
        got += 1
    json.dump(meta, open(meta_path, 'w'), ensure_ascii=False)
    return meta


def run_birdnet(model, files):
    r = model.predict(files, top_k=8, default_confidence_threshold=0.05, overlap_duration_s=1.5)
    df = r.to_dataframe()
    df['input'] = df['input'].astype(str)
    return df


def best_for(sp, meta, df):
    import pandas as pd
    target = sp['birdnet']
    d_all = f'{TMP}/{sp["inat_id"]}'
    best = None
    for key, c in meta.items():
        wav = os.path.abspath(f'{d_all}/{key}.wav')
        d = df[df['input'] == wav]
        if not len(d) or not os.path.exists(wav):
            continue
        starts = np.round(np.arange(0, max(c['seconds'] - 3, 0) + 1e-6, 1.5), 1)
        g = d.groupby(np.round(d['start_time'].astype(float), 1))
        seg = pd.DataFrame(index=starts)
        seg['tgt'] = g.apply(lambda x: x.loc[x['species_name'] == target, 'confidence'].max()).reindex(starts).fillna(0)
        seg['bad'] = g.apply(lambda x: x.loc[x['species_name'].isin(not_birds()), 'confidence'].max()).reindex(starts).fillna(0)
        seg['oth'] = g.apply(lambda x: x.loc[~x['species_name'].isin(not_birds() | {target}), 'confidence'].max()) \
            .reindex(starts).fillna(0)
        n = max(1, int(round((min(CLIP, c['seconds']) - 3) / 1.5)) + 1)
        x = None
        for i in range(0, max(1, len(seg) - n + 1)):
            w = seg.iloc[i:i + n]
            if w['bad'].max() >= 0.12:
                continue
            heard = (w['tgt'] >= 0.3).mean()
            if heard < 0.6 or w['oth'].max() >= 0.5:
                continue
            val = (w['tgt'].mean() + 0.5 * heard - 1.2 * w['oth'].clip(lower=0.15).sub(0.15).mean()
                   - 0.8 * (w['oth'] >= 0.4).mean())
            val += 0.25 * min(c['seconds'], CLIP) / CLIP
            if x is None or val > x[0]:
                x = (val, float(w.index[0]), float(min(c['seconds'], w.index[0] + CLIP)), w)
        if x is None:
            continue
        val, s0, s1, w = x
        pcm = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(s0), '-t', str(s1 - s0), '-i', wav, '-ac', '1',
                              '-ar', str(SR_OUT), '-f', 'f32le', '-'], capture_output=True, check=True).stdout
        clip = np.frombuffer(pcm, np.float32).copy()
        snr = snr_score(clip, SR_OUT)
        val += 0.02 * snr
        if best is None or val > best[0]:
            best = (val, key, c, s0, clip, w, snr)
    return best


def place_name(ids):
    """'State, Country' from the observation's standard places (never a street address)."""
    ids = ids[:30]
    if not ids:
        return None
    places = _places()
    miss = [i for i in ids if str(i) not in places]
    if miss:
        for p in api('https://api.inaturalist.org/v1/places/' + ','.join(map(str, miss)))['results']:
            places[str(p['id'])] = [p.get('admin_level'), p['name']]
        for i in miss:
            places.setdefault(str(i), [None, None])
        PLACE_CACHE.write_text(json.dumps(places))
    by = {places[str(i)][0]: places[str(i)][1] for i in ids}
    return ', '.join(by[k] for k in (10, 0) if by.get(k)) or None


def export(sp, best):
    tid = sp['inat_id']
    if best is None:
        json.dump({'inat_id': tid, 'song': None}, open(f'{OUT}/{tid}.json', 'w'))
        return False
    val, key, c, s0, clip, w, snr = best
    clip = clip / (np.percentile(np.abs(clip), 99.95) + 1e-9) * 0.85
    clip = np.tanh(clip * 1.1) / np.tanh(1.1)
    fade = int(0.6 * SR_OUT)
    ramp = np.linspace(0, 1, fade, dtype=np.float32)
    clip[:fade] *= ramp
    clip[-fade:] *= ramp[::-1]
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(SR_OUT), '-ac', '1', '-i', '-',
                    '-b:a', '80k', f'{OUT}/{tid}.mp3'], input=clip.astype(np.float32).tobytes(), check=True)
    song = {k: v for k, v in c.items() if k != 'place_ids'}
    song.update(place=place_name(c['place_ids']), start_s=s0, duration_s=round(len(clip) / SR_OUT, 1),
                snr=round(float(snr), 1), birdnet={
                    'heard_share': round(float((w['tgt'] >= .3).mean()), 2), 'target_mean': round(float(w['tgt'].mean()), 2),
                    'other_max': round(float(w['oth'].max()), 2), 'not_bird_max': round(float(w['bad'].max()), 2)})
    json.dump({'inat_id': tid, 'song': song}, open(f'{OUT}/{tid}.json', 'w'), ensure_ascii=False)
    return True


def main():
    import birdnet
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    model = birdnet.load('acoustic', '2.4', 'tf', library='litert')
    todo = [c for c in candidates() if not os.path.exists(f'{OUT}/{c["inat_id"]}.json')]
    if len(sys.argv) > 1:
        todo = todo[:int(sys.argv[1])]
    print(len(todo), 'species to do', flush=True)
    t0, done, ok = time.time(), 0, 0
    for b in range(0, len(todo), BATCH):
        batch = todo[b:b + BATCH]
        skips = {sp['inat_id']: set() for sp in batch}
        left = batch
        for rnd, nmax in enumerate((N1, N2)):
            metas = {sp['inat_id']: download(sp, nmax, skips[sp['inat_id']]) for sp in left}
            files = [os.path.abspath(f'{TMP}/{t}/{k}.wav') for t, m in metas.items() for k in m
                     if os.path.exists(f'{TMP}/{t}/{k}.wav')]
            df = run_birdnet(model, files) if files else None
            nxt = []
            for sp in left:
                best = best_for(sp, metas[sp['inat_id']], df) if df is not None else None
                if best is None and rnd == 0 and len(sp.get('_obs', [])) > len(skips[sp['inat_id']]):
                    nxt.append(sp)
                    continue
                ok += export(sp, best)
                done += 1
                shutil.rmtree(f'{TMP}/{sp["inat_id"]}', ignore_errors=True)
            left = nxt
            if not left:
                break
        mb = sum(n for t, n in _bytes() if t > t0) / 1e6
        print(f'{done}/{len(todo)} species, {ok} with a song, {(time.time() - t0) / done:.1f} s each, {mb:.0f} MB downloaded',
              flush=True)


if __name__ == '__main__':
    main()
