"""Build the two aligned landing-page hero images (public/landing/hero-code*.jpg, hero-board*.jpg).

1. Run the frontend dev server and screenshot scripts/hero-shots/screens.html#code and #board at 1600x1000.
2. Download the base photo: https://images.pexels.com/photos/1229861/pexels-photo-1229861.jpeg?w=2600
   (Pexels license: free to use, no attribution required).
3. python composite.py <photo.jpg> <code.png> <board.png> ../../public/landing

QUAD holds the laptop screen's corners in that photo; it only fits that exact image at 2600px wide.
"""
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageEnhance, ImageChops

photo_path, code_path, board_path, out_dir = sys.argv[1:5]
photo = Image.open(photo_path).convert('RGB')
W, H = photo.size

# Glass corners (inside the silver rim) in photo pixels: TL, TR, BR, BL.
QUAD = [(1163, 363), (2230, 298), (2033, 1382), (940, 1268)]


def homography(dst, src):
    """Coefficients mapping output (dst) pixels to input (src) pixels, for Image.transform(PERSPECTIVE)."""
    A, B = [], []
    for (x, y), (u, v) in zip(dst, src):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); B.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); B.append(v)
    return np.linalg.solve(np.array(A, float), np.array(B, float)).tolist()


def screen_canvas(path):
    shot = Image.open(path).convert('RGB').resize((1600, 1000), Image.LANCZOS)
    pad = 34
    canvas = Image.new('RGB', (1600 + pad * 2, 1000 + pad * 2), (6, 6, 9))
    canvas.paste(shot, (pad, pad))
    return canvas


def warp(canvas):
    cw, ch = canvas.size
    coeffs = homography(QUAD, [(0, 0), (cw, 0), (cw, ch), (0, ch)])
    return canvas.transform((W, H), Image.PERSPECTIVE, coeffs, Image.BICUBIC)


def quad_mask():
    s = 4
    m = Image.new('L', (W * s, H * s), 0)
    ImageDraw.Draw(m).polygon([(x * s, y * s) for x, y in QUAD], fill=255)
    return m.resize((W, H), Image.LANCZOS)


mask = quad_mask()
# The original glass carries reflections; keep their highlights on top of the new screen.
reflect = ImageEnhance.Contrast(photo).enhance(1.4)
reflect = ImageChops.subtract(reflect, Image.new('RGB', (W, H), (95, 95, 105))).filter(ImageFilter.GaussianBlur(14))


def compose(screen_path, room_gain, screen_gain, tint, spill):
    room = ImageEnhance.Brightness(photo).enhance(room_gain)
    room = Image.blend(room, Image.new('RGB', (W, H), tint), 0.07)
    scr = warp(screen_canvas(screen_path)).filter(ImageFilter.GaussianBlur(0.9))
    scr = ImageEnhance.Brightness(scr).enhance(screen_gain)
    scr = ImageChops.screen(scr, ImageEnhance.Brightness(reflect).enhance(0.5))
    out = Image.composite(scr, room, mask)
    if spill:
        # Light from the screen falling on the keyboard deck and desk.
        glow = Image.new('L', (W, H), 0)
        ImageDraw.Draw(glow).ellipse((700, 1150, 2400, 1750), fill=spill)
        glow = glow.filter(ImageFilter.GaussianBlur(160))
        out = Image.composite(ImageChops.screen(out, Image.new('RGB', (W, H), (190, 180, 230))), out, glow)
    # Gentle vignette so the headline side stays dark.
    vig = Image.new('L', (W, H), 0)
    ImageDraw.Draw(vig).ellipse((-W * 0.25, -H * 0.2, W * 1.35, H * 1.25), fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(260))
    out = Image.composite(out, ImageEnhance.Brightness(out).enhance(0.45), vig)
    return out


code = compose(code_path, room_gain=0.55, screen_gain=0.9, tint=(10, 14, 40), spill=0)
board = compose(board_path, room_gain=0.95, screen_gain=0.86, tint=(60, 30, 110), spill=70)

for name, im in (('hero-code', code), ('hero-board', board)):
    im.resize((2400, round(2400 * H / W)), Image.LANCZOS).save(f'{out_dir}/{name}.jpg', quality=80, optimize=True, progressive=True)
    im.resize((1200, round(1200 * H / W)), Image.LANCZOS).save(f'{out_dir}/{name}-1200.jpg', quality=78, optimize=True, progressive=True)
print('ok')
