"""The painter's handling of the eye matte from eyes.py."""
import numpy as np

from watercolor import F32, Ctx, eyes_from_matte, prepare


def bird_photo():
    """A plain gray photo with a round 'bird' and a dark eye spot, its mattes, and the eye's matte."""
    H, W = 900, 1200
    yy, xx = np.mgrid[0:H, 0:W]
    img = np.full((H, W, 3), 0.6, F32)
    ab = (((yy - 450) ** 2 + (xx - 600) ** 2) < 250 ** 2).astype(F32)
    eye = (((yy - 330) ** 2 + (xx - 700) ** 2) < 12 ** 2).astype(F32)
    img[eye > 0] = 0.05
    return img, ab, ab.copy(), eye


def test_eye_matte_follows_the_photo_into_the_plate():
    rgb, ab, _, _, em = prepare(*bird_photo())
    assert em.shape == ab.shape
    dark = (rgb.mean(2) < 0.2) & (ab > 0.5)
    ey, ex = np.argwhere(em > 0.5).mean(0)
    dy, dx = np.argwhere(dark).mean(0)
    assert abs(ey - dy) < 1.5 and abs(ex - dx) < 1.5


def test_no_matte_means_the_painter_looks_for_itself():
    img, ab, af, _ = bird_photo()
    assert prepare(img, ab, af)[4] is None


def test_a_dark_eye_is_painted_dark_where_the_matte_is():
    rgb, ab, _, _, em = prepare(*bird_photo())
    c = Ctx(rgb, ab, 1)
    D = eyes_from_matte(c, np.zeros((c.H, c.W, 3), F32), em)
    ey, ex = np.argwhere(em > 0.5).mean(0).round().astype(int)
    assert D[ey + 3, ex + 3].mean() > 1.5                 # the pupil (off the catchlight)
    assert D[ey + 60, ex].mean() == 0                       # nothing elsewhere
    assert eyes_from_matte(c, D * 0, em * 0).max() == 0     # an empty matte: no eye at all
