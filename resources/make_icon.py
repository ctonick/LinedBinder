#!/usr/bin/env python3
"""
Draws the Lined Binder app icon and writes:
  icon_1024.png, LinedBinder.icns, icon_preview.png
Everything is drawn in code (no external art), supersampled 2x.
Coordinates are in 1024-px icon space (macOS icon grid: body 824 px at 100,100).
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageChops

K = 2                       # supersampling factor
S = 1024 * K
OUT = os.path.dirname(os.path.abspath(__file__))


def k(*v):
    return [int(round(x * K)) for x in v]


def hexc(h, a=255):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def gradient(w, h, stops, horizontal=False):
    """Multi-stop linear gradient. stops: [(pos 0..1, '#rrggbb' or rgba tuple)]."""
    n = w if horizontal else h
    t = np.linspace(0, 1, n)
    cols = [hexc(c) if isinstance(c, str) else c for _, c in stops]
    pos = [p for p, _ in stops]
    chans = [np.interp(t, pos, [c[i] for c in cols]) for i in range(4)]
    line = np.stack(chans, axis=-1).astype(np.uint8)
    if horizontal:
        arr = np.broadcast_to(line[None, :, :], (h, w, 4))
    else:
        arr = np.broadcast_to(line[:, None, :], (h, w, 4))
    return Image.fromarray(np.ascontiguousarray(arr), "RGBA")


def rr_mask(size, box, r):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle(box, radius=r, fill=255)
    return m


def paste_grad(canvas, box, stops, radius=0, horizontal=False, clip=None):
    x0, y0, x1, y1 = box
    g = gradient(x1 - x0, y1 - y0, stops, horizontal)
    m = rr_mask((x1 - x0, y1 - y0), (0, 0, x1 - x0 - 1, y1 - y0 - 1), radius)
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    layer.paste(g, (x0, y0), m)
    if clip is not None:
        a = ImageChops.multiply(layer.getchannel("A"), clip)
        layer.putalpha(a)
    canvas.alpha_composite(layer)


def soft_shadow(canvas, draw_fn, blur, opacity, clip=None):
    layer = Image.new("L", canvas.size, 0)
    draw_fn(ImageDraw.Draw(layer))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    if clip is not None:
        layer = ImageChops.multiply(layer, clip)
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sh.putalpha(layer.point(lambda v: int(v * opacity)))
    canvas.alpha_composite(sh)


def build():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    body = k(100, 100, 924, 924)
    R = k(185)[0]
    body_mask = rr_mask((S, S), body, R)

    # --- icon drop shadow (macOS icons carry their own)
    soft_shadow(img, lambda d: d.rounded_rectangle(k(100, 106, 924, 930), radius=R, fill=255),
                blur=k(10)[0], opacity=0.30)

    # --- gunmetal body
    paste_grad(img, body, [(0, "#70758f"), (0.5, "#4a4e66"), (1, "#3a3d54")], radius=R)

    # bevel: light top-left edge, dark bottom edge
    bevel = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(bevel)
    d.rounded_rectangle(body, radius=R, outline=(255, 255, 255, 70), width=k(5)[0])
    fade = gradient(S, S, [(0, (255, 255, 255, 255)), (0.5, (255, 255, 255, 0)),
                           (1, (255, 255, 255, 0))]).getchannel("A")
    bevel.putalpha(ImageChops.multiply(bevel.getchannel("A"), fade))
    img.alpha_composite(bevel)

    # --- shelf
    shelf_top = 742
    paste_grad(img, k(100, shelf_top, 924, 924),
               [(0, "#22243a"), (0.3, "#34374f"), (1, "#3c3f58")], clip=body_mask)
    line = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(line).rectangle(k(100, shelf_top, 924, shelf_top + 3), fill=(150, 156, 186, 150))
    line.putalpha(ImageChops.multiply(line.getchannel("A"), body_mask))
    img.alpha_composite(line)

    # --- three equal binders: two upright, the third leaning on the second
    BW, BH = 150, 470                     # binder width / height
    top = shelf_top - BH
    CHAR = [(0, "#17181e"), (0.18, "#3c3e4b"), (0.42, "#2c2d37"), (1, "#121318")]
    SLATE = [(0, "#3a3f52"), (0.22, "#7a8199"), (0.5, "#5a6078"), (1, "#30344a")]
    STEEL = [(0, "#2d4466"), (0.22, "#7096c8"), (0.5, "#4d6f9f"), (1, "#26385a")]

    def draw_binder(canvas, x0, stops, label):
        x1 = x0 + BW
        paste_grad(canvas, k(x0, top, x1, shelf_top + 2), stops, radius=k(14)[0],
                   horizontal=True)
        hl = Image.new("RGBA", (S, S), (0, 0, 0, 0))     # top edge highlight
        ImageDraw.Draw(hl).rounded_rectangle(k(x0 + 6, top + 3, x1 - 6, top + 9),
                                             radius=k(3)[0], fill=(255, 255, 255, 60))
        canvas.alpha_composite(hl)
        d = ImageDraw.Draw(canvas)
        lx0, lx1, ly0, ly1 = x0 + 20, x1 - 20, top + 56, top + 330
        if label == "lined":
            soft_shadow(canvas, lambda dd: dd.rounded_rectangle(k(lx0, ly0 + 4, lx1, ly1 + 4),
                                                                radius=k(10)[0], fill=255),
                        blur=k(4)[0], opacity=0.5)
            paste_grad(canvas, k(lx0, ly0, lx1, ly1), [(0, "#fbf7ea"), (1, "#e6dfc6")],
                       radius=k(10)[0])
            d = ImageDraw.Draw(canvas)
            for y in range(ly0 + 24, ly1 - 16, 19):          # script text lines
                x_end = lx1 - 14 if (y // 19) % 3 else lx1 - 40
                d.rounded_rectangle(k(lx0 + 14, y, x_end, y + 5), radius=k(2)[0],
                                    fill=hexc("#cfc7ad"))
            W = k(7)[0]
            red, blue = hexc("#d8302a"), hexc("#2f55d4")
            a, b = ly0 + 16, ly1 - 16
            rx, bx = lx0 + 34, lx1 - 34
            d.line(k(rx, a, rx, b), fill=red, width=W)       # straight: on camera
            for yy in (a, b):
                d.line(k(rx - 13, yy, rx + 13, yy), fill=red, width=W)
            mid0 = a + 90
            pts = [(bx, a), (bx, mid0)]                      # squiggle: off camera
            for i in range(1, 7):
                pts.append((bx + (10 if i % 2 else -10), mid0 + i * 12))
            pts += [(bx, mid0 + 84), (bx, b)]
            d.line([tuple(k(*q)) for q in pts], fill=blue, width=W, joint="curve")
            for yy in (a, b):
                d.line(k(bx - 13, yy, bx + 13, yy), fill=blue, width=W)
        else:
            color = "#3cff3c" if label == "green" else "#ffb63c"
            d.rounded_rectangle(k(lx0 - 3, ly0 - 3, lx1 + 3, ly1 + 3), radius=k(10)[0],
                                fill=hexc("#0b0c12"))
            d.rounded_rectangle(k(lx0, ly0, lx1, ly1), radius=k(8)[0], fill=hexc("#000000"))
            glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
            g = ImageDraw.Draw(glow)
            yy, i = ly0 + 20, 0
            widths = [0.8, 0.55, 0.7, 0.4, 0.65, 0.5, 0.75]
            while yy < ly1 - 14:
                w = (lx1 - lx0 - 30) * widths[i % len(widths)]
                g.rounded_rectangle(k(lx0 + 15, yy, lx0 + 15 + w, yy + 8), radius=k(2)[0],
                                    fill=hexc(color))
                yy, i = yy + 24, i + 1
            canvas.alpha_composite(glow.filter(ImageFilter.GaussianBlur(k(4)[0])))
            canvas.alpha_composite(glow)
        # chrome finger-hole ring
        cx, cy, r = (x0 + x1) // 2, top + 392, 30
        soft_shadow(canvas, lambda dd: dd.ellipse(k(cx - r, cy - r + 4, cx + r, cy + r + 4),
                                                  fill=255), blur=k(3)[0], opacity=0.6)
        paste_grad(canvas, k(cx - r, cy - r, cx + r, cy + r),
                   [(0, "#f4f5fa"), (0.5, "#a9adbf"), (1, "#545869")], radius=k(r)[0])
        ri = int(r * 0.66)
        paste_grad(canvas, k(cx - ri, cy - ri, cx + ri, cy + ri),
                   [(0, "#05060a"), (1, "#24263a")], radius=k(ri)[0])

    import math
    X1, X2 = 224, 386                      # upright binders (12 px apart)
    THETA = 14                             # lean, degrees
    contact_y = top + 30                   # where the leaning spine touches binder 2
    t = (shelf_top - contact_y) / math.cos(math.radians(THETA))
    PX = X2 + BW + t * math.sin(math.radians(THETA))   # leaning binder's floor corner

    # floor shadows
    for x0 in (X1, X2):
        soft_shadow(img, lambda d, x0=x0: d.ellipse(k(x0 - 6, shelf_top - 10, x0 + BW + 24,
                                                      shelf_top + 26), fill=255),
                    blur=k(10)[0], opacity=0.55, clip=body_mask)
    bx1 = PX + BW * math.cos(math.radians(THETA))
    soft_shadow(img, lambda d: d.ellipse(k(PX - 10, shelf_top - 14, bx1 + 30, shelf_top + 24),
                                         fill=255),
                blur=k(10)[0], opacity=0.5, clip=body_mask)

    draw_binder(img, X1, CHAR, "lined")
    draw_binder(img, X2, SLATE, "green")

    # leaning binder: drawn upright on its own layer, then rotated about its
    # bottom-left corner so the top rests against binder 2
    lean = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw_binder(lean, int(round(PX)), STEEL, "amber")
    lean = lean.rotate(THETA, resample=Image.BICUBIC, center=(PX * K, shelf_top * K))
    # its shadow falling onto binder 2 and the back wall
    sh = lean.getchannel("A").filter(ImageFilter.GaussianBlur(k(10)[0]))
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    shadow.putalpha(sh.point(lambda v: int(v * 0.45)))
    img.alpha_composite(shadow, (-k(8)[0], k(4)[0]))
    img.alpha_composite(lean)

    # --- rim: a thin light edge all the way round, brighter at the top
    rim = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(rim).rounded_rectangle(body, radius=R, outline=(255, 255, 255, 255),
                                          width=k(4)[0])
    rim_fade = gradient(S, S, [(0, (255, 255, 255, 120)), (0.5, (255, 255, 255, 55)),
                               (1, (255, 255, 255, 70))]).getchannel("A")
    rim.putalpha(ImageChops.multiply(rim.getchannel("A"), rim_fade))
    img.alpha_composite(rim)

    # --- gentle top sheen, clipped to body
    sheen = gradient(S, S, [(0, (255, 255, 255, 40)), (0.35, (255, 255, 255, 0)),
                            (1, (255, 255, 255, 0))])
    sheen.putalpha(ImageChops.multiply(sheen.getchannel("A"), body_mask))
    img.alpha_composite(sheen)

    return img.resize((1024, 1024), Image.LANCZOS)


if __name__ == "__main__":
    icon = build()
    icon.save(os.path.join(OUT, "icon_1024.png"))
    icon.save(os.path.join(OUT, "LinedBinder.icns"))
    # preview sheet: 1024 + common small sizes on light and dark backgrounds
    sizes = [512, 256, 128, 64, 32, 16]
    W, H = 1024 + 40 + 560, 1100
    sheet = Image.new("RGBA", (W, H), (236, 236, 240, 255))
    dark = Image.new("RGBA", (560, H // 2), (40, 40, 46, 255))
    sheet.alpha_composite(dark, (1064, H // 2))
    sheet.alpha_composite(icon, (20, 38))
    for row, top in ((0, 20), (1, H // 2 + 20)):
        x, y = 1080, top
        for s in sizes[1:]:
            sheet.alpha_composite(icon.resize((s, s), Image.LANCZOS), (x, y))
            x += s + 16
            if x > W - 140:
                x, y = 1080, y + 280
    sheet.save(os.path.join(OUT, "icon_preview.png"))
    print("wrote icon_1024.png, LinedBinder.icns, icon_preview.png")
