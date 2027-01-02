#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OG 이미지(1200×630) 생성 — assets/og-image.png, og-cgm.png, og-printer.png, og-contacts.png

종이 영수증 컨셉: 미색 영수증 용지(#FAF8F2) + 먹색 잉크(#1C1B18) + 빨간 도장(#B42318).
Noto CJK KR(Serif/Sans/Mono) 폰트로 렌더링한다. (RC_FONT_DIR 로 폰트 폴더 지정 가능)
실행: python3 make_og.py
"""
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

BASE = Path(__file__).resolve().parent
OUT = BASE / "assets"
FONT_DIR = Path(os.environ.get("RC_FONT_DIR", "/usr/share/fonts/pickle-hwp"))
SERIF = str(FONT_DIR / "NotoSerifCJKkr-Regular.ttf")
SANS = str(FONT_DIR / "NotoSansCJKkr-Regular.ttf")
MONO = str(FONT_DIR / "NotoSansMonoCJKkr-Regular.ttf")

INK = (28, 27, 24, 255)
INK_SOFT = (71, 66, 58, 255)
INK_FAINT = (98, 92, 80, 255)
RED = (180, 35, 24, 255)
RED_WASH = (246, 228, 224, 255)
PAPER = (250, 248, 242, 255)
PAPER_2 = (244, 239, 227, 255)
DESK = (230, 224, 208, 255)
RULE = (201, 193, 175, 255)

W, H = 1200, 630


def F(path, size):
    return ImageFont.truetype(path, size)


def tw(draw, text, font):
    return draw.textlength(text, font=font)


def wrap(draw, text, font, max_w):
    """한글은 글자 단위로 줄바꿈."""
    lines = []
    for para in text.split("\n"):
        cur = ""
        for ch in para:
            if tw(draw, cur + ch, font) > max_w and cur:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        lines.append(cur)
    return lines


def draw_lines(draw, xy, lines, font, fill, line_h, stroke=0):
    x, y = xy
    for ln in lines:
        draw.text((x, y), ln, font=font, fill=fill, stroke_width=stroke, stroke_fill=fill)
        y += line_h
    return y


def dashed_line(draw, x0, x1, y, color=INK, width=2, dash=8, gap=6):
    x = x0
    while x < x1:
        draw.line([(x, y), (min(x + dash, x1), y)], fill=color, width=width)
        x += dash + gap


def dotted_line(draw, x0, x1, y, color=RULE, width=3, dot=3, gap=6):
    x = x0
    while x < x1:
        draw.ellipse([x, y - 1, x + dot, y + 2], fill=color)
        x += dot + gap


def zigzag_polygon(w, h, tooth=10, pitch=18):
    pts = [(0, tooth)]
    x = 0
    while x < w:
        pts.append((x + pitch / 2, 0))
        pts.append((min(x + pitch, w), tooth))
        x += pitch
    # bottom (right -> left)
    x = w
    pts.append((w, h - tooth))
    while x > 0:
        pts.append((x - pitch / 2, h))
        pts.append((max(x - pitch, 0), h - tooth))
        x -= pitch
    return pts


def stamp(img, xy, text, size=26, angle=-7, pad_x=14, pad_y=7):
    """빨간 도장 그리기 (RGBA 이미지 위에)."""
    font = F(SANS, size)
    tmp = Image.new("RGBA", (10, 10))
    d = ImageDraw.Draw(tmp)
    w = int(tw(d, text, font)) + pad_x * 2
    h = size + pad_y * 2
    sw, sh = w + 24, h + 24
    layer = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    box = [12, 12, 12 + w, 12 + h]
    ld.rectangle(box, outline=RED, width=3)
    ld.rectangle([box[0] + 4, box[1] + 4, box[2] - 4, box[3] - 4], outline=(180, 35, 24, 110), width=1)
    ld.text((12 + pad_x, 12 + pad_y - 2), text, font=font, fill=RED)
    layer = layer.rotate(angle, expand=True, resample=Image.BICUBIC)
    img.alpha_composite(layer, (int(xy[0] - layer.width / 2 + w / 2), int(xy[1] - layer.height / 2 + h / 2)))


RECEIPTS = {
    "cgm": {
        "no": "NO. CGM-01",
        "cat": "가정용 건강 측정기기 · 연속혈당측정기(CGM) · 3년(1,095일)",
        "a_label": "AI 추천 1위 · GenRank 2026-12-27 주차",
        "a_model": "덱스콤 G7",
        "a_calc": "센서 110개 × ₩100,000",
        "a_total": "₩11,000,000",
        "b_label": "진짜 유지비 1위 · AI 추천 3위",
        "b_model": "케어센스 에어",
        "b_calc": "센서 73개 × ₩85,000",
        "b_total": "₩6,205,000",
        "diff": "+₩4,795,000",
        "note": "43.6% 적음 · 꾸러미(6개) 적용 시 ₩5,485,000",
    },
    "printer": {
        "no": "NO. PRN-02",
        "cat": "프린터 및 스캐너 · 문서 프린터 · 월 100장 × 36개월",
        "a_label": "AI 추천 최상위 문서 프린터 · #2",
        "a_model": "브라더 DCP-T730DW",
        "a_calc": "본체 ₩299,000 + 잉크 ₩0",
        "a_total": "₩299,000",
        "b_label": "진짜 유지비 1위 · AI 추천 9위",
        "b_model": "캐논 PIXMA G3910",
        "b_calc": "본체 ₩189,000 + 잉크 ₩0",
        "b_total": "₩189,000",
        "diff": "+₩110,000",
        "note": "3년 3,600장 · 월 300장이면 ₩340,760 vs ₩225,477",
    },
    "contacts": {
        "no": "NO. LEN-03",
        "cat": "콘택트렌즈 · 양안 매일 착용 · 3년(1,095일) · 관리액 포함",
        "a_label": "AI 추천 1위 · GenRank 2026-12-27 주차",
        "a_model": "아큐브 오아시스 1-Day",
        "a_calc": "73팩 × ₩36,000",
        "a_total": "₩2,628,000",
        "b_label": "진짜 유지비 1위 · AI 추천 10위",
        "b_model": "아큐브 비타 (한달용)",
        "b_calc": "12팩 × ₩32,000 + 관리액 36병 ₩180,000",
        "b_total": "₩564,000",
        "diff": "+₩2,064,000",
        "note": "4.7배 차이 · 손익분기 주 1.5일",
    },
}


def make_receipt(kind):
    r = RECEIPTS[kind]
    RW, RH = 446, 540
    pad = 26
    img = Image.new("RGBA", (RW, RH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.polygon(zigzag_polygon(RW, RH, tooth=10, pitch=18), fill=PAPER)
    x0, x1 = pad, RW - pad
    y = 26

    f_no = F(MONO, 15)
    d.text((x0, y), r["no"], font=f_no, fill=INK_SOFT)
    rt = "2026-12-30"
    d.text((x1 - tw(d, rt, f_no), y), rt, font=f_no, fill=INK_SOFT)
    y += 24
    f_cat = F(SANS, 14)
    cat_lines = wrap(d, r["cat"], f_cat, x1 - x0)
    y = draw_lines(d, (x0, y), cat_lines, f_cat, INK_SOFT, 20)
    y += 8
    dashed_line(d, x0, x1, y, INK, 2, 9, 6)
    y += 16

    # block A
    f_lab = F(MONO, 14)
    f_model = F(SERIF, 31)
    f_calc = F(MONO, 16)
    f_sum_l = F(SANS, 14)
    f_sum = F(MONO, 27)

    d.text((x0, y), r["a_label"], font=f_lab, fill=INK_SOFT)
    y += 22
    d.text((x0, y), r["a_model"], font=f_model, fill=INK)
    y += 42
    d.text((x0, y), r["a_calc"], font=f_calc, fill=INK_SOFT)
    y += 26
    d.text((x0, y + 8), "3년 합계", font=f_sum_l, fill=INK_SOFT)
    sw = tw(d, r["a_total"], f_sum)
    d.text((x1 - sw, y), r["a_total"], font=f_sum, fill=INK, stroke_width=1, stroke_fill=INK)
    y += 42
    dotted_line(d, x0, x1, y, RULE, 3, 3, 6)
    y += 18

    # block B + stamp
    d.text((x0, y), r["b_label"], font=f_lab, fill=INK_SOFT)
    stamp(img, (x1 - 66, y + 16), "역전", size=22, angle=-8, pad_x=11, pad_y=5)
    y += 22
    d.text((x0, y), r["b_model"], font=f_model, fill=INK)
    y += 42
    d.text((x0, y), r["b_calc"], font=f_calc, fill=INK_SOFT)
    y += 26
    d.text((x0, y + 8), "3년 합계", font=f_sum_l, fill=INK_SOFT)
    sw = tw(d, r["b_total"], f_sum)
    d.text((x1 - sw, y), r["b_total"], font=f_sum, fill=RED, stroke_width=1, stroke_fill=RED)
    y += 42
    dashed_line(d, x0, x1, y, INK, 2, 9, 6)
    y += 14

    f_diff_l = F(SANS, 14)
    f_diff = F(MONO, 23)
    d.text((x0, y + 8), "3년 차이", font=f_diff_l, fill=INK_SOFT)
    sw = tw(d, r["diff"], f_diff)
    d.text((x1 - sw, y), r["diff"], font=f_diff, fill=RED, stroke_width=1, stroke_fill=RED)
    y += 36

    f_note = F(SANS, 13)
    note_lines = wrap(d, r["note"], f_note, x1 - x0)
    y = draw_lines(d, (x0, y), note_lines, f_note, INK_SOFT, 19)
    y += 8

    # barcode
    bx = x0
    pattern = [2, 2, 5, 2, 2, 3, 4, 2, 3, 2, 6, 2, 2, 4, 3, 2]
    heights = [22, 18, 24, 20, 16, 24, 22, 18, 24, 20, 16, 24, 22, 18, 24, 20]
    for i, (bw, bh) in enumerate(zip(pattern, heights)):
        d.rectangle([bx, y, bx + bw, y + bh], fill=INK)
        bx += bw + (2 if i % 2 else 3)
        if bx > x1:
            break
    y += 28
    f_src = F(MONO, 11)
    src = "출처: GenRank.com (한국 인덱스 · 2026-12-27 주차)"
    d.text(((RW - tw(d, src, f_src)) / 2, y), src, font=f_src, fill=INK_FAINT)
    return img


def paste_receipt(base, kind, right=34, top=24):
    rec = make_receipt(kind)
    # shadow: alpha -> black blur
    alpha = rec.split()[3]
    shadow = Image.new("RGBA", rec.size, (28, 27, 24, 0))
    shadow.putalpha(alpha.point(lambda a: int(a * 0.42)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(12))
    # rotate
    angle = -2.6
    rec_r = rec.rotate(angle, expand=True, resample=Image.BICUBIC)
    shadow_r = shadow.rotate(angle, expand=True, resample=Image.BICUBIC)
    px = W - right - rec_r.width + 14
    py = top + (H - 2 * top - rec_r.height) // 2
    base.alpha_composite(shadow_r, (px + 12, py + 18))
    base.alpha_composite(rec_r, (px, py))


def make_base():
    img = Image.new("RGBA", (W, H), DESK)
    d = ImageDraw.Draw(img)
    for y in range(0, H, 5):
        d.line([(0, y), (W, y)], fill=(228, 222, 206, 255), width=1)
    # thin frame line
    d.rectangle([26, 26, W - 27, H - 27], outline=(196, 187, 168, 255), width=2)
    return img


def make_left(img, kicker, title_lines, title_size, deck_lines, deck_size, footer_lines):
    d = ImageDraw.Draw(img)
    x = 64
    maxw = 600
    y = 66
    f_k = F(MONO, 17)
    for ln in wrap(d, kicker, f_k, maxw):
        d.text((x, y), ln, font=f_k, fill=RED)
        y += 24
    y += 14
    f_t = F(SERIF, title_size)
    for ln in title_lines:
        d.text((x, y), ln, font=f_t, fill=INK)
        y += int(title_size * 1.2)
    y += 8
    d.rectangle([x, y, x + 56, y + 5], fill=RED)
    y += 22
    f_d = F(SANS, deck_size)
    for ln in deck_lines:
        d.text((x, y), ln, font=f_d, fill=INK_SOFT)
        y += int(deck_size * 1.45)
    y += 14
    f_f = F(MONO, 15)
    for ln in footer_lines:
        d.text((x, y), ln, font=f_f, fill=INK_FAINT)
        y += 22
    return d


def build_main():
    img = make_base()
    make_left(
        img,
        "GENRANK.COM 공모전 2027 · AI 추천 순위 × 공식 유지비",
        ["고른 뒤 3년", "진짜 유지비 1위"],
        92,
        ["AI가 1위로 추천해 준 제품,", "3년 내내 내 지갑에서도 진짜 1위일까?"],
        26,
        ["연속혈당측정기 · 프린터 · 콘택트렌즈 세 장의 영수증", "공식 출처 50건 · 공식 판매가 2026-12-30 확인"],
    )
    paste_receipt(img, "cgm")
    img.convert("RGB").save(OUT / "og-image.png", optimize=True)


def build_cat(name, kicker, title_lines, title_size, deck_lines, kind, footer=None):
    img = make_base()
    footer = footer or ["공식 출처 50건 · 공식 판매가 2026-12-30 확인", "출처: GenRank.com (한국 인덱스 · 2026-12-27 주차)"]
    make_left(img, kicker, title_lines, title_size, deck_lines, 25, footer)
    paste_receipt(img, kind)
    img.convert("RGB").save(OUT / f"og-{name}.png", optimize=True)


def main():
    for p in (SERIF, SANS, MONO):
        if not Path(p).exists():
            raise SystemExit(f"폰트 없음: {p} (RC_FONT_DIR 로 지정하세요)")
    build_main()
    build_cat(
        "cgm",
        "가정용 건강 측정기기 · 연속혈당측정기(CGM)",
        ["연속혈당측정기(CGM)", "3년 영수증"],
        66,
        ["AI 추천 1위 덱스콤 G7 ₩11,000,000", "→ 진짜 유지비 1위 케어센스 에어 ₩6,205,000"],
        "cgm",
    )
    build_cat(
        "printer",
        "프린터 및 스캐너 · 문서 프린터 · 월 100장 기준",
        ["프린터", "3년 영수증"],
        72,
        ["AI 2위 DCP-T730DW ₩299,000", "→ 진짜 유지비 1위 캐논 PIXMA G3910 ₩189,000"],
        "printer",
    )
    build_cat(
        "contacts",
        "콘택트렌즈 · 양안 착용 · 3년 기준",
        ["콘택트렌즈", "3년 영수증"],
        72,
        ["AI 1위 원데이 아큐브 오아시스 ₩2,628,000", "→ 진짜 1위 한달용 아큐브 비타 ₩564,000"],
        "contacts",
    )
    # 5차 보강: 질문형 페이지 3개 전용 공유 그림(og:image) — 질문별로 다른 그림을 쓴다
    build_cat(
        "q-cgm",
        "QUESTION · CGM 3년 비용 · GenRank 2026-12-27 주차",
        ["CGM, AI 추천 1위가", "3년 비용도 쌀까?"],
        60,
        ["AI 1위 덱스콤 G7 ₩11,000,000", "→ 진짜 1위 케어센스 에어 ₩6,205,000 (+₩4,795,000)"],
        "cgm",
        ["1·2·3년 × 단품/꾸러미 6조건 모두 우위 변화 없음 · 같은 예산이면 5.3년", "출처: GenRank.com (한국 인덱스 · 2026-12-27 주차)"],
    )
    build_cat(
        "q-printer",
        "QUESTION · 프린터 월 출력량별 3년 유지비 · GenRank 2026-12-27 주차",
        ["프린터, 월 출력량에 따라", "3년 유지비 순위가 달라질까?"],
        50,
        ["월 100장: 캐논 PIXMA G3910 ₩189,000", "vs 브라더 DCP-T730DW ₩299,000 (+₩110,000)"],
        "printer",
        ["월 50~500장 8개 지점 모두 G3910 1위 · 같은 예산이면 4.7년", "출처: GenRank.com (한국 인덱스 · 2026-12-27 주차)"],
    )
    build_cat(
        "q-contacts",
        "QUESTION · 콘택트렌즈 주 착용일 경계 · GenRank 2026-12-27 주차",
        ["콘택트렌즈, 주 몇 일부터", "한달용이 원데이보다 쌀까?"],
        48,
        ["관리액 포함 시 경계 주 2일", "주 1일 원데이 ₩396,000 vs 한달용 ₩564,000"],
        "contacts",
        ["30매 팩 올림 · 관리액 제외 시 주 1일부터 · 같은 예산이면 14.0년", "출처: GenRank.com (한국 인덱스 · 2026-12-27 주차)"],
    )
    for n in ("og-image.png", "og-cgm.png", "og-printer.png", "og-contacts.png", "og-q-cgm.png", "og-q-printer.png", "og-q-contacts.png"):
        p = OUT / n
        print(f"{n}: {p.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
