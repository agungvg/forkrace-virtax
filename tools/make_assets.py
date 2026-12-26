#!/usr/bin/env python3
"""Generate ForkRace logo (glossy coin emblem) + thumbnail with PIL.

Design: gold coin, dark-green enamel centre, a fork splitting into three
racing lanes, one lane crowned with a star, checkered arc at the rim.
Supersampled 2x then downscaled for clean edges. PNG only.
"""
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)

INK = (21, 23, 18, 255)
GREEN = (14, 91, 63, 255)
GREEN_D = (8, 58, 40, 255)
AMBER = (245, 163, 0, 255)
GOLD = (232, 178, 44, 255)
GOLD_L = (255, 219, 110, 255)
GOLD_D = (168, 116, 18, 255)
CREAM = (244, 241, 230, 255)
MINT = (207, 232, 212, 255)
RED = (207, 63, 42, 255)


def font(size, bold=True):
    names = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    return ImageFont.load_default()


def star(draw, cx, cy, r, fill):
    pts = []
    for i in range(10):
        rad = r if i % 2 == 0 else r * 0.45
        ang = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    draw.polygon(pts, fill=fill, outline=INK, width=max(2, int(r * 0.08)))


def make_logo(size=1024):
    S = size * 2  # supersample
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    c = S // 2
    R = int(S * 0.47)

    # coin body: layered gold rings for a struck-metal feel
    d.ellipse([c - R, c - R, c + R, c + R], fill=GOLD_D)
    r2 = int(R * 0.965)
    d.ellipse([c - r2, c - r2, c + r2, c + r2], fill=GOLD)
    # reeded edge ticks
    for i in range(72):
        a = i * math.pi / 36
        x1, y1 = c + R * 0.925 * math.cos(a), c + R * 0.925 * math.sin(a)
        x2, y2 = c + R * 0.965 * math.cos(a), c + R * 0.965 * math.sin(a)
        d.line([x1, y1, x2, y2], fill=GOLD_D, width=int(S * 0.006))
    # enamel centre
    r3 = int(R * 0.82)
    d.ellipse([c - r3, c - r3, c + r3, c + r3], fill=GREEN_D, outline=GOLD_L, width=int(S * 0.012))
    r4 = int(R * 0.775)
    d.ellipse([c - r4, c - r4, c + r4, c + r4], fill=GREEN)

    # checkered arc across the top of the enamel
    for i in range(14):
        a0 = math.radians(195 + i * 10.7)
        rr = r4 * 0.93
        x, y = c + rr * math.cos(a0), c + rr * math.sin(a0)
        s = S * 0.021
        d.rectangle([x - s, y - s, x + s, y + s],
                    fill=CREAM if i % 2 == 0 else INK)

    # fork: one stem splitting into three lanes (bezier-ish polylines)
    stem_x, stem_y = c - int(R * 0.42), c + int(R * 0.34)
    split_x, split_y = c - int(R * 0.05), c + int(R * 0.05)
    lanes = [
        (c + int(R * 0.46), c - int(R * 0.34), AMBER, True),    # winner lane
        (c + int(R * 0.50), c + int(R * 0.02), MINT, False),
        (c + int(R * 0.44), c + int(R * 0.38), CREAM, False),
    ]
    w = int(S * 0.030)
    # stem (the captured point)
    d.line([stem_x, stem_y, split_x, split_y], fill=CREAM, width=w)
    d.ellipse([stem_x - w, stem_y - w, stem_x + w, stem_y + w],
              fill=AMBER, outline=INK, width=int(S * 0.007))
    for ex, ey, col, winner in lanes:
        pts = []
        for t_i in range(41):
            t = t_i / 40
            # quadratic bezier: split -> control -> end
            cxq, cyq = split_x + (ex - split_x) * 0.55, split_y
            x = (1 - t) ** 2 * split_x + 2 * (1 - t) * t * cxq + t ** 2 * ex
            y = (1 - t) ** 2 * split_y + 2 * (1 - t) * t * cyq + t ** 2 * ey
            pts.append((x, y))
        d.line(pts, fill=col, width=w if winner else int(w * 0.8), joint="curve")
        r_end = int(S * 0.034) if winner else int(S * 0.027)
        d.ellipse([ex - r_end, ey - r_end, ex + r_end, ey + r_end],
                  fill=col, outline=INK, width=int(S * 0.007))
    # winner star above the amber lane end
    star(d, lanes[0][0] + int(R * 0.02), lanes[0][1] - int(R * 0.17),
         int(S * 0.055), AMBER)

    # gloss: soft diagonal highlight clipped to the coin
    gloss = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gloss)
    gd.ellipse([c - R * 0.92, c - R * 1.28, c + R * 0.28, c - R * 0.28],
               fill=(255, 255, 255, 42))
    gd.ellipse([c - R * 0.78, c - R * 1.18, c - R * 0.05, c - R * 0.48],
               fill=(255, 255, 255, 34))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse([c - R, c - R, c + R, c + R], fill=255)
    img.paste(Image.composite(gloss, Image.new("RGBA", (S, S), (0, 0, 0, 0)), mask),
              (0, 0), Image.composite(gloss, Image.new("RGBA", (S, S), (0, 0, 0, 0)), mask))

    img = img.resize((size, size), Image.LANCZOS)
    img.save(ASSETS / "logo.png")
    return img


def make_thumbnail(logo):
    W, H = 1280, 720
    img = Image.new("RGB", (W, H), CREAM[:3])
    d = ImageDraw.Draw(img, "RGBA")
    # grid
    for x in range(0, W, 34):
        d.line([x, 0, x, H], fill=(21, 23, 18, 18))
    for y in range(0, H, 34):
        d.line([0, y, W, y], fill=(21, 23, 18, 18))
    # checkered top strip
    for i in range(0, W, 36):
        d.rectangle([i, 0, i + 36, 18], fill=INK if (i // 36) % 2 == 0 else (255, 255, 255, 255))
        d.rectangle([i, 18, i + 36, 36], fill=(255, 255, 255, 255) if (i // 36) % 2 == 0 else INK)
    d.line([0, 36, W, 36], fill=INK, width=3)

    coin = logo.resize((460, 460), Image.LANCZOS)
    img.paste(coin, (70, 150), coin)

    d.text((580, 120), "VIRTAX · MACHINE / DISK / POINT", font=font(27), fill=GREEN)
    d.text((576, 168), "ForkRace", font=font(104), fill=INK)
    d.rectangle([580, 292, 1216, 352], fill=AMBER, outline=INK, width=3)
    d.text((596, 304), "Stop guessing. Race the forks.", font=font(34), fill=INK)
    lines = [
        "Capture one point, fork N machines,",
        "race strategies → keep the winner.",
    ]
    y = 386
    for line in lines:
        d.text((580, y), line, font=font(33, bold=False), fill=INK)
        y += 50
    # honesty badge
    d.rounded_rectangle([580, 512, 1216, 572], radius=30, fill=RED, outline=INK, width=3)
    d.text((606, 528), "WEB = SIMULATION · DEMO = SHIM", font=font(27), fill=(255, 255, 255, 255))
    d.text((580, 600), "doctor · plan · demo · run --yes", font=font(30), fill=(92, 96, 85, 255))
    img.save(ASSETS / "thumbnail.png")
    return img


if __name__ == "__main__":
    logo = make_logo()
    make_thumbnail(logo)
    print("wrote", ASSETS / "logo.png", ASSETS / "thumbnail.png")
