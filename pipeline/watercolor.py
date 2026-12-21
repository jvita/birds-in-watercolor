"""The watercolor painter: paints a bird photo, given its cut-out mattes, as a field-guide plate.

No generative model is involved. The photo is read for a few decisions (the outline, big flat color
shapes, where the lights and darks are), and the painting is built from those, in three transparent
glazes over a light wash, with the perch in flat pale washes and a few loose washes and spatters around.

Pigment is modelled as optical density on paper:  color = paper * exp(-sum of layer densities),
so overlapping glazes darken the way real transparent washes do.

Inputs, per bird, in one folder: src/{slug}.jpg (the photo), mask_birefnet/{slug}.png (the bird)
and mask_depth_fg/{slug}.png (the bird plus everything as near as it and touching it: the perch).
Usage:  python pipeline/watercolor.py FOLDER SLUG SEED OUT.jpg
"""
import sys
import zlib

import cv2
import numpy as np
from skimage.color import lab2rgb, rgb2lab

F32 = np.float32
PAPER = np.array([0.972, 0.961, 0.933], F32)       # warm cold-press white (sRGB)
TARGET = 760                                       # the bird's size in pixels while painting


# birds painted before slugify kept accented letters: their seeds come from the slugs they had then
OLD_SLUGS = {'kaka': 'k_k', 'north_island_kokako': 'north_island_k_kako'}


def seed_for(slug):
    """Each bird's paint is the same on every run: its random choices are seeded by its name."""
    return zlib.crc32(OLD_SLUGS.get(slug, slug).encode()) % 100000


# ---------------------------------------------------------------- image utilities
def srgb2lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(F32)


def lin2srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055).astype(F32)


def blur(a, s):
    if s <= 0.3:
        return a
    return cv2.GaussianBlur(a, (0, 0), s, borderType=cv2.BORDER_REFLECT)


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0 + 1e-9), 0, 1)
    return t * t * (3 - 2 * t)


class Noise:
    """Seeded fractal noise. Every random choice in a painting comes from one Noise, in a fixed order."""

    def __init__(self, seed):
        self.r = np.random.default_rng(seed)

    def fbm(self, h, w, scale, octaves=4, pers=0.5):
        """Fractal value noise in ~[0,1]; scale = size of the largest feature in px."""
        out = np.zeros((h, w), F32)
        amp, tot, s = 1.0, 0.0, float(scale)
        for _ in range(octaves):
            if s < 1.5:
                break
            gh, gw = int(h / s) + 3, int(w / s) + 3
            g = self.r.random((gh, gw)).astype(F32)
            up = cv2.resize(g, (int(gw * s), int(gh * s)), interpolation=cv2.INTER_CUBIC)
            out += amp * up[:h, :w]
            tot += amp
            amp *= pers
            s /= 2
        out /= tot
        lo, hi = np.percentile(out, (1, 99))
        return np.clip((out - lo) / (hi - lo + 1e-6), 0, 1).astype(F32)

    def field(self, h, w, scale, amp):
        """A smooth random displacement field (dx, dy), for wobbly edges."""
        return ((self.fbm(h, w, scale, 3) - .5) * 2 * amp,
                (self.fbm(h, w, scale, 3) - .5) * 2 * amp)


def remap(a, dx, dy):
    h, w = a.shape[:2]
    gx, gy = np.meshgrid(np.arange(w, dtype=F32), np.arange(h, dtype=F32))
    return cv2.remap(a, (gx + dx).astype(F32), (gy + dy).astype(F32), cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_REFLECT)


def to_density(rgb_srgb):
    """sRGB color -> optical density relative to the paper."""
    lin = srgb2lin(np.clip(rgb_srgb, 0, 1))
    return -np.log(np.clip(lin / srgb2lin(PAPER), 2e-3, 1.0)).astype(F32)


def fill_outside(img, m, s):
    """Extend the values of img inside mask m outward, with a normalized blur."""
    m3 = m[..., None] if img.ndim == 3 else m
    num = blur(img * m3, s)
    den = blur(m.astype(F32), s)
    den3 = den[..., None] if img.ndim == 3 else den
    return np.where(m3 > 0.5, img, num / np.maximum(den3, 1e-4)).astype(F32)


def pool(m, width, strength):
    """Pigment pooling: a density multiplier rising toward the edge of a wet wash."""
    d = cv2.distanceTransform((m > 0.5).astype(np.uint8), cv2.DIST_L2, 5)
    return (1 + strength * np.exp(-d / width)).astype(F32), d


def lab_style(lab, lift, chroma, cap=62):
    """A photo's Lab colors as a watercolorist would mix them: lighter, saturation soft-capped."""
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    C = np.sqrt(a * a + b * b) + 1e-6
    C2 = cap * np.tanh(C * chroma / cap)
    return np.stack([100 - (100 - L) * (1 - lift), a * C2 / C, b * C2 / C], -1).astype(F32)


def lab_to_density(lab):
    return to_density(lab2rgb(lab).astype(F32))


def kmeans_palette(pts, k, seed, merge_de=11.0):
    """k-means colors, with near-identical ones merged so that a plain bird stays plain."""
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.2)
    cv2.setRNGSeed(seed)
    _, _, cen = cv2.kmeans(pts.astype(F32), k, None, crit, 4, cv2.KMEANS_PP_CENTERS)
    cen = list(cen)
    merged = True
    while merged and len(cen) > 1:
        merged = False
        for i in range(len(cen)):
            for j in range(i + 1, len(cen)):
                if np.linalg.norm(cen[i] - cen[j]) < merge_de:
                    cen[i] = (cen[i] + cen[j]) / 2
                    cen.pop(j)
                    merged = True
                    break
            if merged:
                break
    return np.array(cen, F32)


def _ring(img, d, n=8):
    h, w = img.shape
    out = []
    for k in range(n):
        a = 2 * np.pi * k / n
        Mt = np.float32([[1, 0, d * np.cos(a)], [0, 1, d * np.sin(a)]])
        out.append(cv2.warpAffine(img, Mt, (w, h), borderMode=cv2.BORDER_REFLECT))
    return np.stack(out)


def find_eye(Dl, Ms, ys, xs, S):
    """(y, x, radius) of the eye, or None: a spot darker than its surroundings in every direction,
    near the head's outline; failing that, a catchlight (a tiny bright spot ringed by dark)."""
    r = 0.012 * S
    inner = cv2.erode(Ms.astype(np.uint8), np.ones((int(r * 1.5) * 2 + 1,) * 2, np.uint8)) > 0
    head = np.zeros_like(inner)
    head[: int(ys.min() + 0.4 * np.ptp(ys))] = True
    din = cv2.distanceTransform(Ms.astype(np.uint8), cv2.DIST_L2, 5)
    region = inner & head & (din < 0.12 * S)          # eyes sit close to the head's outline
    top = ys < ys.min() + 0.15 * np.ptp(ys)
    hy, hx = ys[top].mean(), xs[top].mean()            # roughly the crown
    H_, W_ = Dl.shape
    gy, gx = np.mgrid[0:H_, 0:W_].astype(F32)
    dh = np.sqrt((gy - hy) ** 2 + (gx - hx) ** 2) / S
    region &= dh < 0.22
    penalty = 3.0 * dh                                 # prefer spots nearer the crown
    best = None
    for k in (0.75, 1.0, 1.35):
        loc = blur(Dl, r * k * 0.5)
        resp = (loc[None] - _ring(loc, 2.2 * r * k)).min(0)
        resp = np.where(region, resp - penalty, -9)
        py, px = np.unravel_index(np.argmax(resp), resp.shape)
        if best is None or resp[py, px] > best[0]:
            best = (resp[py, px], py, px, r * k)
    if best[0] > 0.25:
        return best[1], best[2], best[3]
    b = blur(-Dl, 0.7)
    cr = (b[None] - _ring(b, max(2.0, 0.45 * r))).min(0)
    darkring = _ring(blur(Dl, 1.0), 1.1 * r).min(0) > 1.4
    cr = np.where(region & darkring, cr - penalty, -9)
    py, px = np.unravel_index(np.argmax(cr), cr.shape)
    if cr[py, px] > 0.25:
        return py + r * 0.35, px + r * 0.3, r
    return None


# ---------------------------------------------------------------- inputs
def load(folder, slug):
    """The photo (RGB, 0-1), the bird matte and the foreground matte, at the photo's size."""
    img = cv2.cvtColor(cv2.imread(f'{folder}/src/{slug}.jpg'), cv2.COLOR_BGR2RGB).astype(F32) / 255
    ab = cv2.imread(f'{folder}/mask_birefnet/{slug}.png', 0).astype(F32) / 255
    af = cv2.imread(f'{folder}/mask_depth_fg/{slug}.png', 0).astype(F32) / 255
    return img, ab, np.maximum(af, ab)


def load_eyes(folder, slug):
    """The eye matte from eyes.py (0-1, at the photo's size; empty if no eye shows), or None if it
    wasn't made, in which case the painter looks for the eye itself."""
    e = cv2.imread(f'{folder}/eyes/{slug}.png', 0)
    return None if e is None else e.astype(F32) / 255


def scale_and_frame(img, ab, target=TARGET):
    """Scale so the bird is `target` px across, and choose the plate's frame around it.
    Returns (img, ab, k, (y0, x0, height, width), pad): pad is how far the frame runs past the photo."""
    ys, xs = np.nonzero(ab > 0.5)
    k = target / max(np.ptp(ys), np.ptp(xs))
    img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    ab = np.clip(cv2.resize(ab, None, fx=k, fy=k, interpolation=cv2.INTER_LINEAR), 0, 1)
    ys, xs = np.nonzero(ab > 0.5)
    bh, bw = np.ptp(ys), np.ptp(xs)
    ch, cw = bh * 1.55 + 0.2 * target, bw * 1.55 + 0.2 * target
    if cw >= ch:
        ch = max(ch, cw * 0.8)
        cw = max(cw, ch * 1.25)
    else:
        cw = max(cw, ch * 0.8)
        ch = max(ch, cw * 1.25)
    ch, cw = int(ch), int(cw)
    cy, cx = (ys.min() + ys.max()) / 2, (xs.min() + xs.max()) / 2
    y0, x0 = int(cy - ch / 2), int(cx - cw / 2)
    pad = max(0, -y0, -x0, y0 + ch - img.shape[0], x0 + cw - img.shape[1])
    return img, ab, k, (y0, x0, ch, cw), pad


def prepare(img, ab, af, eyes=None, target=TARGET):
    """The plate's inputs: the photo's color inside the foreground only (diffused outward), the bird
    matte, the perch matte, each pixel's distance to the photo's edge (so the perch can fade
    out before the photo ends), and the eye matte (None if there isn't one), all in the plate's frame."""
    img, ab, k, (y0, x0, ch, cw), pad = scale_and_frame(img, ab, target)
    af = np.clip(cv2.resize(af, None, fx=k, fy=k, interpolation=cv2.INTER_LINEAR), 0, 1)
    if eyes is not None:
        eyes = np.clip(cv2.resize(eyes, (ab.shape[1], ab.shape[0]), interpolation=cv2.INTER_AREA), 0, 1)
    valid = np.ones(ab.shape, F32)
    if pad:
        valid = cv2.copyMakeBorder(valid, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        img = cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
        ab = cv2.copyMakeBorder(ab, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        af = cv2.copyMakeBorder(af, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        if eyes is not None:
            eyes = cv2.copyMakeBorder(eyes, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        y0 += pad
        x0 += pad
    sl = (slice(y0, y0 + ch), slice(x0, x0 + cw))
    img, ab, af, valid = img[sl].copy(), ab[sl].copy(), af[sl].copy(), valid[sl].copy()
    if eyes is not None:
        eyes = eyes[sl].copy()
    core = cv2.erode((af > 0.6).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(F32)
    img = fill_outside(img * core[..., None], core, 4)
    vb = valid.copy()
    vb[0, :] = vb[-1, :] = vb[:, 0] = vb[:, -1] = 0
    edge_d = cv2.distanceTransform((vb > 0).astype(np.uint8), cv2.DIST_L2, 5) / target
    return img, ab, np.clip(af - ab, 0, 1) * (ab < 0.5), edge_d, eyes


# ---------------------------------------------------------------- painting
class Ctx:
    """What every layer shares: the plate's size, the noise, the bird's extent and the paper's texture."""

    def __init__(self, rgb, ab, seed):
        self.H, self.W = ab.shape
        self.N = N = Noise(seed)
        self.M0 = ab > 0.5
        self.ys, self.xs = np.nonzero(self.M0)
        self.S = float(max(np.ptp(self.ys), np.ptp(self.xs)))
        self.u = self.S / 1000                         # one unit = a thousandth of the bird's size
        self.gx, self.gy = np.meshgrid(np.arange(self.W, dtype=F32), np.arange(self.H, dtype=F32))
        H, W, u = self.H, self.W, self.u
        fib = N.fbm(H, W, 3, 2)
        grain = N.fbm(H, W, 12, 4)
        cloud = N.fbm(H, W, 260 * u, 4)
        self.height = 0.45 * fib + 0.40 * grain + 0.15 * cloud   # the paper's surface
        self.gran = (0.5 - self.height) * 2
        self.rgb = rgb
        self.lab = rgb2lab(np.clip(rgb, 0, 1)).astype(F32)
        self.lum = cv2.cvtColor(rgb.astype(F32), cv2.COLOR_RGB2GRAY)
        self.Dl = -np.log(np.clip(srgb2lin(self.lum), 3e-3, 1))


def silhouette(c, alpha, lost_cov, lost_soft):
    """A clean, slightly wobbly outline, with some edges 'lost' (softened into the paper)."""
    u, N = c.u, c.N
    dx, dy = N.field(c.H, c.W, 70 * u, 3.0 * u)
    Asil = smoothstep(0.44, 0.56, remap(blur(alpha, 3.5 * u), dx, dy))
    soft_e = smoothstep(0.1, 0.9, remap(blur(alpha, lost_soft * u), dx, dy))
    lost = smoothstep(lost_cov, lost_cov + 0.2, N.fbm(c.H, c.W, 220 * u, 3))
    Aw = Asil * (1 - lost) + soft_e * lost
    return Asil, Aw, lost


def zones(c, Ms, zone_blur, memb_blur, k=6, merge=16.0, lift=0.24, chroma=1.0, cap=52, fam_de=28):
    """The bird's main colors (for the spatters around it) and which of them read as white."""
    u, N, H, W = c.u, c.N, c.H, c.W
    lab_b = fill_outside(blur(c.lab, zone_blur * u), c.M0.astype(F32), 6 * u)
    pts = lab_b[Ms]
    if len(pts) > 40000:
        pts = pts[N.r.choice(len(pts), 40000, replace=False)]
    wv = np.array([0.45, 1, 1], F32)
    cen = kmeans_palette(pts * wv, k, int(N.r.integers(1 << 30)), merge_de=merge)
    raw = np.argmin(((lab_b[..., None, :] * wv - cen[None, None]) ** 2).sum(-1), -1)
    zdx, zdy = N.field(H, W, 45 * u, 5 * u)
    memb = np.stack([remap(blur(((raw == j) & Ms).astype(F32), memb_blur * u), zdx, zdy) for j in range(len(cen))], -1)
    zone = np.argmax(memb, -1)
    zone[~Ms] = -1
    zst, zcol, white, zlab = {}, {}, set(), {}
    for j in range(len(cen)):
        m = zone == j
        if m.sum() < 30:
            continue
        mean = np.median(lab_b[m], 0)
        zlab[j] = (mean, int(m.sum()))
        zst[j] = lab_style(mean[None, None], lift=lift, chroma=chroma, cap=cap)[0, 0]
        C = float(np.hypot(mean[1], mean[2]))
        if mean[0] > 46 and C < 18:
            w = float(smoothstep(46, 66, mean[0]) * smoothstep(18, 7, C))
            zst[j][0] = 100 - (100 - zst[j][0]) * (1 - 0.75 * w)
            zst[j][1:] *= 1 - 0.5 * w
            if w > 0.5:
                white.add(j)
        zcol[j] = lab_to_density(zst[j][None, None])[0, 0]
    return dict(zone=zone, zcol=zcol, white=white, zlab=zlab)


def form(c, Ms, D, k_lit=0.45, k_dark=0.30):
    """Light from the upper left: lighter on the lit side, darker on the shaded side."""
    u = c.u
    g = blur(Ms.astype(F32), 35 * u)
    gy, gx = np.gradient(g)
    gn = np.sqrt(gx ** 2 + gy ** 2) + 1e-6
    facing = -(gx * -0.6 + gy * -0.8) / gn
    edge = smoothstep(0.02, 0.5, gn / (gn[Ms].max() + 1e-6) * 3)
    din = cv2.distanceTransform(Ms.astype(np.uint8), cv2.DIST_L2, 5) / c.S
    lit = blur(np.clip(facing, 0, 1) * edge, 20 * u) * smoothstep(0.0, 0.03, din)
    dark = blur(np.clip(-facing, 0, 1) * edge, 14 * u)
    return D * (1 - k_lit * lit + k_dark * dark)[..., None], din


def eye(c, Ms, D):
    """A dark eye with a catchlight, where find_eye locates it."""
    e = find_eye(c.Dl, Ms, c.ys, c.xs, c.S)
    if e is None:
        return D
    ey, ex, er = e
    er = float(np.clip(er, 0.013 * c.S, 0.019 * c.S))
    rr = np.sqrt((c.gx - ex) ** 2 + (c.gy - ey) ** 2)
    disc = smoothstep(er + 1.2, er - 1.0, rr)
    D = D * (1 - disc[..., None]) + disc[..., None] * np.array([2.0, 2.1, 2.2], F32)
    cl = smoothstep(er * 0.3 + 0.8, er * 0.3 - 0.8, np.sqrt((c.gx - ex + er * 0.32) ** 2 + (c.gy - ey + er * 0.36) ** 2))
    return D * (1 - 0.95 * cl)[..., None]


def eyes_from_matte(c, D, em):
    """The eyes where eyes.py found them, at their real size, painted like the rest of the plate:
    slightly uneven blots with soft, pooled edges. A dark eye is one dark blot; an eye with a pale or
    colored iris (owls, many raptors, parrots) is a wash of the iris's color around a dark pupil.
    The catchlight is lifted out of the paint, upper left."""
    u, H, W = c.u, c.H, c.W
    N = Noise(int(c.H) * 7919 + int(c.W))         # its own noise, so the other layers don't change
    wob = N.fbm(H, W, 12 * u + 3, 2) - .5
    tex = 0.85 + 0.3 * N.fbm(H, W, 5 * u + 2, 3)

    def blot(x, y, r, soft):
        """An uneven disc: edge pushed in and out by the noise, softened over `soft` px."""
        rr = np.sqrt((c.gx - x) ** 2 + (c.gy - y) ** 2) + 0.25 * r * wob
        return smoothstep(r + soft, r - soft, rr)

    def wash(m, T, k):
        p, _ = pool((m > 0.5).astype(F32), max(1.0, 0.18 * k), 0.6)
        return (m * np.minimum(p, 1.6) * tex)[..., None] * T

    n, lab, st, cen = cv2.connectedComponentsWithStats((em > 0.5).astype(np.uint8), 8)
    S = c.S
    dark_T = np.array([1.75, 1.8, 1.85], F32)
    for i in range(1, n):
        m = lab == i
        if st[i, 4] < 4:
            continue
        ex, ey = cen[i]
        L = c.lab[..., 0][m]
        C = np.hypot(c.lab[..., 1][m], c.lab[..., 2][m])
        light = (L > 45) | (C > 25)
        r = np.sqrt(st[i, 4] / np.pi)
        soft = max(1.2, 0.9 * u + 0.06 * r)
        if light.mean() > 0.35 and r > 0.012 * S:      # an iris you can see
            r = float(np.clip(r, 0.014 * S, 0.06 * S))
            iris = np.median(c.lab[m][light], 0)
            T = lab_to_density(lab_style(iris[None, None], lift=0.2, chroma=0.85, cap=48))[0, 0]
            disc = blot(ex, ey, r, soft)
            dark = m & (c.lab[..., 0] < min(30, np.percentile(L, 30) + 8))
            if dark.sum() > 3:
                py, px = np.argwhere(dark).mean(0)
                pr = float(np.clip(np.sqrt(dark.sum() / np.pi), 0.35 * r, 0.7 * r))
            else:
                py, px, pr = ey, ex, 0.5 * r
            D = D * (1 - 0.85 * disc[..., None]) + wash(disc, T, r)
        else:                                          # a dark eye
            px, py, pr = ex, ey, float(np.clip(r, 0.011 * S, 0.022 * S))
        pupil = blot(px, py, pr, soft)
        D = D * (1 - 0.85 * pupil[..., None]) + wash(pupil, dark_T, pr)
        cr = max(1.0, pr * 0.28)
        cl = blur(blot(px - pr * 0.3, py - pr * 0.34, cr, 0.7), 0.4 * u + 0.3)
        D = D * (1 - 0.7 * cl)[..., None]
    return D


def perch_layer(c, ap, edge_d, strength=0.7):
    """The perch, painted rather than copied: a pale flat wash in its shape and a darker glaze over
    its shadows, both in simplified shapes with hard, pooled edges, the way the bird is painted.
    Away from the bird it ends in a ragged edge, with a little dry brush, rather than fading out."""
    u, N, H, W = c.u, c.N, c.H, c.W
    none = np.zeros((H, W, 3), F32)
    if ap.sum() < (20 * u) ** 2:
        return none
    dist = cv2.distanceTransform((~c.M0).astype(np.uint8), cv2.DIST_L2, 5) / c.S
    f = smoothstep(0.36, 0.08, dist + 0.25 * (N.fbm(H, W, 120 * u, 3) - .5))
    f *= smoothstep(0.02, 0.2, edge_d + 0.12 * (N.fbm(H, W, 90 * u, 3) - .5))
    dx, dy = N.field(H, W, 50 * u, 3.5 * u)
    A = smoothstep(0.35, 0.65, remap(blur(ap, 3 * u), dx, dy))
    f += 0.20 * (N.fbm(H, W, 90 * u, 3) - .5) + 0.04 * (N.fbm(H, W, 12 * u, 2) - .5)   # a ragged reach
    A *= smoothstep(0.30, 0.36, f)
    Mp = A > 0.5
    _, lab, st, _ = cv2.connectedComponentsWithStats(Mp.astype(np.uint8), connectivity=8)
    crumbs = np.isin(lab, np.nonzero(st[:, 4] < (25 * u) ** 2)[0])     # no stray specks
    A[crumbs] = 0
    Mp &= ~crumbs
    if Mp.sum() < 50:
        return none
    rgb8 = (np.clip(fill_outside(c.rgb, Mp.astype(F32), 6 * u), 0, 1) * 255).astype(np.uint8)
    ms = cv2.pyrMeanShiftFiltering(rgb8, max(4, int(16 * u)), 26).astype(F32) / 255   # flat shapes
    labm = rgb2lab(ms).astype(F32)
    T = fill_outside(lab_to_density(lab_style(labm, lift=0.40, chroma=0.7, cap=40)), Mp.astype(F32), 6 * u)
    Lm = blur(labm[..., 0], 9 * u)
    shadow = smoothstep(0.4, 0.6, remap(blur((Lm < np.percentile(Lm[Mp], 35)).astype(F32), 10 * u), dx, dy)) * Mp
    dry = smoothstep(0.30, 0.5, N.fbm(H, W, 14 * u, 3))
    wash = Mp * (1 - smoothstep(0.55, 0.36, f) * (1 - dry))           # dry brush where it runs out
    D = np.zeros((H, W, 3), F32)
    for g, frac, b, pk in ((wash, 0.75, 22, 0.55), (shadow, 0.45, 5, 0.7)):
        p, _ = pool((g > 0.5).astype(F32), (3 + 2 * N.r.random()) * u, pk)
        D += (g * p * frac * (0.8 + 0.4 * N.fbm(H, W, 60 * u, 3)))[..., None] * blur(T, b * u)
    return D * (strength * (1 + 0.3 * c.gran) * (0.75 + 0.25 * np.clip(f, 0, 1)))[..., None]


def surroundings(c, Z, Asil):
    """Loose, pale washes near the bird (in a muted version of its main color, greens and grays),
    and a few spatters of its own colors."""
    u, N, H, W, S = c.u, c.N, c.H, c.W, c.S
    dist = cv2.distanceTransform((~c.M0).astype(np.uint8), cv2.DIST_L2, 5) / S
    main = max((v for j, v in Z['zlab'].items() if j not in Z['white']), key=lambda v: v[1],
               default=(np.array([60, 0, 10], F32), 1))[0]
    pal = [np.array([86, main[1] * 0.25, main[2] * 0.25], F32), np.array([84, -9, 14], F32),
           np.array([84, 3, 7], F32), np.array([86, -4, -6], F32)]
    pw = np.array([0.25, 0.35, 0.25, 0.15])
    Tpal = [lab_to_density(p[None, None])[0, 0] for p in pal]
    cy = c.ys.mean() / S
    yy = c.gy[:, :1] / S
    field = 1 - dist / 0.28 + 0.8 * (N.fbm(H, W, 260 * u, 4) - .5) + 0.3 * np.clip((yy - cy) * 1.2, -0.35, 0.45)
    cand = np.argwhere(field > 0.55)
    L = np.zeros((H, W, 3), F32)
    for _ in range(int(N.r.integers(7, 12)) if len(cand) else 0):
        cy_, cx_ = cand[N.r.integers(len(cand))]
        a = S * (0.10 + 0.16 * N.r.random())
        b = a * (0.35 + 0.35 * N.r.random())
        ang = np.deg2rad(N.r.uniform(-35, 35) + (90 if N.r.random() < 0.25 else 0))
        x0, x1 = int(max(cx_ - a * 1.4, 0)), int(min(cx_ + a * 1.4, W))
        y0, y1 = int(max(cy_ - a * 1.4, 0)), int(min(cy_ + a * 1.4, H))
        if x1 - x0 < 4 or y1 - y0 < 4:
            continue
        X = c.gx[y0:y1, x0:x1] - cx_
        Y = c.gy[y0:y1, x0:x1] - cy_
        xr = X * np.cos(ang) + Y * np.sin(ang)
        yr = -X * np.sin(ang) + Y * np.cos(ang)
        hh, ww = y1 - y0, x1 - x0
        de = np.sqrt((xr / a) ** 2 + (yr / b) ** 2) + 0.55 * (N.fbm(hh, ww, a * 0.6, 4) - .5)
        m = (de < 1).astype(F32)
        if m.sum() < 20:
            continue
        p, _ = pool(m, (5 + 9 * N.r.random()) * u, 0.5 + 0.5 * N.r.random())
        col = Tpal[N.r.choice(len(Tpal), p=pw)] * (0.55 + 0.5 * N.r.random())
        L[y0:y1, x0:x1] += (m * p * (0.7 + 0.6 * N.fbm(hh, ww, a * 0.4, 3)))[..., None] * col
    L *= (smoothstep(0.15, 0.6, field) * (1 + 0.5 * c.gran))[..., None]
    hw = (14 * N.fbm(H, W, 90 * u, 3) ** 2) * u + 0.5
    L *= (0.15 + 0.85 * smoothstep(0.3, 1.0, dist * S / hw))[..., None]
    Lsp = np.zeros_like(L)
    for _ in range(int(N.r.integers(8, 16))):
        ang = N.r.random() * 2 * np.pi
        rad = S * (0.32 + 0.35 * N.r.random())
        x = int(c.xs.mean() + np.cos(ang) * rad)
        y = int(c.ys.mean() + np.sin(ang) * rad * 0.8)
        if not (0 <= x < W and 0 <= y < H):
            continue
        r = min(max(1.5, (N.r.pareto(2.2) + 0.4) * 2.5 * u), 8 * u)
        kz = list(Z['zcol'])
        src = Z['zcol'][kz[N.r.integers(len(kz))]] if kz else Tpal[0]
        m = np.zeros((H, W), np.uint8)
        cv2.circle(m, (x, y), int(r), 1, -1, cv2.LINE_AA)
        p, _ = pool(m.astype(F32), max(1, r * .35), 0.8)
        Lsp += (m * p)[..., None] * src * (0.2 + 0.25 * N.r.random())
    return (blur(L, 0.6 * u + 0.3) + Lsp) * (1 - blur(Asil, 4 * u))[..., None]


def finish(c, Dt):
    """Pigment density on paper -> sRGB, with the paper's grain and a faint embossing."""
    out = lin2srgb(srgb2lin(PAPER) * np.exp(-np.clip(Dt, 0, 5)))
    hb = blur(c.height, 1.0)
    emb = cv2.Sobel(hb, cv2.CV_32F, 1, 0, ksize=3) + cv2.Sobel(hb, cv2.CV_32F, 0, 1, ksize=3)
    out *= (1 - 0.02 * emb)[..., None]
    out *= (0.985 + 0.015 * c.height)[..., None]
    return np.clip(out, 0, 1)


def paint(folder, slug, seed, on_step=None, on_parts=None):
    """The finished plate (RGB, 0-1) for the bird `slug` whose inputs are in `folder`.
    on_step(name, image, alpha=None), if given, receives the picture after each stage
    (pipeline/stages.py uses it for the about page). on_parts(dict), if given, receives the
    painting's separate layers as pigment densities, plus the glaze shapes (pipeline/anim.py
    uses them to animate the painting). Neither changes anything in the painting."""
    step = on_step or (lambda *a: None)
    rgb, ab, ap, edge_d, em = prepare(*load(folder, slug), load_eyes(folder, slug))
    c = Ctx(rgb, ab, seed)
    u, N = c.u, c.N
    step('cut', rgb, np.maximum(ab, np.clip(ap, 0, 1) * 0.85))

    # the bird: a light wash, then mid-tone and dark glazes, in simplified shapes
    Asil, Aw, _ = silhouette(c, ab, 0.55, 8)
    Ms = Asil > 0.5
    Z = zones(c, Ms, 10, 16)                       # for the whites and the spatter colors
    rgb8 = (np.clip(fill_outside(c.rgb, c.M0.astype(F32), 6 * u), 0, 1) * 255).astype(np.uint8)
    ms = cv2.pyrMeanShiftFiltering(rgb8, max(4, int(18 * u)), 22).astype(F32) / 255   # big flat shapes
    step('shapes', ms, blur(Ms.astype(F32), 1.0))
    labm = rgb2lab(ms).astype(F32)
    T = lab_to_density(lab_style(labm, lift=0.18, chroma=1.0, cap=55))
    Lm = blur(labm[..., 0], 6 * u)
    dx, dy = N.field(c.H, c.W, 50 * u, 4 * u)

    def shape(mask, b):
        return smoothstep(0.4, 0.6, remap(blur(mask.astype(F32), b * u), dx, dy)) * Ms

    t_mid, t_dark = np.percentile(Lm[Ms], 60), np.percentile(Lm[Ms], 30)
    g1, g2, g3 = Ms.astype(F32), shape(Lm < t_mid, 9), shape(Lm < t_dark, 5)
    if on_step:                                    # the value plan: light, mid, dark
        step('values', finish(c, (0.12 * g1 + 0.28 * g2 + 0.42 * g3)[..., None] * np.array([1.0, 1.0, 0.95], F32)))
    D = np.zeros((c.H, c.W, 3), F32)
    for name, g, frac, b, pk in [('wash', g1, 0.55, 26, 0.25), ('mid', g2, 0.35, 10, 0.55), ('dark', g3, 0.35, 4, 0.7)]:
        p, _ = pool((g > 0.5).astype(F32), (3 + 3 * N.r.random()) * u, pk)
        col = blur(fill_outside(T, Ms.astype(F32), 6 * u), b * u)
        D += (g * p * frac * (0.85 + 0.3 * N.fbm(c.H, c.W, 90 * u, 3)))[..., None] * col
        if on_step:
            step(name, finish(c, D))
    wz = np.isin(Z['zone'], list(Z['white'])).astype(F32)
    D *= (1 - 0.5 * wz * (1 - g3))[..., None]      # whites lifted
    D, _ = form(c, Ms, D, 0.35, 0.2)
    D = eye(c, Ms, D) if em is None else eyes_from_matte(c, D, em)
    D = D * Aw[..., None] * (1 + 0.30 * c.gran * Aw)[..., None]   # soft edges, granulation
    bird = blur(D, 0.6 * u + 0.3)

    # parts too thin for the silhouette (tail streamers, toes): a fine brush line in local color
    fine = (blur(ab, 0.6 * u) > 0.22) & ~cv2.dilate(Ms.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    if fine.any():
        Tl = lab_to_density(lab_style(fill_outside(blur(c.lab, 3 * u), (ab > 0.22).astype(F32), 4 * u),
                                      lift=0.12, chroma=1.0, cap=52))
        fl = blur(fine.astype(F32), 0.7 * u + 0.3)
        bird = bird * (1 - fl[..., None]) + (fl * 0.85)[..., None] * Tl
        Asil = np.maximum(Asil, fl)
    if on_step:
        step('details', finish(c, bird))

    perch = perch_layer(c, ap, edge_d, strength=0.7) * (1 - 0.9 * Asil)[..., None]
    Dt = bird + perch
    if on_step:
        step('perch', finish(c, Dt))
    around = surroundings(c, Z, Asil)
    if on_parts:
        on_parts(dict(g1=g1, g2=g2, g3=g3, bird=bird, perch=perch, around=around))
    return finish(c, Dt + around)


# ---------------------------------------------------------------- output
def save_jpg(path, rgb, q=90):
    cv2.imwrite(str(path), cv2.cvtColor((np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8), cv2.COLOR_RGB2BGR),
                [cv2.IMWRITE_JPEG_QUALITY, q])


def paper_color(im):
    """The paper's color: the bright end of the plate's border."""
    h, w = im.shape[:2]
    b = max(8, min(h, w) // 25)
    border = np.concatenate([im[:b].reshape(-1, 3), im[-b:].reshape(-1, 3), im[:, :b].reshape(-1, 3), im[:, -b:].reshape(-1, 3)])
    return np.percentile(border, 75, axis=0)


def unpaint(im, paper):
    """(color, alpha) such that color at alpha over `paper` gives `im` back: pigment over paper.
    Alpha is how far a pixel is below the paper color in its darkest channel; faint paper grain
    (under 3%) becomes fully clear."""
    t = np.clip(im / paper, 0, 1)
    a = np.clip((1 - t.min(2)) / 0.9, 0, 1)
    a = np.clip((a - 0.03) / 0.97, 0, 1) ** 0.9
    col = np.where(a[..., None] > 1e-3, (im - (1 - a[..., None]) * paper) / np.maximum(a[..., None], 1e-3), paper)
    return col, a


def paper_to_alpha(src, dst, size=1000):
    """Make a painting's paper transparent, so the web page's parchment shows through, then crop to
    the paint and center it on a square sheet (at most size x size), so every painting fills the same
    frame. The edges fade out too, so nothing ends in a straight line."""
    im = cv2.imread(str(src)).astype(np.float32) / 255
    h, w = im.shape[:2]
    col, a = unpaint(im, paper_color(im))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    e = np.minimum.reduce([xx, yy, w - 1 - xx, h - 1 - yy]) / (0.08 * min(h, w))
    a *= np.clip(e, 0, 1) ** 1.5
    out = (np.dstack([np.clip(col, 0, 1), a]) * 255).astype(np.uint8)
    ys, xs = np.where(out[..., 3] > 14)
    m = int(0.02 * max(h, w))
    out = out[max(ys.min() - m, 0):min(ys.max() + m + 1, h), max(xs.min() - m, 0):min(xs.max() + m + 1, w)]
    h, w = out.shape[:2]
    S = max(h, w)
    sheet = np.zeros((S, S, 4), np.uint8)
    y0, x0 = (S - h) // 2, (S - w) // 2
    sheet[y0:y0 + h, x0:x0 + w] = out
    if S > size:
        sheet = cv2.resize(sheet, (size, size), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(dst), sheet, [cv2.IMWRITE_WEBP_QUALITY, 90])


if __name__ == '__main__':
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    folder, slug, seed, out = sys.argv[1:]
    save_jpg(out, paint(folder, slug, int(seed)))
