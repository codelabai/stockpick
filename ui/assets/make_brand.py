"""브랜드 자산 생성: STOCKPICK Morning 심볼(해돋이 + 상승 차트) — mark.svg · favicon.png · apple-touch-icon.png"""
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FF7A45"/><stop offset="1" stop-color="#FF4D2E"/></linearGradient></defs>
<rect width="64" height="64" rx="16" fill="url(#g)"/>
<path d="M14 40a18 18 0 0 1 36 0z" fill="#FFF4E6"/>
<g stroke="#FFF4E6" stroke-width="3" stroke-linecap="round"><path d="M32 13v5M17.5 19l3.5 3.5M46.5 19 43 22.5M11 31h5M48 31h5"/></g>
<path d="M12 48h40" stroke="#FFF4E6" stroke-width="3.2" stroke-linecap="round"/>
<path d="M20 40l7-6 6 4 11-10" fill="none" stroke="#FF4D2E" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/>
<circle cx="44" cy="28" r="2.6" fill="#FF4D2E"/>
</svg>"""


def png(size: int, path: Path) -> None:
    s = 4
    W = size * s
    im = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for y in range(W):  # 대각선 그라디언트 근사
        t = y / W
        c = (255, int(122 - 45 * t), int(69 - 23 * t), 255)
        d.line([(0, y), (W, y)], fill=c)
    mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, W - 1], radius=int(W * 0.25), fill=255)
    im.putalpha(mask)
    d = ImageDraw.Draw(im)
    k = W / 64
    cream = (255, 244, 230, 255)
    d.pieslice([14 * k, 22 * k, 50 * k, 58 * k], 180, 360, fill=cream)
    for x1, y1, x2, y2 in ((32, 13, 32, 18), (17.5, 19, 21, 22.5), (46.5, 19, 43, 22.5), (11, 31, 16, 31), (48, 31, 53, 31)):
        d.line([x1 * k, y1 * k, x2 * k, y2 * k], fill=cream, width=int(3 * k))
    d.line([12 * k, 48 * k, 52 * k, 48 * k], fill=cream, width=int(3.2 * k))
    d.line([(20 * k, 40 * k), (27 * k, 34 * k), (33 * k, 38 * k), (44 * k, 28 * k)], fill=(255, 77, 46, 255), width=int(3.4 * k), joint="curve")
    im.resize((size, size), Image.LANCZOS).save(path)


if __name__ == "__main__":
    (HERE / "mark.svg").write_text(SVG, encoding="utf-8")
    png(64, HERE / "favicon.png")
    png(180, HERE / "apple-touch-icon.png")
    print("ok")
