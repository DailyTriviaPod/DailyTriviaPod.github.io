"""Makes static/score/0.png ... 6.png: share-preview cards where the logo's
question marks turn red one per correct answer (clockwise from the top).
Run once; the images are committed with the site. Needs Pillow, numpy, scipy."""
import math, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = sys.argv[1] if len(sys.argv) > 1 else "Anton-Regular.ttf"

logo = np.array(Image.open(os.path.join(ROOT, "static", "logo.jpg")).convert("RGB")).astype(float)
r, g, b = logo[..., 0], logo[..., 1], logo[..., 2]
redness = np.clip((r - (g + b) / 2) / 225.0, 0, 1)          # 0 = background, 1 = solid red
core = redness > 0.5
lab, n = ndimage.label(core)
sizes = ndimage.sum(core, lab, range(1, n + 1))
parts = [i + 1 for i, s in enumerate(sizes) if s > 500]
cy, cx = (np.array(logo.shape[:2]) - 1) / 2
def ang(i):
    ys, xs = np.where(lab == i)
    return math.atan2(xs.mean() - cx, -(ys.mean() - cy)) % (2 * math.pi)   # clockwise from 12 o'clock
by_size = sorted(parts, key=lambda i: -sizes[i - 1])
arms = sorted(by_size[:6], key=ang)                          # the 6 question marks
dot = by_size[6]                                             # the center dot
dys, dxs = np.where(lab == dot)
dcy, dcx = dys.mean(), dxs.mean()
YY, XX = np.mgrid[0:logo.shape[0], 0:logo.shape[1]]
theta = np.arctan2(XX - dcx, -(YY - dcy)) % (2 * math.pi)  # clockwise from 12 o'clock
rad = np.hypot(XX - dcx, YY - dcy)
# give every anti-aliased edge pixel to its nearest shape
_, (iy, ix) = ndimage.distance_transform_edt(lab == 0, return_indices=True)
owner = lab[iy, ix]
RED = np.array([230.0, 0, 0])
WHITE = np.array([255.0, 255, 255])

def recolor(k):
    out = logo.copy()
    for j, arm in enumerate(arms):
        if j < k:
            continue                                         # correct answers stay red
        m = (owner == arm) & (redness > 0.02)
        a = redness[m][:, None]
        out[m] = out[m] + a * (WHITE - logo[m])              # red -> white, keep edges smooth
    # center dot fills in red like a pie, clockwise from the top: k/6 of it
    m = (owner == dot) & (redness > 0.02)
    edge = k / 6 * 2 * math.pi
    d = np.minimum(theta[m], 2 * math.pi - theta[m]) if k == 0 else None
    if k == 6:
        keep_red = np.ones(m.sum())
    elif k == 0:
        keep_red = np.zeros(m.sum())
    else:
        # distance (in pixels) inside the red wedge; soft 1px edges on both cuts
        t = theta[m]
        inside = np.minimum(t, edge - t) * rad[m]
        keep_red = np.clip(inside + 0.5, 0, 1)
    a = (redness[m] * (1 - keep_red))[:, None]
    out[m] = out[m] + a * (WHITE - logo[m])
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8"))

W, H = 1200, 630
big = ImageFont.truetype(FONT, 230)
mid = ImageFont.truetype(FONT, 50)
small = ImageFont.truetype(FONT, 34)
os.makedirs(os.path.join(ROOT, "static", "score"), exist_ok=True)
for k in range(7):
    card = Image.new("RGB", (W, H), (0, 0, 0))
    card.paste(recolor(k).resize((560, 560), Image.LANCZOS), (40, 35))
    d = ImageDraw.Draw(card)
    x, y = 650, 70
    d.text((x, y), str(k), font=big, fill=(227, 18, 11))
    d.text((x + d.textlength(str(k), font=big), y), "/6", font=big, fill=(255, 255, 255))
    d.text((x + 4, 375), "THE DAILY TRIVIA PODCAST", font=mid, fill=(255, 255, 255))
    d.rectangle((x + 4, 448, x + 110, 454), fill=(227, 18, 11))
    d.text((x + 4, 478), "CAN YOU BEAT MY SCORE?", font=small, fill=(168, 168, 168))
    card.save(os.path.join(ROOT, "static", "score", "%d.png" % k), optimize=True)
print("made 7 cards")
