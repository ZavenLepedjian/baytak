"""
Builds the brand assets of the website from files that already live in this repo. Nothing is redrawn or recoloured:
the logo (assets/adaptive-icon.png) is only cropped to its mark, scaled and placed on a tile.

Run from the repo root:
    python website/tools/make-brand-assets.py [path to an unpacked @phosphor-icons/core package]

  - favicons : favicon.ico (16, 32, 48), PNGs for tabs, Android/Chrome and the iPhone home screen, and site.webmanifest
  - screens  : real app screens (marketing/screens-adoption, fictional "Cedar Residence" data) as web images
  - social   : the 1200 x 630 preview image people see when a link is shared (needs Playwright and Chrome; skipped if missing)
  - icons    : adds the store and WhatsApp logos from Phosphor (MIT) to the icon sprite (only when a package path is given)
Needs: pip install pillow   (and playwright for the social image)
"""
import base64
import json
import mimetypes
import pathlib
import re
import struct
import sys

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "website" / "public"
IMG = PUBLIC / "assets" / "img"
SCREENS = ROOT / "marketing" / "screens-adoption"
LOGO = ROOT / "assets" / "adaptive-icon.png"

WHITE = (255, 255, 255, 255)


def mark():
    """The logo's mark only (its own pixels, trimmed of the empty margin)."""
    src = Image.open(LOGO).convert("RGBA")
    return src.crop(src.getchannel("A").getbbox())


def fit(mark_img, height):
    width = round(mark_img.width * height / mark_img.height)
    return mark_img.resize((width, height), Image.LANCZOS)


def tab_icon(size, fill=0.94):
    """Mark on a transparent square, as large as the square allows: the tab is tiny, so every pixel counts."""
    m = fit(mark(), round(size * fill))
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.alpha_composite(m, ((size - m.width) // 2, (size - m.height) // 2))
    return canvas


def tile_icon(size, fill):
    """Mark on an opaque white square (home screens and installers draw their own corners and masks)."""
    m = fit(mark(), round(size * fill))
    canvas = Image.new("RGBA", (size, size), WHITE)
    canvas.alpha_composite(m, ((size - m.width) // 2, (size - m.height) // 2))
    return canvas


def write_ico(path, images):
    """An .ico holding PNG-compressed images (Windows, Chrome and Firefox all read this)."""
    blobs = []
    for im in images:
        import io
        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
        blobs.append((im.width, im.height, buf.getvalue()))
    header = struct.pack("<HHH", 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    entries, data = b"", b""
    for w, h, blob in blobs:
        entries += struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, 1, 32, len(blob), offset + len(data))
        data += blob
    path.write_bytes(header + entries + data)


def favicons():
    IMG.mkdir(parents=True, exist_ok=True)
    write_ico(PUBLIC / "favicon.ico", [tab_icon(16), tab_icon(32), tab_icon(48)])
    tab_icon(32).save(IMG / "favicon-32.png", optimize=True)
    tile_icon(180, 0.62).save(IMG / "apple-touch-icon.png", optimize=True)
    tile_icon(192, 0.60).save(IMG / "icon-192.png", optimize=True)
    tile_icon(512, 0.60).save(IMG / "icon-512.png", optimize=True)
    # maskable: the mark stays inside the central 60% so any mask shape keeps it whole
    tile_icon(512, 0.46).save(IMG / "icon-maskable-512.png", optimize=True)
    manifest = {
        "name": "Baytak",
        "short_name": "Baytak",
        "description": "Building fees, made clear.",
        "start_url": "/",
        "display": "browser",
        "background_color": "#f4f8f7",
        "theme_color": "#00847c",
        "icons": [
            {"src": "/assets/img/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/assets/img/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/assets/img/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    (PUBLIC / "site.webmanifest").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("favicons done")


def screens():
    """Normalise real app screens to one shape (1170 x 2500) and save them small. Short ones are padded with their own background."""
    names = {
        "collect": "app-collection",
        "resident-receipt": "app-receipts",
        "new-receipt": "app-new-receipt",
        "summary-month": "app-summary",
        "new-receipt-confirm": "app-confirm",
    }
    for src_name, out_name in names.items():
        im = Image.open(SCREENS / f"{src_name}.png").convert("RGB")
        if im.height >= 2500:
            im = im.crop((0, 0, im.width, 2500))
        else:
            pad = Image.new("RGB", (im.width, 2500), im.getpixel((8, im.height - 8)))
            pad.paste(im, (0, 0))
            im = pad
        im = im.resize((640, round(2500 * 640 / 1170)), Image.LANCZOS)
        out = IMG / f"{out_name}.webp"
        im.save(out, "WEBP", quality=84, method=6)
        print(out.name, im.size, out.stat().st_size, "bytes")


def icons(pkg):
    sprite = PUBLIC / "assets" / "icons.svg"
    text = sprite.read_text(encoding="utf-8")
    added = []
    for name in ["apple-logo", "google-play-logo", "whatsapp-logo", "translate", "key", "device-mobile"]:
        if f'id="{name}"' in text:
            continue
        svg = (pkg / "assets" / "regular" / f"{name}.svg").read_text(encoding="utf-8")
        inner = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S).group(1).strip()
        body = text.rstrip()
        assert body.endswith("</svg>"), "unexpected icon sprite"
        text = body[: -len("</svg>")] + f'<symbol id="{name}" viewBox="0 0 256 256">{inner}</symbol>\n</svg>\n'
        added.append(name)
    sprite.write_text(text, encoding="utf-8", newline="\n")
    print("icons added:", added or "none")


def social():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("social image skipped: playwright is not installed")
        return
    def data_url(path):
        mime = mimetypes.guess_type(path.name)[0]
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{encoded}"

    fonts = PUBLIC / "assets" / "fonts"
    regular, medium, bold = (data_url(fonts / f"plex-{weight}.woff2") for weight in (400, 600, 700))
    logo = data_url(IMG / "baytak-logo.png")
    receipts = data_url(IMG / "app-receipts.webp")
    collection = data_url(IMG / "app-collection.webp")
    html = f"""<!doctype html><meta charset="utf-8"><style>
@font-face {{ font-family: P; src: url("{regular}"); font-weight: 400; }}
@font-face {{ font-family: P; src: url("{medium}"); font-weight: 600; }}
@font-face {{ font-family: P; src: url("{bold}"); font-weight: 700; }}
* {{ box-sizing: border-box; margin: 0; }}
body {{ width: 1200px; height: 630px; overflow: hidden; font-family: P, sans-serif; color: #0a2321;
  background: radial-gradient(900px 520px at 78% 40%, #cfe8e5 0%, #e4f3f1 38%, #f4f8f7 72%); position: relative; }}
.brand {{ position: absolute; left: 72px; top: 62px; display: flex; align-items: center; gap: 14px; font-weight: 700; font-size: 34px; color: #05403d; }}
.brand img {{ width: 56px; height: 56px; }}
h1 {{ position: absolute; left: 72px; top: 200px; width: 640px; font-size: 92px; line-height: 0.98; letter-spacing: -0.045em; font-weight: 700; }}
h1 span {{ color: #00847c; }}
p {{ position: absolute; left: 72px; top: 450px; width: 560px; font-size: 30px; line-height: 1.35; color: #3d5654; }}
.tag {{ position: absolute; left: 72px; bottom: 54px; font-size: 24px; font-weight: 600; color: #00706a; letter-spacing: 0.01em; }}
.phone {{ position: absolute; width: 300px; border-radius: 44px; background: #0b1b1a; padding: 10px;
  box-shadow: 0 40px 70px -24px rgba(5,64,61,.55), 0 4px 10px rgba(5,64,61,.18); }}
.phone img {{ display: block; width: 100%; border-radius: 35px; }}
.a {{ left: 790px; top: 78px; transform: rotate(5deg); }}
.b {{ left: 640px; top: 168px; transform: rotate(-6deg); width: 270px; z-index: 0; }}
.a {{ z-index: 1; }}
</style>
<div class="brand"><img src="{logo}" alt="">Baytak</div>
<h1>Building fees, <span>made clear.</span></h1>
<p>Residents see what they owe. Administrators track who has paid.</p>
<div class="tag">iPhone and Android</div>
<div class="phone b"><img src="{receipts}" alt=""></div>
<div class="phone a"><img src="{collection}" alt=""></div>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
        page.set_content(html)
        page.evaluate("document.fonts.ready")
        page.evaluate("Promise.all(Array.from(document.images, image => image.decode()))")
        page.screenshot(path=str(IMG / "og-baytak.jpg"), type="jpeg", quality=88)
        browser.close()
    print("og-baytak.jpg", (IMG / "og-baytak.jpg").stat().st_size, "bytes")


if __name__ == "__main__":
    favicons()
    screens()
    if len(sys.argv) > 1:
        icons(pathlib.Path(sys.argv[1]))
    social()
