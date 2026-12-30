#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「고른 뒤 3년: 진짜 유지비 1위」 정적 사이트 빌드 스크립트.

data/ 안의 스냅샷(GenRank API v2 응답 + 2026-12-30 공식 판매가 조사 결과)을 읽어
index.html / cgm/ / printer/ / contacts/ / method/ / sitemap.xml / robots.txt 를 만든다.

GenRank 순위 갱신은 fetch_genrank.py가 GenRank.com API v2를 직접 호출해
data/rank_*.json · data/hist_*.json · data/categories_ko.json을 다시 쓰는 방식이다.
API 키는 환경변수 GENRANK_API_KEY에서만 읽고 저장소·화면에는 남기지 않는다.

실행:  python3 build.py            data/ 스냅샷으로 오프라인 빌드
       python3 build.py --refresh  fetch_genrank.py로 GenRank API v2를 먼저 갱신하고 빌드
       (주간 자동 갱신 템플릿: ci/refresh-data.yml — .github/workflows/refresh-data.yml에 두면 매주 월요일 06:00 KST 실행)
"""
import html
import json
import math
import os
import re
import string
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
ASSETS = BASE / "assets"

SITE_URL = "https://yongj7.github.io/real-cost-3Y/"
GENRANK_BASE = "https://www.genrank.com/ko-kr"
GENRANK_CAT = GENRANK_BASE + "/c/"
GENRANK_ENTITY = GENRANK_BASE + "/e/"
COLLECTED = "2026-12-30"
SITE_NAME = "고른 뒤 3년: 진짜 유지비 1위"

CAT_KEYS = ["products-health-monitors", "products-electronics-printers", "products-health-contacts"]

KIND_KO = {
    "official_retailer": "공식 판매처",
    "official_mall": "공식몰",
    "manufacturer": "제조사",
    "manufacturer_official": "제조사 공식",
    "official_store": "공식 스토어",
    "official_reseller": "공식 판매점",
    "government": "정부 고시",
    "optician_public_price": "안경원 공개가",
    "retailer": "판매점",
    "price_comparison": "가격비교",
}
COLOR_KO = {"black": "검정", "cyan": "청색", "magenta": "자홍", "yellow": "황색"}


# ==========================================================================
# 0. 유틸리티
# ==========================================================================
def esc(s):
    return html.escape(str(s), quote=True)


def n_fmt(n):
    return f"{int(round(n)):,}"


def krw(n):
    return "\u20a9" + n_fmt(n)


def krw_text(s):
    return "\u20a9" + s


def dec_fmt(x, d=1):
    return f"{x:,.{d}f}"


def trim_num(x):
    v = round(float(x), 1)
    if abs(v - round(v)) < 1e-9:
        return n_fmt(v)
    return f"{v:,.1f}"


def round_half_up(x):
    return int(math.floor(x + 0.5))


def parse_pack_size(item):
    mm = re.search(r"(\d+)\s*개", item or "")
    return int(mm.group(1)) if mm else 1


def load_json(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


DS = load_json("tco_verified_sources.json")
CALC = load_json("tco_calc_results.json")
SOURCES = DS["sources"]
CATS = {c["key"]: c for c in DS["categories"]}
RANKS = {k: load_json(f"rank_{k}.json") for k in CAT_KEYS}
HIST = {k: load_json(f"hist_{k}.json") for k in CAT_KEYS}
_WEEKS = sorted({str(RANKS[k].get("week_start")) for k in CAT_KEYS if RANKS[k].get("week_start")})
WEEK = _WEEKS[-1] if _WEEKS else "2026-12-27"  # data/rank_*.json의 최신 측정 주차를 따른다


def _apply_current_rankings():
    """data/rank_*.json(최신 주차)의 순위·점수·id·slug를 모델 genrank에 반영한다(주간 갱신용)."""
    for key in CAT_KEYS:
        by_name = {r.get("name"): r for r in RANKS[key].get("rankings", [])}
        for m in CATS[key]["models"]:
            g = m["genrank"]
            cur = by_name.get(g["name"])
            if cur:
                g["rank"] = cur["rank"]
                g["score"] = cur["score"]
                g["id"] = cur.get("id", g.get("id"))
                g["slug"] = cur.get("slug", g.get("slug"))


_apply_current_rankings()

CGM_CAT = CATS["products-health-monitors"]
PRINTER_CAT = CATS["products-electronics-printers"]
CONTACTS_CAT = CATS["products-health-contacts"]

CGM_MODELS = CGM_CAT["models"]
PRINTER_ALL = PRINTER_CAT["models"]
PRINTER_DOC = [m for m in PRINTER_ALL if m.get("scenario") == "document"]
PRINTER_PHOTO = next(m for m in PRINTER_ALL if m.get("scenario") == "photo")
CONTACT_MODELS = CONTACTS_CAT["models"]
SOLUTION = DS["supplies"][0]
INS = DS["insurance_reference"]


def rank_entry(cat_key, name):
    for r in RANKS[cat_key]["rankings"]:
        if r["name"] == name:
            return r
    return None


def cat_total(cat_key):
    return RANKS[cat_key]["total"]


def cat_n_models(cat_key):
    return len([m for m in CATS[cat_key]["models"]])


def host_of(url):
    mm = re.match(r"https?://([^/]+)", url)
    return mm.group(1).removeprefix("www.") if mm else url


def move_text(cur, prev):
    if prev is None:
        return "전주 순위 없음(신규)"
    if prev == cur:
        return f"전주와 동일 ({cur}위)"
    if prev > cur:
        return f"전주 {prev}위 \u2192 {cur}위 (\u25b2{prev - cur})"
    return f"전주 {prev}위 \u2192 {cur}위 (\u25bc{cur - prev})"


# ==========================================================================
# 1. 계산 (assets/site.js 와 같은 식 — 기본값 정적 렌더링용)
# ==========================================================================
def cgm_calc(m, years=3, bundle=False):
    days = years * 365
    sensors = math.ceil(days / m["wear_days"] - 1e-9)
    single = m["price"]["price_krw"]
    cost_single = sensors * single
    bulks = [
        {
            "packSize": parse_pack_size(b["item"]),
            "price": b["price_krw"],
            "unit": b["unit_price_krw"],
            "item": b["item"],
        }
        for b in m.get("bulk_options", [])
    ]
    best = None
    if bulks:
        best = sorted(bulks, key=lambda b: (b["unit"], -b["packSize"]))[0]
    cost = cost_single
    pack = None
    if bundle and best:
        full = sensors // best["packSize"]
        rest = sensors % best["packSize"]
        cost = full * best["price"] + rest * single
        pack = {"best": best, "full": full, "rest": rest}
    return {
        "days": days,
        "sensors": sensors,
        "single": single,
        "costSingle": cost_single,
        "cost": cost,
        "pack": pack,
    }


def cgm_formula(m, r, bundle):
    base = f"\u2308{n_fmt(r['days'])}일 \u00f7 {m['wear_days']}일\u2309 = {r['sensors']}개"
    if bundle and r["pack"] and r["cost"] != r["costSingle"]:
        p = r["pack"]
        if p["rest"] == 0:
            s = f"{base} \u2192 {p['best']['packSize']}개 꾸러미 {p['full']}팩 \u00d7 {krw(p['best']['price'])} = {krw(r['cost'])}"
        else:
            s = (
                f"{base} \u2192 {p['best']['packSize']}개 꾸러미 {p['full']}팩({krw(p['best']['price'])})"
                f" + 단품 {p['rest']}개 \u00d7 {krw(r['single'])} = {krw(r['cost'])}"
            )
    elif bundle and r["pack"]:
        s = f"{base} \u00d7 {krw(r['single'])} = {krw(r['cost'])} (꾸러미 단가가 단품과 같아 동일)"
    else:
        s = f"{base} \u00d7 {krw(r['single'])} = {krw(r['cost'])}"
    if cgm_unverified(m):
        s += " \u00b7 보정 비용 별도·미확인(미포함)"
    return s


def cgm_texts(m, r, bundle):
    qty = f"센서 {m['wear_days']}일 \u00b7 {r['sensors']}개"
    if bundle and r["pack"] and r["cost"] != r["costSingle"]:
        p = r["pack"]
        unit = f"꾸러미 {p['best']['packSize']}개 {p['full']}팩" + (f" + 단품 {p['rest']}개" if p["rest"] else "") + f" ({krw(r['cost'])})"
    elif bundle and r["pack"]:
        unit = f"꾸러미 단가 동일 \u00b7 {r['sensors']}개 \u00d7 {krw(r['single'])}"
    else:
        unit = f"{r['sensors']}개 \u00d7 {krw(r['single'])}"
    return qty, unit


def cgm_unverified(m):
    cr = m.get("calibration_requirement")
    return bool(cr and cr.get("required") and cr.get("calibration_supplies_3y_cost_krw") is None)


def cgm_rank(rows):
    # rows: list of (m, r)
    return sorted(rows, key=lambda x: (x[1]["cost"], 1 if cgm_unverified(x[0]) else 0, x[0]["genrank"]["rank"]))


def cgm_verdict(years=3, bundle=False):
    rows = cgm_rank([(m, cgm_calc(m, years, bundle)) for m in CGM_MODELS])
    winner_m, winner_r = rows[0]
    ai_idx = next(i for i, (m, _) in enumerate(rows) if m["genrank"]["rank"] == 1)
    ai_m, ai_r = rows[ai_idx]
    cond = f"{years}년 \u00b7 꾸러미 {'적용' if bundle else '미적용'}"
    h = f"지금 조건({cond}): 진짜 유지비 1위는 <b>{esc(winner_m['display_name_ko'])} {krw(winner_r['cost'])}</b>. "
    if ai_idx == 0:
        h += f"AI 추천 1위 <b>{esc(ai_m['display_name_ko'])}</b>가 그대로 1위입니다."
    else:
        h += (
            f"AI 추천 1위 <b>{esc(ai_m['display_name_ko'])}</b>은 {ai_idx + 1}위({krw(ai_r['cost'])})로 "
            f'<span class="v-red">{krw(ai_r["cost"] - winner_r["cost"])} 더 듭니다</span>.'
        )
    if cgm_unverified(winner_m):
        h += " 1위 금액에는 별도·미확인 비용이 있어 실제 지출은 더 큽니다."
    return h


def printer_kind(m):
    if m.get("scenario") == "photo":
        return "photo"
    if "inks" in m:
        return "inkjet"
    return "laser"


def printer_calc(m, monthly=100, deduct=True):
    total = monthly * 36
    body = m["body_price"]["price_krw"]
    kind = printer_kind(m)
    if kind == "photo":
        cons = m["consumable"]
        sets = math.ceil(total / cons["yield_prints"] - 1e-9)
        cons_cost = sets * cons["price_krw"]
        return {
            "total": total, "sets": sets, "inkCost": cons_cost,
            "cost": body + cons_cost, "perPrint": cons["price_krw"] / cons["yield_prints"],
        }
    if kind == "inkjet":
        inc = m["included_ink_pages"]
        raw = 0.0
        parts = []
        for ink in m["inks"]:
            covered = 0
            if deduct:
                covered = inc["black"] if ink["color"] == "black" else inc["color_per_color"]
            need = max(0, total - covered)
            cost = need / ink["yield_pages"] * ink["price_krw"]
            raw += cost
            parts.append({"ink": ink, "need": need, "cost": cost})
        ink_cost = round_half_up(raw)
        return {"total": total, "inkCost": ink_cost, "raw": raw, "cost": body + ink_cost, "parts": parts}
    inc_toner = m["included_toner"]["pages"] if deduct else 0
    need = max(0, total - inc_toner)
    cons = m["consumable"]
    raw = need / cons["yield_pages"] * cons["price_krw"]
    ink_cost = round_half_up(raw)
    alt = cons["alternative"]
    alt_raw = need / alt["yield_pages"] * alt["price_krw"]
    return {
        "total": total,
        "inkCost": ink_cost,
        "raw": raw,
        "cost": body + ink_cost,
        "needToner": need,
        "incToner": inc_toner,
        "altCost": round_half_up(body + alt_raw),
    }


def printer_texts(m, r):
    word = "잉크" if printer_kind(m) == "inkjet" else "토너"
    qty = f"본체 {krw(m['body_price']['price_krw'])} + {word} {krw(r['inkCost'])}"
    unit = f"3년 {n_fmt(r['total'])}장 \u00b7 장당 {krw_text(dec_fmt(r['cost'] / r['total'], 1))}"
    return qty, unit


def printer_formula(m, r, deduct=True, monthly=100):
    if printer_kind(m) == "inkjet":
        segs = []
        for p in r["parts"]:
            if p["need"] > 0:
                ink = p["ink"]
                segs.append(
                    f"{COLOR_KO[ink['color']]} {n_fmt(p['need'])}매 \u00f7 {n_fmt(ink['yield_pages'])}매"
                    f" \u00d7 {krw(ink['price_krw'])} = {krw_text(dec_fmt(p['cost'], 1))}"
                )
        head = f"3년 {n_fmt(r['total'])}장(월 {n_fmt(monthly)}장 \u00d7 36개월)" + (" \u2212 동봉 잉크" if deduct else " \u00b7 동봉 잉크 미차감")
        body = " + ".join(segs) if segs else "추가 잉크 없음(동봉 잉크로 충당)"
        return f"{head}: {body} \u2192 잉크비 {krw(r['inkCost'])} + 본체 {krw(m['body_price']['price_krw'])} = {krw(r['cost'])}"
    cons = m["consumable"]
    return (
        f"3년 {n_fmt(r['total'])}장 \u2212 동봉 토너 {n_fmt(r['incToner'])}매 = {n_fmt(r['needToner'])}매"
        f" \u00f7 {n_fmt(cons['yield_pages'])}매 \u00d7 {krw(cons['price_krw'])} = {krw(r['inkCost'])}"
        f" + 본체 {krw(m['body_price']['price_krw'])} = {krw(r['cost'])}"
    )


def printer_rank(rows, monthly=100, deduct=True):
    rows = sorted(rows, key=lambda x: (x[1]["cost"], x[0]["genrank"]["rank"]))
    return rows


def printer_verdict(monthly=100, deduct=True):
    rows = printer_rank([(m, printer_calc(m, monthly, deduct)) for m in PRINTER_DOC])
    winner_m, winner_r = rows[0]
    ai_m, ai_r = sorted(rows, key=lambda x: x[0]["genrank"]["rank"])[0]
    ai_idx = rows.index((ai_m, ai_r))
    cond = f"월 {n_fmt(monthly)}장 \u00b7 동봉 잉크 {'차감' if deduct else '미차감'}"
    h = f"지금 조건({cond}): 진짜 유지비 1위는 <b>{esc(winner_m['display_name_ko'])} {krw(winner_r['cost'])}</b>. "
    if ai_idx == 0:
        h += f"AI 추천 최상위 문서 프린터 <b>{esc(ai_m['display_name_ko'])}</b>가 그대로 1위입니다."
    else:
        h += (
            f"AI 추천 최상위 문서 프린터 <b>{esc(ai_m['display_name_ko'])}(AI #{ai_m['genrank']['rank']})</b>은 "
            f"{ai_idx + 1}위({krw(ai_r['cost'])})로 <span class=\"v-red\">{krw(ai_r['cost'] - winner_r['cost'])} 더 듭니다</span>. "
            f"AI 추천 #{winner_m['genrank']['rank']} 모델이 1위입니다."
        )
    return h


def lens_calc(m, w=7, years=3, sol_on=True, bulk90_on=False):
    days = years * 365
    months = years * 12
    if m["replacement"] == "daily":
        worn = days * w / 7.0
        lenses = worn * 2
        pack_size = m["pack"]["lenses_per_pack"]
        price = m["price"]["price_krw"]
        used_bulk = False
        bulk = m.get("bulk_option")
        if bulk90_on and bulk:
            pack_size = bulk["lenses_per_pack"]
            price = bulk["price_krw"]
            used_bulk = True
        packs = math.ceil(lenses / pack_size - 1e-9)
        lens_cost = packs * price
        return {
            "days": days, "months": months, "wornDays": worn, "lenses": lenses,
            "packs": packs, "packSize": pack_size, "price": price, "usedBulk": used_bulk,
            "lensCost": lens_cost, "solCost": 0, "bottles": months, "cost": lens_cost,
        }
    pairs = months * 2
    packs = math.ceil(pairs / m["pack"]["lenses_per_pack"] - 1e-9)
    lens_cost = packs * m["price"]["price_krw"]
    sol_cost = months * SOLUTION["price_krw"] if sol_on else 0
    return {
        "days": days, "months": months, "wornDays": days, "lenses": pairs,
        "packs": packs, "packSize": m["pack"]["lenses_per_pack"], "price": m["price"]["price_krw"],
        "usedBulk": False, "lensCost": lens_cost, "solCost": sol_cost, "bottles": months,
        "cost": lens_cost + sol_cost,
    }


def lens_texts(m, r, sol_on):
    if m["replacement"] == "daily":
        qty = f"착용 {trim_num(r['wornDays'])}일 \u00d7 양안 2개 = {trim_num(r['lenses'])}개"
        unit = f"{r['packs']}팩" + ("(90P)" if r["usedBulk"] else "") + f" \u00d7 {krw(r['price'])}"
        return qty, unit
    unit = f"{r['packs']}팩 \u00d7 {krw(r['price'])}" + (f" + 관리액 {r['bottles']}병 {krw(r['solCost'])}" if sol_on else " \u00b7 관리액 제외")
    return f"{r['months']}개월 \u00b7 양안 {r['lenses']}개", unit


def lens_formula(m, r, sol_on):
    if m["replacement"] == "daily":
        return (
            f"착용 {trim_num(r['wornDays'])}일 \u00d7 양안 2개 = {trim_num(r['lenses'])}개"
            f" \u00f7 {r['packSize']}매 \u2192 {r['packs']}팩 \u00d7 {krw(r['price'])} = {krw(r['cost'])}"
        )
    s = (
        f"{r['months']}개월 \u00d7 양안 2개 = {r['lenses']}개 \u00f7 {r['packSize']}매"
        f" \u2192 {r['packs']}팩 \u00d7 {krw(r['price'])} = {krw(r['lensCost'])}"
    )
    if sol_on:
        s += f" + 관리액 {r['bottles']}병 \u00d7 {krw(SOLUTION['price_krw'])} = {krw(r['solCost'])}"
    else:
        s += " (관리액 미포함)"
    s += f" = {krw(r['cost'])}"
    return s


LENS_SHORT = {
    "ACUVUE OASYS 1-Day with HydraLuxe": "아큐브 오아시스 1-Day",
    "쿠퍼비전 바이오피니티": "쿠퍼비전 바이오피니티",
    "알콘 데일리스 토탈원": "알콘 데일리스 토탈원",
    "바슈롬 울트라 한달용": "바슈롬 울트라 한달용",
    "아큐브 비타": "아큐브 비타",
}


def lens_short(m):
    return LENS_SHORT.get(m["genrank"]["name"], m["display_name_ko"].split(" (")[0])


def lens_rank(rows):
    return sorted(rows, key=lambda x: (x[1]["cost"], x[0]["genrank"]["rank"]))


def w_text(x):
    v = round(x + 1e-9, 2)
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.2f}".rstrip("0").rstrip(".")


def lens_breakeven(rows, w, years, sol_on):
    """returns (be_main, be_sub, w_star)"""
    oasys = next((m for m in CONTACT_MODELS if m["genrank"]["rank"] == 1), None)
    monthly = [(m, r) for m, r in rows if m["replacement"] == "monthly"]
    best_m, best_r = min(monthly, key=lambda x: x[1]["cost"])
    full = lens_calc(oasys, 7, years, sol_on, False)
    oas_r = lens_calc(oasys, w, years, sol_on, False)
    w_star = best_r["cost"] / full["cost"] * 7
    if best_r["cost"] >= full["cost"]:
        be_main = f"주 7일을 모두 착용해도 AI 1위 원데이({lens_short(oasys)})가 더 저렴합니다 — 손익분기 역전은 없습니다."
    elif w_star <= 1 + 1e-9:
        be_main = f"주 1일만 착용해도 한달용이 더 저렴합니다 (손익분기 주 {w_text(w_star)}일)."
    else:
        w_ceil = min(7, math.ceil(w_star - 1e-9))
        be_main = f"주 {w_ceil}일 이상 착용하면 AI 1위 원데이보다 한달용이 더 저렴합니다 (손익분기 주 {w_text(w_star)}일)."
    if best_r["cost"] < oas_r["cost"]:
        be_sub = (
            f"지금은 주 {w}일 착용 \u2014 최저가 한달용 {lens_short(best_m)}({krw(best_r['cost'])})이 "
            f"AI 1위 원데이 {lens_short(oasys)}({krw(oas_r['cost'])})보다 {krw(oas_r['cost'] - best_r['cost'])} 저렴합니다."
        )
    else:
        be_sub = (
            f"지금은 주 {w}일 착용 \u2014 AI 1위 원데이 {lens_short(oasys)}({krw(oas_r['cost'])})가 "
            f"최저가 한달용 {lens_short(best_m)}({krw(best_r['cost'])})보다 {krw(best_r['cost'] - oas_r['cost'])} 저렴합니다 (역전 전)."
        )
    return be_main, be_sub, w_star


def lens_verdict(w=7, years=3, sol_on=True, bulk90_on=False):
    rows = lens_rank([(m, lens_calc(m, w, years, sol_on, bulk90_on)) for m in CONTACT_MODELS])
    winner_m, winner_r = rows[0]
    oasys_idx = next(i for i, (m, _) in enumerate(rows) if m["genrank"]["rank"] == 1)
    oas_m, oas_r = rows[oasys_idx]
    cond = f"주 {w}일 \u00b7 {years}년 \u00b7 관리액 {'포함' if sol_on else '제외'}" + (" \u00b7 토탈원 90P" if bulk90_on else "")
    h = f"지금 조건({cond}): 진짜 유지비 1위는 <b>{esc(lens_short(winner_m))} {krw(winner_r['cost'])}</b>. "
    if oasys_idx == 0:
        h += f"AI 추천 1위 <b>{esc(lens_short(oas_m))}</b>가 그대로 1위입니다."
    else:
        h += (
            f"AI 추천 1위 <b>{esc(lens_short(oas_m))}</b>는 {oasys_idx + 1}위({krw(oas_r['cost'])})로 "
            f'<span class="v-red">{krw(oas_r["cost"] - winner_r["cost"])} 더 듭니다</span>.'
        )
    return h


# ==========================================================================
# 2. 공통 조각 (스파크라인 · 출처 링크 · 헤더/푸터 · head)
# ==========================================================================
def sparkline(cat_key, model_name):
    h = HIST[cat_key]
    weeks = [w["week_start"] for w in h["weeks"]]
    ent = next((e for e in h["entities"] if e["name"] == model_name), None)
    if not ent:
        return {"svg": "", "cap": "", "first": None, "last": None, "n": 0}
    pts = {p["week_start"]: p for p in h["points"] if p["entity_id"] == ent["id"]}
    ranks = [pts[w]["rank"] if w in pts else None for w in weeks]
    avail = [(i, r) for i, r in enumerate(ranks) if r is not None]
    if not avail:
        return {"svg": "", "cap": "", "first": None, "last": None, "n": 0}
    max_rank = max(r for _, r in avail)
    n = len(weeks)
    span = max(1, n - 1)

    def xpos(i):
        return 4 + (124.0 * i / span)

    def ypos(r):
        if max_rank <= 1:
            return 17.0
        return 4.0 + 24.0 * (r - 1) / (max_rank - 1)

    polylines = []
    seg = []
    for i, r in enumerate(ranks):
        if r is None:
            if len(seg) >= 2:
                polylines.append(seg)
            seg = []
        else:
            seg.append((xpos(i), ypos(r)))
    if len(seg) >= 2:
        polylines.append(seg)
    first_i, first_r = avail[0]
    last_i, last_r = avail[-1]
    first = f"{first_r}위"
    last = f"{last_r}위"
    label = f"최근 {n}주 GenRank 순위: {first} \u2192 {last}"
    parts = [
        f'<svg class="spark-svg" viewBox="0 0 132 34" width="132" height="34" role="img" aria-label="{esc(label)}">',
        f"<title>{esc(label)}</title>",
        '<line x1="0" y1="31" x2="132" y2="31" stroke="#C9C1AF" stroke-width="1"/>',
    ]
    for seg in polylines:
        pstr = " ".join(f"{x:.1f},{y:.1f}" for x, y in seg)
        parts.append(f'<polyline points="{pstr}" fill="none" stroke="#1C1B18" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>')
    if len(avail) > 1:
        parts.append(f'<circle cx="{xpos(first_i):.1f}" cy="{ypos(first_r):.1f}" r="2" fill="#1C1B18"/>')
    parts.append(f'<circle cx="{xpos(last_i):.1f}" cy="{ypos(last_r):.1f}" r="3" fill="#B42318"/>')
    parts.append("</svg>")
    cap = f"최근 {n}주 {first} \u2192 {last}" if n == 10 else f"최근 {n}주 {first} \u2192 {last}"
    return {"svg": "".join(parts), "cap": cap, "first": first_r, "last": last_r, "n": n}


def src_list_html(sids, root):
    out = []
    for sid in sids:
        s = SOURCES[sid]
        out.append(
            f'<li><a href="{esc(s["url"])}" target="_blank" rel="noopener noreferrer">{esc(s["label"])}</a>'
            f'<span class="src-kind">{esc(KIND_KO.get(s["kind"], s["kind"]))} \u00b7 {esc(s["verified_date"])} 확인</span>'
            f'<a class="ev-link" href="{root}method/#s-{sid}">출처 목록</a>'
            f'<span class="ev">{esc(s["evidence"])}</span></li>'
        )
    return '<ul class="src-list">' + "".join(out) + "</ul>"


def uniq(seq):
    seen = set()
    out = []
    for x in seq:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def cgm_source_ids(m):
    ids = [m.get("wear_days_source"), m["transmitter"].get("source")]
    ids += m["transmitter"].get("extra_sources", [])
    ids += [m["price"]["source"]] + m["price"].get("extra_sources", [])
    for b in m.get("bulk_options", []):
        ids.append(b["source"])
    return uniq(ids)


def printer_source_ids(m):
    ids = [m["body_price"]["source"]] + m["body_price"].get("extra_sources", [])
    if "included_ink_pages" in m:
        ids += [m["included_ink_pages"]["source"]] + m["included_ink_pages"].get("extra_sources", [])
    for ink in m.get("inks", []):
        ids.append(ink["source"])
    if "ink_set_option" in m:
        ids.append(m["ink_set_option"]["source"])
    if "consumable" in m:
        ids += [m["consumable"]["source"]] + m["consumable"].get("extra_sources", [])
        if m["consumable"].get("alternative"):
            ids.append(m["consumable"]["alternative"]["source"])
    if "included_toner" in m:
        ids.append(m["included_toner"]["source"])
    return uniq(ids)


def contact_source_ids(m):
    ids = [m["price"]["source"]]
    if m.get("bulk_option"):
        ids.append(m["bulk_option"]["source"])
    if m["replacement"] == "monthly":
        ids.append(SOLUTION["source"])
    return uniq(ids)


def page_head(page, title, desc, canonical_path, og_image, og_alt, root, ld, extra_head=""):
    canonical = SITE_URL + canonical_path
    og_url = SITE_URL + "assets/" + og_image
    ld_s = json.dumps(ld, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{esc(SITE_NAME)}">
<meta property="og:locale" content="ko_KR">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:image" content="{esc(og_url)}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(og_alt)}">
<meta property="og:url" content="{esc(canonical)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(desc)}">
<meta name="twitter:image" content="{esc(og_url)}">
<meta name="theme-color" content="#F7F4EC">
<link rel="icon" href="{root}assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{root}assets/site.css">
<script type="application/ld+json">{ld_s}</script>{extra_head}
</head>"""


def site_header(root, active="", cat_key=None):
    def nav(href, key, label):
        cur = ' aria-current="page"' if key == active else ""
        return f'<a href="{root}{href}"{cur}>{label}</a>'

    cat_ext = ""
    if cat_key:
        cat_ext = (
            f' \u00b7 <a href="{GENRANK_CAT}{cat_key}" target="_blank" rel="noopener noreferrer">'
            f'{esc(CATS[cat_key]["name_ko"])} 순위 전체 보기</a>'
        )
    else:
        # 메인·방법론 페이지에서도 카테고리별 GenRank 페이지로 바로 연결한다
        cat_ext = " \u00b7 " + " \u00b7 ".join(
            f'<a href="{GENRANK_CAT}{k}" target="_blank" rel="noopener noreferrer">{esc(CATS[k]["name_ko"])} 순위</a>'
            for k in CAT_KEYS
        )
    return f"""<body data-page="{active or 'home'}">
<a class="skip" href="#main">본문으로 바로가기</a>
<header class="site-head">
  <div class="wrap head-row">
    <a class="brand" href="{root}">고른 뒤 3년<small>진짜 유지비 1위</small></a>
    <nav class="site-nav" aria-label="주요 페이지">
      {nav("cgm/", "cgm", "CGM")}
      {nav("printer/", "printer", "프린터")}
      {nav("contacts/", "contacts", "콘택트렌즈")}
      {nav("method/", "method", "방법론·출처")}
    </nav>
  </div>
  <div class="wrap">
    <p class="source-strip">출처: <a href="{GENRANK_BASE}" target="_blank" rel="noopener noreferrer">GenRank.com</a> (한국 인덱스 · {WEEK} 주차){cat_ext}</p>
  </div>
</header>"""


def site_footer(root):
    links = " \u00b7 ".join(
        f'<a href="{GENRANK_CAT}{k}" target="_blank" rel="noopener noreferrer">{esc(CATS[k]["name_ko"])}</a>' for k in CAT_KEYS
    )
    return f"""<footer class="site-foot">
  <div class="wrap">
    <p class="foot-source">출처: <a href="{GENRANK_BASE}" target="_blank" rel="noopener noreferrer">GenRank.com</a> (한국 인덱스 \u00b7 {WEEK} 주차)</p>
    <p class="foot-links">GenRank 카테고리: {links}</p>
    <p class="foot-links"><a href="{root}method/">계산식\u00b7출처 50건\u00b7한계</a> \u00b7 <a href="{root}">메인</a> \u00b7 데이터 기준일 {COLLECTED} \u00b7 통화 KRW(부가세 포함) \u00b7 배송비\u00b7쿠폰 미반영</p>
    <p class="foot-fine">GenRank.com 순위는 AI 서비스가 추천한 정도를 집계한 지수이며 제품의 품질\u00b7판매 순위가 아닙니다. 이 사이트의 3년 총비용은 공개된 공식 판매가와 명시된 가정으로 계산한 참고값으로, 의료\u00b7구매에 대한 전문 자문이 아닙니다. 쿠키\u00b7추적 스크립트를 사용하지 않습니다.</p>
    <p class="foot-fine">\u00a9 2026 고른 뒤 3년: 진짜 유지비 1위 \u2014 GenRank.com 개발\u00b7영상 공모전 2027 출품작</p>
  </div>
</footer>"""


def json_script(data):
    s = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return '<script type="application/json" id="receipt-data">' + s.replace("</", "<\\/") + "</script>"


# ==== PAGES ====

# ==========================================================================
# 3. 랜딩 페이지
# ==========================================================================
def build_landing():
    root = ""
    by_name = {m["genrank"]["name"]: m for m in CGM_MODELS}
    dex, care = by_name["Dexcom G7"], by_name["케어센스 에어"]
    r_dex, r_care, r_care_b = cgm_calc(dex, 3, False), cgm_calc(care, 3, False), cgm_calc(care, 3, True)
    diff_cgm = r_dex["cost"] - r_care["cost"]
    pct_cgm = diff_cgm / r_dex["cost"] * 100.0

    p_by = {m["display_name_ko"]: m for m in PRINTER_DOC}
    t730, g3910 = p_by["브라더 DCP-T730DW"], p_by["캐논 PIXMA G3910"]
    t730_100, g3910_100 = printer_calc(t730, 100, True), printer_calc(g3910, 100, True)
    t730_300, g3910_300 = printer_calc(t730, 300, True), printer_calc(g3910, 300, True)
    diff_prn_100 = t730_100["cost"] - g3910_100["cost"]
    diff_prn_300 = t730_300["cost"] - g3910_300["cost"]
    r_photo = printer_calc(PRINTER_PHOTO, 20, True)

    c_by = {m["genrank"]["name"]: m for m in CONTACT_MODELS}
    oasys, vita = c_by["ACUVUE OASYS 1-Day with HydraLuxe"], c_by["아큐브 비타"]
    r_oasys, r_vita = lens_calc(oasys, 7, 3, True), lens_calc(vita, 7, 3, True)
    diff_len = r_oasys["cost"] - r_vita["cost"]
    ratio_len = r_oasys["cost"] / r_vita["cost"]
    all_rows = [(m, lens_calc(m, 7, 3, True)) for m in CONTACT_MODELS]
    _, _, w_star = lens_breakeven(all_rows, 7, 3, True)

    title = "고른 뒤 3년: 진짜 유지비 1위 — AI 추천 1위, 3년 뒤에도 1위일까?"
    desc = (
        "GenRank.com AI 추천 1위 제품을 공식 판매가·교체 주기·소모품 비용으로 다시 계산한 3년 총비용(TCO) 영수증. "
        "연속혈당측정기·프린터·콘택트렌즈 세 카테고리에서 순위가 뒤집힌다. 공식 출처 50건, 2026-12-30 확인."
    )
    ld = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": SITE_NAME,
        "url": SITE_URL,
        "description": desc,
        "inLanguage": "ko-KR",
        "dateModified": COLLECTED,
        "isBasedOn": GENRANK_BASE,
    }

    n_models = len(CGM_MODELS) + len(PRINTER_ALL) + len(CONTACT_MODELS)
    n_sources = len(SOURCES)

    card_cgm = f"""      <a class="receipt-card paper tilt-l" href="cgm/">
        <div class="rc-top"><span>NO. CGM-01</span><span>2026-12-30</span></div>
        <p class="rc-cat">가정용 건강 측정기기 · 연속혈당측정기(CGM) · 3년(1,095일)</p>
        <hr class="cutline">
        <div class="rc-block">
          <p class="rc-label">AI 추천 1위 · GenRank {WEEK} 주차</p>
          <p class="rc-model">덱스콤 G7</p>
          <p class="rc-calc">센서 {r_dex['sensors']}개 × {krw(dex['price']['price_krw'])}</p>
          <p class="rc-sum"><span>3년 합계</span><b>{krw(r_dex['cost'])}</b></p>
        </div>
        <hr class="cutline dotted">
        <div class="rc-block rc-win">
          <span class="stamp">역전</span>
          <p class="rc-label">진짜 유지비 1위 · AI 추천 3위</p>
          <p class="rc-model">케어센스 에어</p>
          <p class="rc-calc">센서 {r_care['sensors']}개 × {krw(care['price']['price_krw'])}</p>
          <p class="rc-sum"><span>3년 합계</span><b>{krw(r_care['cost'])}</b></p>
        </div>
        <hr class="cutline">
        <p class="rc-diff"><span>3년 차이</span><b>+{krw(diff_cgm)}</b></p>
        <p class="rc-note">{pct_cgm:.1f}% 적습니다. 꾸러미(6개 {krw(care['bulk_options'][0]['price_krw'])})를 쓰면 {krw(r_care_b['cost'])}까지 내려갑니다.</p>
        <p class="rc-cta">CGM 영수증 펼치기 →</p>
        <div class="barcode" aria-hidden="true"></div>
        <p class="rc-foot">출처: <a href="{GENRANK_CAT}products-health-monitors" target="_blank" rel="noopener noreferrer">GenRank.com (한국 인덱스 · {WEEK} 주차)</a> · 공식 판매가 {COLLECTED} 확인</p>
      </a>"""

    card_prn = f"""      <a class="receipt-card paper tilt-r" href="printer/">
        <div class="rc-top"><span>NO. PRN-02</span><span>2026-12-30</span></div>
        <p class="rc-cat">프린터 및 스캐너 · 문서 프린터 · 월 100장 × 36개월 = 3,600장</p>
        <hr class="cutline">
        <div class="rc-block">
          <p class="rc-label">AI 추천 최상위 문서 프린터 · #2</p>
          <p class="rc-model">브라더 DCP-T730DW</p>
          <p class="rc-calc">본체 {krw(t730['body_price']['price_krw'])} + 잉크 {krw(t730_100['inkCost'])}</p>
          <p class="rc-sum"><span>3년 합계</span><b>{krw(t730_100['cost'])}</b></p>
        </div>
        <hr class="cutline dotted">
        <div class="rc-block rc-win">
          <span class="stamp">역전</span>
          <p class="rc-label">진짜 유지비 1위 · AI 추천 9위</p>
          <p class="rc-model">캐논 PIXMA G3910</p>
          <p class="rc-calc">본체 {krw(g3910['body_price']['price_krw'])} + 잉크 {krw(g3910_100['inkCost'])}</p>
          <p class="rc-sum"><span>3년 합계</span><b>{krw(g3910_100['cost'])}</b></p>
        </div>
        <hr class="cutline">
        <p class="rc-diff"><span>3년 차이</span><b>+{krw(diff_prn_100)}</b></p>
        <p class="rc-note">월 300장이면 {krw(t730_300['cost'])} vs {krw(g3910_300['cost'])} (+{krw(diff_prn_300)}). AI 1위 캐논 SELPHY CP1500은 포토프린터라 사진 월 20장 기준 별도 영수증({krw(r_photo['cost'])})으로 분리했습니다.</p>
        <p class="rc-cta">프린터 영수증 펼치기 →</p>
        <div class="barcode" aria-hidden="true"></div>
        <p class="rc-foot">출처: <a href="{GENRANK_CAT}products-electronics-printers" target="_blank" rel="noopener noreferrer">GenRank.com (한국 인덱스 · {WEEK} 주차)</a> · 공식 판매가 {COLLECTED} 확인</p>
      </a>"""

    card_len = f"""      <a class="receipt-card paper tilt-l" href="contacts/">
        <div class="rc-top"><span>NO. LEN-03</span><span>2026-12-30</span></div>
        <p class="rc-cat">콘택트렌즈 · 양안 매일 착용 · 3년(1,095일) · 관리액 포함</p>
        <hr class="cutline">
        <div class="rc-block">
          <p class="rc-label">AI 추천 1위 · GenRank {WEEK} 주차</p>
          <p class="rc-model">아큐브 오아시스 1-Day</p>
          <p class="rc-calc">{r_oasys['packs']}팩 × {krw(oasys['price']['price_krw'])}</p>
          <p class="rc-sum"><span>3년 합계</span><b>{krw(r_oasys['cost'])}</b></p>
        </div>
        <hr class="cutline dotted">
        <div class="rc-block rc-win">
          <span class="stamp">역전</span>
          <p class="rc-label">진짜 유지비 1위 · AI 추천 10위</p>
          <p class="rc-model">아큐브 비타 (한달용)</p>
          <p class="rc-calc">{r_vita['packs']}팩 × {krw(vita['price']['price_krw'])} + 관리액 {r_vita['bottles']}병 {krw(r_vita['solCost'])}</p>
          <p class="rc-sum"><span>3년 합계</span><b>{krw(r_vita['cost'])}</b></p>
        </div>
        <hr class="cutline">
        <p class="rc-diff"><span>3년 차이</span><b>+{krw(diff_len)}</b></p>
        <p class="rc-note">{ratio_len:.1f}배 차이. 주 {w_star:.1f}일 이상 착용하면 한달용이 더 저렴하고, 그보다 덜 쓰면 원데이가 이깁니다.</p>
        <p class="rc-cta">콘택트렌즈 영수증 펼치기 →</p>
        <div class="barcode" aria-hidden="true"></div>
        <p class="rc-foot">출처: <a href="{GENRANK_CAT}products-health-contacts" target="_blank" rel="noopener noreferrer">GenRank.com (한국 인덱스 · {WEEK} 주차)</a> · 공식 판매가 {COLLECTED} 확인</p>
      </a>"""

    body = f"""{site_header(root, "", None)}
<main id="main" class="wrap">
  <section class="hero">
    <p class="kicker">GENRANK.COM 개발·영상 공모전 2027 출품작 · 데이터 기준일 {COLLECTED}</p>
    <h1>AI가 1위로 추천해 준 제품,<br>3년 내내 내 지갑에서도 <em>진짜 1위</em>일까?</h1>
    <p class="deck">GenRank.com의 AI 추천 순위에 <strong>공식 판매가·교체 주기·소모품 비용</strong>을 붙여 3년 총비용(TCO)을 다시 계산했습니다. 세 장의 영수증에서 순위가 뒤집혔습니다.</p>
    <p class="hero-note">※ GenRank.com 순위는 AI 서비스가 추천한 정도를 집계한 순위로, 제품의 품질이나 판매량 순위가 아닙니다.</p>
    <div class="meta-strip">
      <span>수집·확인 {COLLECTED}</span>
      <span>GenRank {WEEK} 주차 · 방법론 v{DS['meta']['genrank_methodology_version']}</span>
      <span>3개 카테고리 · {n_models}개 모델</span>
      <span>공식 출처 {n_sources}건</span>
      <span>3년 = 1,095일 = 36개월</span>
      <span>통화 KRW · 부가세 포함</span>
    </div>
    <p class="hero-note">GenRank 한국 인덱스는 매주 일요일 새 주차가 나옵니다. 주간 자동 갱신(<span class="mono">python3 build.py --refresh</span> · <span class="mono">fetch_genrank.py</span>)이 GenRank API v2를 다시 호출해 모든 영수증을 새 순위로 다시 계산합니다. 이번 주 순위: <a href="{GENRANK_CAT}products-health-monitors" target="_blank" rel="noopener noreferrer">가정용 건강 측정기기</a> · <a href="{GENRANK_CAT}products-electronics-printers" target="_blank" rel="noopener noreferrer">프린터 및 스캐너</a> · <a href="{GENRANK_CAT}products-health-contacts" target="_blank" rel="noopener noreferrer">콘택트렌즈</a></p>
    <div class="share-row" style="max-width:320px">
      <button class="btn" id="share-btn" type="button">영수증 공유하기</button>
      <p class="share-msg" id="share-msg" role="status" aria-live="polite"></p>
    </div>
  </section>

  <section class="section" aria-labelledby="receipts-title">
    <div class="section-head">
      <div>
        <p class="section-label">RECEIPTS · 세 장의 영수증</p>
        <h2 class="section-title" id="receipts-title">순위가 뒤집힌 세 장의 영수증</h2>
        <p class="section-deck">AI 추천 1~3위 제품을 3년간 쓰는 데 실제로 얼마가 나가는지, 공식 판매가와 교체 주기만으로 계산했습니다.</p>
      </div>
    </div>
    <div class="receipts">
{card_cgm}
{card_prn}
{card_len}
    </div>
  </section>

  <section class="section" aria-labelledby="cats-title">
    <div class="section-head">
      <div>
        <p class="section-label">CATEGORIES · 카테고리별 영수증</p>
        <h2 class="section-title" id="cats-title">세 카테고리, 조건을 바꿔 직접 계산해 보세요</h2>
        <p class="section-deck">각 영수증에서 기간·출력량·착용일수·꾸러미·관리액을 바꾸면 3년 총비용과 순위가 바로 다시 계산됩니다.</p>
      </div>
    </div>
    <div class="cat-list">
      <a class="cat-row" href="cgm/">
        <span class="cat-no">01</span>
        <span class="cat-main">
          <span class="cat-kicker">가정용 건강 측정기기 · AI 순위 15위 중 4종</span>
          <span class="cat-name">연속혈당측정기(CGM) 3년 영수증</span>
          <span class="cat-line">AI 1위 덱스콤 G7 {krw(r_dex['cost'])} → 진짜 1위 케어센스 에어 {krw(r_care['cost'])} · 꾸러미·기간·요양비 기준금액</span>
        </span>
        <span class="cat-diff"><b>+{krw(diff_cgm)}</b><span>3년 차이</span></span>
        <span class="cat-go">영수증 →</span>
      </a>
      <a class="cat-row" href="printer/">
        <span class="cat-no">02</span>
        <span class="cat-main">
          <span class="cat-kicker">프린터 및 스캐너 · 문서 5종 + 사진 1종</span>
          <span class="cat-name">프린터 3년 영수증 · 문서(월 100장)와 사진(월 20장)</span>
          <span class="cat-line">AI 2위 브라더 DCP-T730DW {krw(t730_100['cost'])} → 진짜 1위 캐논 PIXMA G3910 {krw(g3910_100['cost'])} · 출력량·동봉 잉크 토글</span>
        </span>
        <span class="cat-diff"><b>+{krw(diff_prn_100)}</b><span>3년 차이</span></span>
        <span class="cat-go">영수증 →</span>
      </a>
      <a class="cat-row" href="contacts/">
        <span class="cat-no">03</span>
        <span class="cat-main">
          <span class="cat-kicker">콘택트렌즈 · 5종</span>
          <span class="cat-name">콘택트렌즈 3년 영수증 · 손익분기 주 {w_star:.1f}일</span>
          <span class="cat-line">AI 1위 아큐브 오아시스 1-Day {krw(r_oasys['cost'])} → 진짜 1위 아큐브 비타 {krw(r_vita['cost'])} · 착용일수·관리액 토글</span>
        </span>
        <span class="cat-diff"><b>+{krw(diff_len)}</b><span>3년 차이</span></span>
        <span class="cat-go">영수증 →</span>
      </a>
    </div>
    <p class="cat-note">프린터는 AI 1위 캐논 SELPHY CP1500이 포토프린터라 문서 비교에서 제외했고, 사진 월 20장 기준 별도 영수증(3년 {krw(r_photo['cost'])})으로 분리했습니다.</p>
  </section>

  <section class="section" aria-labelledby="how-title">
    <div class="section-head">
      <div>
        <p class="section-label">METHOD · 계산 방법</p>
        <h2 class="section-title" id="how-title">어떻게 계산했나</h2>
      </div>
      <a class="more-link" href="method/">계산식·출처 {n_sources}건 전체 보기 →</a>
    </div>
    <div class="two-col">
      <ol class="steps">
        <li><b>AI 추천 순위</b> — <span class="mono">fetch_genrank.py</span>가 GenRank.com API v2(<span class="mono">/categories</span> · <span class="mono">/categories/{{key}}/rankings</span> · <span class="mono">/categories/{{key}}/history</span>)를 호출해 <span class="mono">data/</span> 스냅샷을 저장하고, <span class="mono">build.py</span>가 이를 정적 HTML로 만듭니다. 한국 인덱스 {WEEK} 주차 카테고리 순위와 최근 10~11주 히스토리(방법론 v{DS['meta']['genrank_methodology_version']})이며, 주간 GitHub Actions(<span class="mono">build.py --refresh</span>)가 새 주차로 다시 받아 갱신합니다.</li>
        <li><b>공식 판매가·교체 주기</b> — {COLLECTED}에 제조사·공식몰·공식 판매처 페이지를 직접 열어 가격, 사용일수, 출력매수를 확인했습니다. 출처 {n_sources}건 모두 이 사이트에 링크돼 있습니다.</li>
        <li><b>3년 총비용(TCO)</b> — 3년(1,095일·36개월) 동안 필요한 센서·잉크·토너·렌즈·관리액 수량을 공식 가격으로 계산했습니다. 일시불 구입과 구독료는 섞지 않았고, 배송비·쿠폰·카드 할인은 반영하지 않았습니다.</li>
        <li><b>미확인 비용</b> — 공식 출처로 확인하지 못한 비용은 0원으로 적지 않고 “별도·미확인”으로 표시했습니다. 모든 계산은 독립 스크립트로 다시 대조했습니다(오류 0건).</li>
      </ol>
      <div>
        <aside class="notice notice-red">
          <p class="notice-title"><span class="badge-unverified">별도·미확인</span> 확인하지 못한 비용은 0원으로 적지 않았습니다</p>
          <p><b>바로잰 Fit(한독)</b> — 센서 가격만 반영한 3년 {krw(cgm_calc(by_name['바로잰 Fit'], 3, False)['cost'])}. 보정용 혈당측정기와 혈당검사지 비용은 공식 출처로 확인되지 않아 계산에 넣지 않았습니다. 실제 지출은 이보다 큽니다.</p>
        </aside>
        <aside class="notice notice-info" style="margin-top:14px">
          <p class="notice-title">CGM 비용은 비급여 판매가 기준</p>
          <p>요양비(건강보험 급여) 기준금액(1형 성인 {krw(INS['daily_benchmark_krw']['type1_all_others'])}/일 · 19세 미만 {krw(INS['daily_benchmark_krw']['type1_under19'])}/일)은 차감하지 않았습니다. 참고 표는 CGM 영수증에 있습니다.</p>
        </aside>
      </div>
    </div>
  </section>

  <section class="section" aria-labelledby="rules-title">
    <div class="section-head">
      <div>
        <p class="section-label">PRINCIPLES · 원칙</p>
        <h2 class="section-title" id="rules-title">이 사이트가 하지 않는 것</h2>
      </div>
    </div>
    <ul class="principles">
      <li><b>AI 서비스별 추천 비교·챗봇·검색창을 넣지 않았습니다.</b> GenRank.com 순위는 그대로 인용하고, 그 위에 공식 가격과 교체 주기만 계산했습니다.</li>
      <li><b>AI 추천 순위를 품질·판매 순위처럼 표현하지 않습니다.</b> GenRank.com 순위는 여러 AI 서비스가 같은 질문에 답한 내용을 점수화한 “AI 추천 지수”입니다.</li>
      <li><b>확인하지 못한 비용은 0원으로 처리하지 않습니다.</b> 금액이 null이면 “별도·미확인”으로 표시하고 그 사실을 함께 적습니다.</li>
      <li><b>추적하지 않습니다.</b> 쿠키·분석 스크립트·광고가 없습니다. 사이트는 정적 HTML과 JSON 스냅샷만으로 동작하며 API 키가 포함되어 있지 않습니다(API 호출은 저장소 밖 금고의 <span class="mono">GENRANK_API_KEY</span> 환경변수로 <span class="mono">fetch_genrank.py</span>가 빌드·주간 작업 때만 수행).</li>
    </ul>
  </section>
</main>
{site_footer(root)}
<script src="assets/site.js"></script>
</body>
</html>
"""

    page = page_head("home", title, desc, "", "og-image.png", "고른 뒤 3년: 진짜 유지비 1위 — 종이 영수증으로 다시 계산한 3년 총비용", root, ld) + "\n" + body
    (BASE / "index.html").write_text(page, encoding="utf-8")
    return len(page)


# ==========================================================================
# 4. CGM (연속혈당측정기) 상세 페이지
# ==========================================================================
def next_actions_html(root, cat_key):
    """영수증 아래 '결과 확인 후 바로 할 일'과 '매주 새 순위로 다시 비교' 안내 블록."""
    cat_name = esc(CATS[cat_key]["name_ko"])
    cat_url = GENRANK_CAT + cat_key
    return f'''      <section class="ref-box next-box" id="next-actions" aria-labelledby="next-title">
        <p class="section-label">NEXT · 결과 확인 후 바로 할 일</p>
        <h2 class="ref-title" id="next-title">이 영수증을 보고 바로 할 세 가지</h2>
        <ol class="steps">
          <li><b>이 조건 그대로 저장·공유</b> — 위의 <b>영수증 공유하기</b> 버튼을 누르면 지금 설정(기간·조건·토글)이 그대로 담긴 링크가 복사됩니다. 저장해 두고 다음에 다시 열어 바로 비교하세요.</li>
          <li><b>사기 전에 공식 판매가 한 번 더 확인</b> — 각 모델의 <b>계산식 · 공식 출처 · 교체 주기 펼치기</b>를 열면 제조사·공식몰·공식 판매처 링크가 있습니다. 가격은 {COLLECTED} 확인 기준이니 결제 직전에 판매처에서 다시 확인하세요.</li>
          <li><b>매주 새 GenRank 순위로 다시 비교</b> — GenRank 한국 인덱스는 매주 새 주차가 나옵니다. 이 사이트는 주간 자동 갱신(<span class="mono">python3 build.py --refresh</span> · <span class="mono">fetch_genrank.py</span>)이 GenRank API v2를 다시 호출해 모든 영수증을 새 순위로 다시 계산합니다. 이번 주 순위는 <a href="{cat_url}" target="_blank" rel="noopener noreferrer">GenRank {cat_name} 순위 페이지</a>에서도 바로 볼 수 있습니다.</li>
        </ol>
        <p class="fine">※ 새 주차 갱신에 실패하거나 데이터가 비어 있으면 직전 주차 스냅샷을 그대로 유지하고, 화면에는 “데이터를 불러오지 못해 기본 조건(정적 영수증)을 그대로 보여드립니다”라는 안내가 표시됩니다.</p>
      </section>


'''


def cgm_item_html(m, r, pos):

    g = m["genrank"]
    ref = rank_entry("products-health-monitors", g["name"])
    prev = ref["previous_rank"] if ref else None
    sp = sparkline("products-health-monitors", g["name"])
    unv = cgm_unverified(m)
    qty, unit = cgm_texts(m, r, False)
    formula = cgm_formula(m, r, False)
    p = m["price"]
    price_txt = (
        f"{esc(p['item'])} — <b>{krw(p['price_krw'])}</b>"
        + (f" (정가 {krw(p['list_price_krw'])})" if p.get("list_price_krw") else "")
        + f" · {esc(p['basis'])}"
    )
    bulk_items = m.get("bulk_options", [])
    bulk_html = "<br>".join(
        f"{esc(b['item'])}: {krw(b['price_krw'])} (개당 {krw(b['unit_price_krw'])})" for b in bulk_items
    ) or "없음"

    tags = [f'<span class="badge">교체 {m["wear_days"]}일</span>']
    if m["transmitter"].get("separate_required"):
        tags.append('<span class="badge">트랜스미터 별도</span>')
    else:
        tags.append('<span class="badge">센서 일체형</span>')
    if unv:
        tags.append('<span class="badge-unverified" data-role="unverified">별도·미확인</span>')

    kv = []
    kv.append(("계산식", f'<span class="formula" data-role="formula">{esc(formula)}</span>'))
    kv.append(("교체 주기", f'{m["wear_days"]}일마다 새 센서 · {esc(m["transmitter"]["note"])}'))
    cal = m.get("calibration_requirement")
    if cal:
        kv.append((
            "보정",
            f'필요 — {esc(cal["official_rule"])}. 보정용 혈당측정기·혈당검사지 비용은 '
            f'<span class="badge-unverified">별도·미확인</span> 계산 미포함.',
        ))
    kv.append(("단가 기준", price_txt))
    if bulk_items:
        kv.append(("꾸러미", bulk_html))
    kv.append(("공식 출처", src_list_html(cgm_source_ids(m), "../")))
    note_lines = list(m.get("notes", []))
    if m.get("wear_grace_note"):
        note_lines.append(m["wear_grace_note"])
    if m.get("benefit_price_note"):
        note_lines.append(m["benefit_price_note"])
    note_lines += list(m.get("unverified_or_excluded", []))
    if note_lines:
        kv.append(("비고", '<ul class="ul-note">' + "".join(f"<li>{esc(x)}</li>" for x in note_lines) + "</ul>"))
    kv_html = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in kv)
    first = " li-first" if pos == 0 else ""
    stamp_hidden = "" if pos == 0 else " hidden"
    return f'''        <li class="ledger-item{first}" data-model="{esc(g['slug'])}">
          <div class="li-main">
            <div class="li-rank">
              <span class="rank-num" data-role="rank">{pos + 1}</span>
              <span class="stamp" data-role="stamp"{stamp_hidden}>진짜 유지비 1위</span>
            </div>
            <div class="li-model">
              <p class="li-kicker">GENRANK AI 추천 <b>#{g['rank']}</b> · 점수 {g['score']:.1f} <span class="move">{esc(move_text(g['rank'], prev))}</span></p>
              <h3 class="li-name">{esc(m['display_name_ko'])}</h3>
              <p class="li-maker">{esc(m['manufacturer'])}</p>
              <div class="li-tags">{''.join(tags)}</div>
              <figure class="spark">
                {sp['svg']}
                <figcaption class="spark-cap">{esc(sp['cap'])}</figcaption>
              </figure>
            </div>
            <div class="li-calc">
              <p class="qty" data-role="qty">{esc(qty)}</p>
              <p class="unit" data-role="unit">{esc(unit)}</p>
            </div>
            <div class="li-amount">
              <p class="amt" data-role="tco">{krw(r['cost'])}</p>
              <p class="per" data-role="per">하루 {krw(round(r['cost'] / r['days']))}</p>
            </div>
          </div>
          <details class="detail">
            <summary>계산식 · 공식 출처 · 교체 주기 펼치기</summary>
            <div class="detail-body">
              <dl class="kv">{kv_html}</dl>
            </div>
          </details>
        </li>'''


def cgm_js_data():
    models = []
    for m in CGM_MODELS:
        g = m["genrank"]
        models.append({
            "id": g["slug"],
            "display": m["display_name_ko"],
            "genrankRank": g["rank"],
            "score": g["score"],
            "wearDays": m["wear_days"],
            "price": m["price"]["price_krw"],
            "bulk": [
                {"packSize": parse_pack_size(b["item"]), "price": b["price_krw"], "unit": b["unit_price_krw"]}
                for b in m.get("bulk_options", [])
            ],
            "unverified": cgm_unverified(m),
        })
    return {
        "daysPerYear": 365,
        "models": models,
        "insurance": {
            "adult": INS["daily_benchmark_krw"]["type1_all_others"],
            "minor": INS["daily_benchmark_krw"]["type1_under19"],
        },
    }


def build_cgm():
    root = "../"
    cat_key = "products-health-monitors"
    rows = cgm_rank([(m, cgm_calc(m, 3, False)) for m in CGM_MODELS])
    items = "\n".join(cgm_item_html(m, r, i) for i, (m, r) in enumerate(rows))
    by_name = {m["genrank"]["name"]: m for m in CGM_MODELS}
    r_dex = cgm_calc(by_name["Dexcom G7"], 3, False)
    r_care = cgm_calc(by_name["케어센스 에어"], 3, False)
    r_baro = cgm_calc(by_name["바로잰 Fit"], 3, False)
    diff = r_dex["cost"] - r_care["cost"]

    title = "연속혈당측정기(CGM) 3년 영수증 — AI 1위 덱스콤 G7 vs 진짜 1위 케어센스 에어 | 고른 뒤 3년"
    desc = (
        "AI 추천 1위 덱스콤 G7은 3년 총비용 4위(₩11,000,000), 1위는 AI 3위 케어센스 에어(₩6,205,000). "
        "센서 교체 주기·공식 판매가로 계산한 CGM 3년 영수증. 꾸러미 할인·기간·요양비 기준금액 참고, 바로잰 Fit 보정비 별도·미확인."
    )
    ld = {
        "@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
        "url": SITE_URL + "cgm/", "inLanguage": "ko-KR", "dateModified": COLLECTED,
        "isBasedOn": GENRANK_CAT + cat_key,
    }

    s_rule, s_table, s_libre_b = SOURCES["s_insurance_rule"], SOURCES["s_insurance_table"], SOURCES["s_libre_benefit"]
    warn_extra = SOURCES["s_barozen_faq"]
    age3 = 3 * 365

    body = f'''{site_header(root, "cgm", cat_key)}
<main id="main" class="wrap">
  <nav class="breadcrumb" aria-label="현재 위치"><a href="{root}">고른 뒤 3년</a><span aria-hidden="true">/</span><span>연속혈당측정기(CGM)</span></nav>
  <header class="page-hero">
    <p class="kicker">가정용 건강 측정기기 · 연속혈당측정기(CGM) · GenRank {WEEK} 주차 · 공식 판매가 {COLLECTED} 확인</p>
    <h1 class="page-title">연속혈당측정기(CGM)<br>3년 영수증</h1>
    <p class="page-deck">AI 추천 1위는 덱스콤 G7. 하지만 3년 총비용은 <strong>케어센스 에어</strong>가 <strong>{krw(diff)}</strong> 더 쌉니다. 센서 교체 주기와 공식 판매가만으로 계산했습니다.</p>
    <p class="verdict" id="verdict" aria-live="polite">{cgm_verdict(3, False)}</p>
  </header>
  <noscript><div class="notice notice-info"><p>자바스크립트가 꺼져 있어 기본 조건(3년 · 꾸러미 미적용) 영수증을 보여드립니다.</p></div></noscript>
  <aside class="notice notice-info js-notice" id="js-notice" role="status" hidden><p id="js-notice-text"></p></aside>
  <div class="layout">
    <aside class="layout-side" aria-label="계산 조건">
      <section class="panel paper" aria-labelledby="cond-title">
        <h2 class="panel-title" id="cond-title">계산 조건 <small>CONDITIONS</small></h2>
        <div class="ctrl">
          <div class="ctrl-head"><label for="years">사용 기간</label><output id="years-out" for="years">3년 · 1,095일</output></div>
          <input id="years" type="range" min="1" max="3" step="1" value="3" aria-valuetext="3년">
          <div class="ticks" aria-hidden="true"><span>1년</span><span>2년</span><span>3년</span></div>
        </div>
        <div class="ctrl">
          <label class="switch">
            <input id="bundle" type="checkbox">
            <span class="switch-ui" aria-hidden="true"></span>
            <span class="switch-text">꾸러미(다개입) 할인가 적용
              <small>리브레 2 스마트 패키지(7개) · 케어센스 에어 6개(90일) 등 공식 꾸러미 단가를 적용합니다. 덱스콤 G7·바로잰 Fit은 꾸러미도 개당 가격이 같습니다.</small>
            </span>
          </label>
        </div>
        <div class="share-row">
          <button type="button" id="share-btn" class="btn btn-primary">영수증 공유하기</button>
          <p class="share-msg" id="share-msg" role="status" aria-live="polite"></p>
        </div>
      </section>
    </aside>
    <div class="layout-main">
      <section aria-labelledby="ledger-title">
        <div class="ledger-head">
          <h2 class="ledger-title" id="ledger-title">3년 총비용 순위</h2>
          <p class="ledger-sub">같은 조건에서 3년 동안 드는 돈이 적은 순. 모델마다 <b>GenRank AI 추천 순위</b>와 최근 순위 흐름을 함께 표시했습니다.</p>
        </div>
        <ol class="ledger" id="ledger">
{items}
        </ol>
        <p class="fine">* 바로잰 Fit의 3년 총비용은 센서 가격만 반영한 값입니다. 보정용 혈당측정기·혈당검사지 비용은 공식 출처로 확인되지 않아 <b>별도·미확인</b>으로 표시했습니다(0원이 아님).</p>
      </section>

{next_actions_html(root, cat_key)}

      <section class="ref-box" aria-labelledby="benefit-title">
        <p class="section-label">REFERENCE · 건강보험 요양비 기준금액</p>
        <h2 class="ref-title" id="benefit-title">참고: 1형 당뇨 요양비 기준금액</h2>
        <p>국민건강보험 요양비(당뇨병 소모성 재료 — 연속혈당측정용 전극)는 <b>제품별 사용가능일수 × 일당 기준금액</b>으로 기준금액을 산정합니다. <a href="{esc(s_rule['url'])}" target="_blank" rel="noopener noreferrer">보건복지부고시 제2026-237호(2026.12.1 시행)</a> 별표 6 기준입니다.</p>
        <div class="table-scroll">
          <table class="ref-table">
            <thead><tr><th scope="col">대상</th><th scope="col">일당 기준금액</th><th scope="col"><span data-ins-label>3년(1,095일)</span> 기준금액</th></tr></thead>
            <tbody>
              <tr><th scope="row">1형 당뇨병 — 19세 미만</th><td class="num">{krw(INS['daily_benchmark_krw']['type1_under19'])}/일</td><td class="num" data-ins="minor">{krw(age3 * INS['daily_benchmark_krw']['type1_under19'])}</td></tr>
              <tr><th scope="row">1형 당뇨병 — 그 외</th><td class="num">{krw(INS['daily_benchmark_krw']['type1_all_others'])}/일</td><td class="num" data-ins="adult">{krw(age3 * INS['daily_benchmark_krw']['type1_all_others'])}</td></tr>
              <tr><th scope="row">임신 중 당뇨병 (인슐린 투여)</th><td class="num">{krw(INS['daily_benchmark_krw']['pregnant_diabetes_on_insulin'])}/일</td><td class="num" data-ins="adult">{krw(age3 * INS['daily_benchmark_krw']['pregnant_diabetes_on_insulin'])}</td></tr>
            </tbody>
          </table>
        </div>
        <p class="fine">※ 위 기준금액은 지급액이 아니라 산정 기준입니다. 실제 지급액은 구입가(또는 기준금액) × 지급률로 산정되며 지급률·본인부담은 별표 5·6의 대상자 구분에 따릅니다. 이 사이트의 3년 총비용은 <b>비급여 공식 판매가 기준</b>이며 요양비 지원액을 차감하지 않았습니다. 지급률 세부 수치는 이번 조사에서 별표 원문 전체를 판독하지 않아 계산하지 않았습니다(미확인).</p>
        <p class="fine">참고 — 프리스타일 리브레 2 공식몰 대리청구 페이지(2026-12-01 시행): 리브레 2 싱글 패키지(1개·14일분) 판매총액 ₩100,000, 예상 본인부담금은 자격 구분별 ₩10,000(10%)·₩20,000(20%)·₩30,000(30%). 출처: <a href="{esc(s_libre_b['url'])}" target="_blank" rel="noopener noreferrer">요양비 대리청구 페이지</a> · <a href="{esc(s_rule['url'])}" target="_blank" rel="noopener noreferrer">요양비 기준 고시</a> · <a href="{esc(s_table['url'])}" target="_blank" rel="noopener noreferrer">별표 6 지급기준</a></p>
      </section>

      <section class="warn-box" id="barozen-warning" aria-labelledby="barozen-title">
        <div class="warn-head"><span class="badge-unverified">별도 · 미확인</span><h2 class="warn-title" id="barozen-title">바로잰 Fit — 보정 비용은 0원이 아니라 “별도·미확인”입니다</h2></div>
        <p>바로잰 Fit(한독)은 센서 안정화 직후 보정 2회(초기 2회 12시간 주기, 이후 24시간 주기)를 위해 <b>개인용 혈당측정기 측정값 입력</b>이 필요합니다. 보정에 드는 <b>혈당측정기 본체·혈당검사지 비용</b>은 한독 공식몰의 단일 가격과 보정 1회당 검사지 수량이 공식 출처로 확인되지 않아 3년 총비용에 <b>포함하지 않았습니다(미확인)</b>. 표시된 {krw(r_baro['cost'])}은 센서 가격만 반영한 값이며, 실제 3년 지출은 이보다 큽니다.</p>
        <p>센서 부착용 테이프·알코올솜은 제품 구성에 포함되어 추가 비용이 없습니다. 보정 방식은 <a href="{esc(warn_extra['url'])}" target="_blank" rel="noopener noreferrer">바로잰 Fit 공식 FAQ</a>에서 확인했습니다.</p>
        <p class="fine">계산 미반영 참고: 닥다몰(닥터다이어리) ‘바로잰2 혈당시험지 100매’ 정가 ₩36,000·판매가 ₩23,000 — <a href="https://mall.drdiary.co.kr/goods/goods_view.php?goodsNo=1000001205" target="_blank" rel="nofollow noopener noreferrer">판매 페이지</a>(2026-12-30 검색 결과 확인, 3년 TCO 미반영).</p>
      </section>
    </div>
  </div>
</main>
{site_footer(root)}
{json_script(cgm_js_data())}
<script src="{root}assets/site.js"></script>
</body>
</html>
'''
    page = page_head("cgm", title, desc, "cgm/", "og-cgm.png", "연속혈당측정기(CGM) 3년 영수증 — AI 1위 덱스콤 G7 vs 진짜 1위 케어센스 에어", root, ld) + "\n" + body
    (BASE / "cgm" / "index.html").write_text(page, encoding="utf-8")
    return len(page)


# ==========================================================================
# 5. 프린터 상세 페이지
# ==========================================================================
def printer_yield_note(m):
    n = m["display_name_ko"]
    if n in ("브라더 DCP-T730DW", "브라더 DCP-T536DW"):
        return "브라더 Test Pattern ISO/IEC 24712 기준(ISO/IEC 24711 근거 아님). 모든 페이지가 4색을 쓰는 복합 문서 1장 기준이며 흑백 전용 문서는 더 저렴합니다."
    if n == "엡손 에코탱크 L3256":
        return "ISO/IEC 24712 문서 기준. 모든 페이지가 4색을 쓰는 복합 문서 1장 기준이며 흑백 전용 문서는 더 저렴합니다."
    if n == "캐논 PIXMA G3910":
        return "캐논 공식 대표 출력매수(흑백 최대 6,000매·컬러 최대 7,000매). 동봉 잉크가 정품 1병 정량인지 확인 문구를 찾지 못해 동봉 미차감 대안을 함께 기록했습니다. 모든 페이지가 4색을 쓰는 복합 문서 1장 기준."
    return "흑백 레이저 — 컬러 인쇄 불가. 흑백 문서 1장 기준, 표준 토너 1,000매 기준입니다."


def printer_item_html(m, r, pos):
    g = m["genrank"]
    kind = printer_kind(m)
    ref = rank_entry("products-electronics-printers", g["name"])
    prev = ref["previous_rank"] if ref else None
    sp = sparkline("products-electronics-printers", g["name"])
    qty, unit = printer_texts(m, r)
    formula = printer_formula(m, r, True, 100)
    bp = m["body_price"]
    body_txt = f"{krw(bp['price_krw'])} · {esc(bp['basis'])}"

    tags = [f'<span class="badge">{esc(m["printer_type"])}</span>']
    kv = []
    kv.append(("계산식", f'<span class="formula" data-role="formula">{esc(formula)}</span>'))
    kv.append(("본체", body_txt))
    if kind == "inkjet":
        inc = m["included_ink_pages"]
        kv.append(("동봉 잉크", f'{esc(inc["note"])}'))
        ink_lines = "<br>".join(
            f"{esc(i['model'])} ({COLOR_KO[i['color']]}) — {krw(i['price_krw'])} · {n_fmt(i['yield_pages'])}매" for i in m["inks"]
        )
        if m.get("ink_set_option"):
            iso = m["ink_set_option"]
            ink_lines += f"<br>세트: {esc(iso['item'])} — {krw(iso['price_krw'])}"
        kv.append(("잉크", ink_lines))
    else:
        kv.append(("번들 토너", f'{esc(m["included_toner"]["note"])}'))
        cons = m["consumable"]
        alt = cons["alternative"]
        toner_lines = (
            f'{esc(cons["item"])} — {krw(cons["price_krw"])} · {n_fmt(cons["yield_pages"])}매 <span class="badge">표준</span>'
            f'<br>대체: {esc(alt["item"])} — {krw(alt["price_krw"])} · {n_fmt(alt["yield_pages"])}매'
            f'<br><span data-role="alt">대용량 토너 MLT-K200L({krw(alt["price_krw"])} · {n_fmt(alt["yield_pages"])}매) 사용 시: {krw(r["altCost"])}</span>'
        )
        kv.append(("토너", toner_lines))
    kv.append(("출력매수 기준", esc(printer_yield_note(m))))
    if kind == "inkjet":
        c = m["calc"]
        if "no_deduction_tco_3y_100_krw" in c:
            kv.append((
                "보수적 대안",
                f'동봉 잉크 미차감 시: 월 100장 {krw(c["no_deduction_tco_3y_100_krw"])} · 월 300장 {krw(c["no_deduction_tco_3y_300_krw"])} — 동봉 잉크 정량 여부 미확인.',
            ))
    kv.append(("공식 출처", src_list_html(printer_source_ids(m), "../")))
    notes = list(m.get("notes", [])) + list(m.get("unverified_or_excluded", []))
    if notes:
        kv.append(("비고", '<ul class="ul-note">' + "".join(f"<li>{esc(x)}</li>" for x in notes) + "</ul>"))
    kv_html = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in kv)
    first = " li-first" if pos == 0 else ""
    stamp_hidden = "" if pos == 0 else " hidden"
    return f'''        <li class="ledger-item{first}" data-model="{esc(g['slug'])}">
          <div class="li-main">
            <div class="li-rank">
              <span class="rank-num" data-role="rank">{pos + 1}</span>
              <span class="stamp" data-role="stamp"{stamp_hidden}>진짜 유지비 1위</span>
            </div>
            <div class="li-model">
              <p class="li-kicker">GENRANK AI 추천 <b>#{g['rank']}</b> · 점수 {g['score']:.1f} <span class="move">{esc(move_text(g['rank'], prev))}</span></p>
              <h3 class="li-name">{esc(m['display_name_ko'])}</h3>
              <div class="li-tags">{''.join(tags)}</div>
              <figure class="spark">
                {sp['svg']}
                <figcaption class="spark-cap">{esc(sp['cap'])}</figcaption>
              </figure>
            </div>
            <div class="li-calc">
              <p class="qty" data-role="qty">{esc(qty)}</p>
              <p class="unit" data-role="unit">{esc(unit)}</p>
            </div>
            <div class="li-amount">
              <p class="amt" data-role="tco">{krw(r['cost'])}</p>
              <p class="per" data-role="per">장당 {krw_text(dec_fmt(r['cost'] / r['total'], 1))}</p>
            </div>
          </div>
          <details class="detail">
            <summary>계산식 · 공식 출처 · 출력매수 기준 펼치기</summary>
            <div class="detail-body">
              <dl class="kv">{kv_html}</dl>
            </div>
          </details>
        </li>'''


def printer_js_data():
    models = []
    for m in PRINTER_DOC:
        g = m["genrank"]
        kind = printer_kind(m)
        d = {
            "id": g["slug"], "display": m["display_name_ko"], "genrankRank": g["rank"],
            "score": g["score"], "kind": kind, "body": m["body_price"]["price_krw"],
        }
        if kind == "inkjet":
            inc = m["included_ink_pages"]
            d["included"] = {"black": inc["black"], "color": inc["color_per_color"]}
            d["inks"] = [
                {"color": i["color"], "model": i["model"], "price": i["price_krw"], "yield": i["yield_pages"]}
                for i in m["inks"]
            ]
        else:
            cons = m["consumable"]
            alt = cons["alternative"]
            d["includedToner"] = m["included_toner"]["pages"]
            d["toner"] = {"model": "MLT-K200S", "price": cons["price_krw"], "yield": cons["yield_pages"]}
            d["tonerAlt"] = {"model": "MLT-K200L", "price": alt["price_krw"], "yield": alt["yield_pages"]}
        models.append(d)
    return {"months": 36, "models": models}


def build_printer():
    root = "../"
    cat_key = "products-electronics-printers"
    rows = printer_rank([(m, printer_calc(m, 100, True)) for m in PRINTER_DOC])
    items = "\n".join(printer_item_html(m, r, i) for i, (m, r) in enumerate(rows))
    by_name = {m["display_name_ko"]: m for m in PRINTER_DOC}
    r_t730 = printer_calc(by_name["브라더 DCP-T730DW"], 100, True)
    r_g3910 = printer_calc(by_name["캐논 PIXMA G3910"], 100, True)
    diff = r_t730["cost"] - r_g3910["cost"]
    r_ph = printer_calc(PRINTER_PHOTO, 20, True)
    ph = PRINTER_PHOTO

    title = "프린터 3년 영수증 — AI 2위 브라더 DCP-T730DW vs 진짜 1위 캐논 PIXMA G3910 | 고른 뒤 3년"
    desc = (
        "AI 추천 1위는 포토프린터. 문서 프린터로 비교하면 AI 9위 캐논 PIXMA G3910(3년 ₩189,000)이 AI 2위 브라더 DCP-T730DW(₩299,000)보다 쌉니다. "
        "월 출력량·동봉 잉크 토글이 반영된 프린터 3년 영수증과 SELPHY CP1500 사진 별도 영수증."
    )
    ld = {
        "@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
        "url": SITE_URL + "printer/", "inLanguage": "ko-KR", "dateModified": COLLECTED,
        "isBasedOn": GENRANK_CAT + cat_key,
    }

    ph_body = ph["body_price"]
    ph_cons = ph["consumable"]
    ph_kv = []
    ph_kv.append((
        "계산식",
        f'<span class="formula">필요 세트 = ⌈720장 ÷ {ph_cons["yield_prints"]}매⌉ = {ph["calc"]["sets_needed_3y"]}세트. '
        f'3년 비용 = 본체 {krw(ph_body["price_krw"])} + {ph["calc"]["sets_needed_3y"]}세트 × {krw(ph_cons["price_krw"])} = {krw(ph["calc"]["tco_3y_krw"])}</span>',
    ))
    ph_kv.append(("본체", f'{esc(ph_body["basis"])} · 염료승화형 열전사'))
    ph_kv.append(("소모품", f'{esc(ph_cons["item"])} — {krw(ph_cons["price_krw"])} (정가 {krw(ph_cons["list_price_krw"])}) · {esc(ph_cons["basis"])}'))
    ph_kv.append(("출력매수 기준", esc(ph_cons["yield_basis"])))
    ph_kv.append(("공식 출처", src_list_html(printer_source_ids(ph), "../")))
    ph_notes = list(ph.get("notes", [])) + list(ph.get("unverified_or_excluded", []))
    ph_kv.append(("비고", '<ul class="ul-note">' + "".join(f"<li>{esc(x)}</li>" for x in ph_notes) + "</ul>"))
    ph_kv_html = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in ph_kv)

    body = f'''{site_header(root, "printer", cat_key)}
<main id="main" class="wrap">
  <nav class="breadcrumb" aria-label="현재 위치"><a href="{root}">고른 뒤 3년</a><span aria-hidden="true">/</span><span>프린터</span></nav>
  <header class="page-hero">
    <p class="kicker">프린터 및 스캐너 · 문서 프린터 5종 + 포토프린터 1종 · GenRank {WEEK} 주차 · 공식 판매가 {COLLECTED} 확인</p>
    <h1 class="page-title">프린터<br>3년 영수증</h1>
    <p class="page-deck">GenRank AI 추천 1위는 사진 한 장을 뽑는 포토프린터 캐논 SELPHY CP1500. 문서를 뽑는 프린터로 비교하면 <strong>AI 9위 캐논 PIXMA G3910</strong>이 3년 총비용 1위입니다. AI 2위 브라더 DCP-T730DW보다 월 100장 기준 <strong>{krw(diff)}</strong> 쌉니다.</p>
    <p class="verdict" id="verdict" aria-live="polite">{printer_verdict(100, True)}</p>
  </header>
  <noscript><div class="notice notice-info"><p>자바스크립트가 꺼져 있어 기본 조건(월 100장 · 동봉 잉크 차감) 영수증을 보여드립니다.</p></div></noscript>
  <aside class="notice notice-info js-notice" id="js-notice" role="status" hidden><p id="js-notice-text"></p></aside>
  <div class="layout">
    <aside class="layout-side" aria-label="계산 조건">
      <section class="panel paper" aria-labelledby="cond-title">
        <h2 class="panel-title" id="cond-title">계산 조건 <small>CONDITIONS</small></h2>
        <div class="ctrl">
          <div class="ctrl-head"><label for="monthly">월 출력량</label><output id="monthly-out" for="monthly">월 100장 · 3년 3,600장</output></div>
          <input id="monthly" type="range" min="50" max="500" step="10" value="100" aria-valuetext="월 100장">
          <div class="ticks" aria-hidden="true"><span>50장</span><span>500장</span></div>
          <div class="preset-row">
            <button class="preset" type="button" data-preset="100" aria-pressed="true">월 100장</button>
            <button class="preset" type="button" data-preset="300" aria-pressed="false">월 300장</button>
          </div>
        </div>
        <div class="ctrl">
          <label class="switch">
            <input id="deduct" type="checkbox" checked>
            <span class="switch-ui" aria-hidden="true"></span>
            <span class="switch-text">동봉 잉크(토너) 포함
              <small>켜면 공식 출력매수만큼 동봉 잉크를 먼저 쓰고, 남은 페이지에만 잉크비를 붙입니다. 끄면 보수적 계산으로 모든 페이지에 잉크비를 붙입니다.</small>
            </span>
          </label>
        </div>
        <div class="share-row">
          <button type="button" id="share-btn" class="btn btn-primary">영수증 공유하기</button>
          <p class="share-msg" id="share-msg" role="status" aria-live="polite"></p>
        </div>
      </section>
    </aside>
    <div class="layout-main">
      <section aria-labelledby="ledger-title">
        <div class="ledger-head">
          <h2 class="ledger-title" id="ledger-title">문서 프린터 3년 총비용 순위</h2>
          <p class="ledger-sub">3년(36개월) 동안 드는 본체 + 잉크(토너) 비용이 적은 순. 모든 페이지가 4색을 쓰는 복합 문서 1장 기준이며, 흑백 전용 문서는 더 저렴합니다. 공식 출력매수는 ISO/IEC 24712 기준(브라더는 자체 방식)입니다.</p>
        </div>
        <ol class="ledger" id="ledger">
{items}
        </ol>
        <p class="fine">* 삼성 SL-M2030W는 흑백 전용이라 컬러 문서·사진 인쇄가 불가합니다. SELPHY CP1500은 포토프린터라 아래 별도 영수증에서 계산합니다. 자동 노즐·헤드 청소로 소모되는 잉크는 출력매수 밖 비용이라 미확인으로 제외했습니다.</p>
      </section>

      <section class="photo-wrap" aria-labelledby="photo-title">
        <div class="section-head">
          <div>
            <p class="section-label">SEPARATE RECEIPT · 별도 영수증</p>
            <h2 class="section-title" id="photo-title">사진 프린터 — 월 20장 사진 × 3년</h2>
            <p class="section-deck">문서 프린터와 직접 비교하지 않습니다. GenRank 프린터·스캐너 1위 캐논 SELPHY CP1500(포토프린터)을 월 20장 사진 시나리오로 따로 계산했습니다.</p>
          </div>
        </div>
        <article class="receipt-wide paper">
          <div class="rc-top"><span>NO. PHOTO-01</span><span>2026-12-30</span></div>
          <p class="rc-cat">AI 추천 1위 · 캐논 SELPHY CP1500 · 포토프린터(염료승화) · 본체 + RP-108 세트</p>
          <hr class="cutline">
          <dl class="receipt-lines">
            <div><dt><span>본체 — 캐논스토어 서울역점 판매가 (소비자가 {krw(ph_body["list_price_krw"])})</span></dt><dd>{krw(ph_body["price_krw"])}</dd></div>
            <div><dt><span>사진 출력 — 월 20장 × 36개월</span></dt><dd>720장</dd></div>
            <div><dt><span>RP-108 세트 (108매 + 잉크 카트리지 2개) 1세트</span></dt><dd>{krw(ph_cons["price_krw"])}</dd></div>
            <div><dt><span>필요 세트 — ⌈720 ÷ {ph_cons["yield_prints"]}⌉</span></dt><dd>{ph["calc"]["sets_needed_3y"]}세트 · {krw(ph["calc"]["consumable_cost_3y_krw"])}</dd></div>
            <div><dt><span>비례 계산 참고 (세트 단위 아닌 단가 기준)</span></dt><dd>{krw(ph["calc"]["prorated_consumable_cost_3y_krw"])}</dd></div>
            <hr class="cutline dotted">
            <div class="total"><dt><span>3년 합계</span></dt><dd>{krw(ph["calc"]["tco_3y_krw"])}</dd></div>
            <div><dt><span>사진 1장당 소모품비 ({krw(ph_cons["price_krw"])} ÷ {ph_cons["yield_prints"]}매)</span></dt><dd>{krw(round(ph["calc"]["tco_per_print_krw"]))}</dd></div>
          </dl>
          <p class="rc-note">720장을 108매 세트 단위로 사야 해서 7세트(756매분)로 올림 계산했습니다. 용지 카세트(PCP-CP400)는 본체 기본 동봉이라 추가 비용이 없고, 배터리 팩 NB-CP2LI(별매)는 가정용 상시 전원 기준으로 제외했습니다(가격 미확인). RP-108의 ‘최대 108매’는 ISO 문서 출력매수가 아닙니다.</p>
          <details class="detail">
            <summary>계산식 · 공식 출처 펼치기</summary>
            <div class="detail-body"><dl class="kv">{ph_kv_html}</dl></div>
          </details>
        </article>
      </section>

{next_actions_html(root, cat_key)}
    </div>
  </div>
</main>
{site_footer(root)}
{json_script(printer_js_data())}
<script src="{root}assets/site.js"></script>
</body>
</html>
'''
    page = page_head("printer", title, desc, "printer/", "og-printer.png", "프린터 3년 영수증 — AI 2위 DCP-T730DW vs 진짜 1위 캐논 G3910", root, ld) + "\n" + body
    (BASE / "printer" / "index.html").write_text(page, encoding="utf-8")
    return len(page)


# ==========================================================================
# 6. 콘택트렌즈 상세 페이지
# ==========================================================================
def contacts_item_html(m, r, pos):
    g = m["genrank"]
    ref = rank_entry("products-health-contacts", g["name"])
    prev = ref["previous_rank"] if ref else None
    sp = sparkline("products-health-contacts", g["name"])
    qty, unit = lens_texts(m, r, True)
    formula = lens_formula(m, r, True)
    p = m["price"]
    daily = m["replacement"] == "daily"
    repl_ko = "원데이" if daily else "한달용"
    price_txt = (
        f"{esc(p['item'])} — <b>{krw(p['price_krw'])}</b>"
        + (f" (소비자가 {krw(p['list_price_krw'])})" if p.get("list_price_krw") else "")
        + f" · {esc(p['basis'])}"
    )
    tags = [f'<span class="badge">{repl_ko} · {esc(m["pack"]["pack_label"])}</span>']
    kv = []
    kv.append(("계산식", f'<span class="formula" data-role="formula">{esc(formula)}</span>'))
    if daily:
        kv.append(("교체 주기", "원데이 — 1회 착용 후 폐기. 다목적 관리액이 필요 없습니다."))
    else:
        kv.append(("교체 주기", "한달용 — 매월 교체(36개월 × 양안 2개 = 72개 → 6매팩 12팩). 착용일수와 무관하게 매월 교체한다고 가정했습니다."))
    kv.append(("단가 기준", price_txt))
    if m.get("bulk_option"):
        b = m["bulk_option"]
        kv.append((
            "대용량 옵션",
            f'{esc(b["item"])} — {krw(b["price_krw"])} (소비자가 {krw(b["list_price_krw"])}) · '
            f'3년 ⌈2,190 ÷ {b["lenses_per_pack"]}⌉ = {b["packs_needed_3y"]}팩 × {krw(b["price_krw"])} = {krw(b["lens_cost_3y_krw"])} (개당 약 ₩1,122) · {esc(b["basis"])}',
        ))
    if not daily:
        kv.append((
            "관리액",
            f'포함 시 {esc(SOLUTION["item"])} {r["bottles"]}병 × {krw(SOLUTION["price_krw"])} = {krw(r["solCost"])} · 1병=1개월 가정(미확인), 제외 시 0원.',
        ))
    kv.append(("공식 출처", src_list_html(contact_source_ids(m), "../")))
    notes = list(m.get("notes", [])) + list(m.get("unverified_or_excluded", []))
    if notes:
        kv.append(("비고", '<ul class="ul-note">' + "".join(f"<li>{esc(x)}</li>" for x in notes) + "</ul>"))
    kv_html = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in kv)
    first = " li-first" if pos == 0 else ""
    stamp_hidden = "" if pos == 0 else " hidden"
    return f'''        <li class="ledger-item{first}" data-model="{esc(g['slug'])}">
          <div class="li-main">
            <div class="li-rank">
              <span class="rank-num" data-role="rank">{pos + 1}</span>
              <span class="stamp" data-role="stamp"{stamp_hidden}>진짜 유지비 1위</span>
            </div>
            <div class="li-model">
              <p class="li-kicker">GENRANK AI 추천 <b>#{g['rank']}</b> · 점수 {g['score']:.1f} <span class="move">{esc(move_text(g['rank'], prev))}</span></p>
              <h3 class="li-name">{esc(m['display_name_ko'])}</h3>
              <div class="li-tags">{''.join(tags)}</div>
              <figure class="spark">
                {sp['svg']}
                <figcaption class="spark-cap">{esc(sp['cap'])}</figcaption>
              </figure>
            </div>
            <div class="li-calc">
              <p class="qty" data-role="qty">{esc(qty)}</p>
              <p class="unit" data-role="unit">{esc(unit)}</p>
            </div>
            <div class="li-amount">
              <p class="amt" data-role="tco">{krw(r['cost'])}</p>
              <p class="per" data-role="per">하루 {krw(round(r['cost'] / r['days']))}</p>
            </div>
          </div>
          <details class="detail">
            <summary>계산식 · 공식 출처 · 가격 기준 펼치기</summary>
            <div class="detail-body">
              <dl class="kv">{kv_html}</dl>
            </div>
          </details>
        </li>'''


def contacts_js_data():
    models = []
    for m in CONTACT_MODELS:
        g = m["genrank"]
        d = {
            "id": g["slug"], "display": m["display_name_ko"], "short": lens_short(m),
            "genrankRank": g["rank"], "score": g["score"],
            "replacement": m["replacement"], "packSize": m["pack"]["lenses_per_pack"],
            "price": m["price"]["price_krw"],
        }
        if m.get("bulk_option"):
            b = m["bulk_option"]
            d["bulk"] = {"packSize": b["lenses_per_pack"], "price": b["price_krw"]}
        models.append(d)
    return {
        "daysPerYear": 365,
        "monthsPerYear": 12,
        "solution": {"price": SOLUTION["price_krw"], "perMonth": SOLUTION["monthly_usage"]["bottles_per_month"]},
        "models": models,
    }


def build_contacts():
    root = "../"
    cat_key = "products-health-contacts"
    rows = lens_rank([(m, lens_calc(m, 7, 3, True, False)) for m in CONTACT_MODELS])
    items = "\n".join(contacts_item_html(m, r, i) for i, (m, r) in enumerate(rows))
    by_name = {m["genrank"]["name"]: m for m in CONTACT_MODELS}
    r_oas = lens_calc(by_name["ACUVUE OASYS 1-Day with HydraLuxe"], 7, 3, True)
    r_vita = lens_calc(by_name["아큐브 비타"], 7, 3, True)
    diff = r_oas["cost"] - r_vita["cost"]
    ratio = r_oas["cost"] / r_vita["cost"]
    be_main, be_sub, w_star = lens_breakeven(rows, 7, 3, True)
    sol = SOLUTION

    title = "콘택트렌즈 3년 영수증 — AI 1위 원데이 vs 한달용, 손익분기 주 1.5일 | 고른 뒤 3년"
    desc = (
        "AI 추천 1위 아큐브 오아시스 1-Day는 3년 ₩2,628,000, 한달용 아큐브 비타(AI 10위)는 관리액을 넣어도 ₩564,000. "
        "주 착용일수·기간·관리액 포함 여부에 따라 순위와 손익분기가 바뀌는 콘택트렌즈 3년 영수증."
    )
    ld = {
        "@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
        "url": SITE_URL + "contacts/", "inLanguage": "ko-KR", "dateModified": COLLECTED,
        "isBasedOn": GENRANK_CAT + cat_key,
    }

    body = f'''{site_header(root, "contacts", cat_key)}
<main id="main" class="wrap">
  <nav class="breadcrumb" aria-label="현재 위치"><a href="{root}">고른 뒤 3년</a><span aria-hidden="true">/</span><span>콘택트렌즈</span></nav>
  <header class="page-hero">
    <p class="kicker">콘택트렌즈 · 양안 착용 기준 · GenRank {WEEK} 주차 · 공식 판매가 {COLLECTED} 확인</p>
    <h1 class="page-title">콘택트렌즈<br>3년 영수증</h1>
    <p class="page-deck">AI 추천 1위는 매일 버리는 원데이 렌즈(3년 {krw(r_oas['cost'])}). 한달용 아큐브 비타(AI 10위)는 관리액을 넣어도 <strong>{krw(r_vita['cost'])}</strong>으로 {ratio:.1f}배 쌉니다. 주 {w_star:.1f}일 이상 착용하면 한달용, 그보다 덜 쓰면 원데이가 이깁니다.</p>
    <p class="verdict" id="verdict" aria-live="polite">{lens_verdict(7, 3, True, False)}</p>
  </header>
  <noscript><div class="notice notice-info"><p>자바스크립트가 꺼져 있어 기본 조건(주 7일 · 3년 · 관리액 포함) 영수증을 보여드립니다.</p></div></noscript>
  <aside class="notice notice-info js-notice" id="js-notice" role="status" hidden><p id="js-notice-text"></p></aside>
  <div class="layout">
    <aside class="layout-side" aria-label="계산 조건">
      <section class="panel paper" aria-labelledby="cond-title">
        <h2 class="panel-title" id="cond-title">계산 조건 <small>CONDITIONS</small></h2>
        <div class="ctrl">
          <div class="ctrl-head"><label for="wear-days">주 착용일수</label><output id="wear-out" for="wear-days">주 7일 착용 (매일)</output></div>
          <input id="wear-days" type="range" min="1" max="7" step="1" value="7" aria-valuetext="주 7일">
          <div class="ticks" aria-hidden="true"><span>1일</span><span>2</span><span>3</span><span>4</span><span>5</span><span>6</span><span>7일</span></div>
        </div>
        <div class="ctrl">
          <div class="ctrl-head"><label for="years">사용 기간</label><output id="years-out" for="years">3년 · 1,095일</output></div>
          <input id="years" type="range" min="1" max="3" step="1" value="3" aria-valuetext="3년">
          <div class="ticks" aria-hidden="true"><span>1년</span><span>2년</span><span>3년</span></div>
        </div>
        <div class="ctrl">
          <label class="switch">
            <input id="solution" type="checkbox" checked>
            <span class="switch-ui" aria-hidden="true"></span>
            <span class="switch-text">한달용 다목적 관리액 포함
              <small>옵티프리 익스프레스 355mL(다이소몰 {krw(sol['price_krw'])})를 1병 = 1개월로 가정해 36개월 36병({krw(sol['cost_3y_krw'])})을 한달용 3종에 똑같이 더합니다. 원데이에는 넣지 않습니다.</small>
            </span>
          </label>
        </div>
        <div class="ctrl">
          <label class="switch">
            <input id="bulk90" type="checkbox">
            <span class="switch-ui" aria-hidden="true"></span>
            <span class="switch-text">알콘 데일리스 토탈원 90P 대용량 적용
              <small>30P({krw(40000)}) 대신 90P({krw(101000)} · 90매)를 적용합니다. 3년 25팩 {krw(2525000)}으로 내려갑니다.</small>
            </span>
          </label>
        </div>
        <div class="share-row">
          <button type="button" id="share-btn" class="btn btn-primary">영수증 공유하기</button>
          <p class="share-msg" id="share-msg" role="status" aria-live="polite"></p>
        </div>
      </section>
    </aside>
    <div class="layout-main">
      <aside class="notice notice-red" id="breakeven" aria-live="polite">
        <p class="section-label">BREAK-EVEN · 손익분기 역전</p>
        <p class="notice-title" id="be-main">{esc(be_main)}</p>
        <p id="be-sub">{esc(be_sub)}</p>
        <p class="fine">비교 기준: AI 추천 1위 원데이(아큐브 오아시스 1-Day) vs 최저가 한달용. 한달용은 착용일수와 무관하게 매월 교체(36개월 × 양안 2개 = 72개)로 계산했고, 원데이는 착용일수에 비례합니다.</p>
      </aside>

      <section aria-labelledby="ledger-title">
        <div class="ledger-head">
          <h2 class="ledger-title" id="ledger-title">3년 총비용 순위</h2>
          <p class="ledger-sub">양안 착용 · 같은 조건에서 3년 동안 드는 돈이 적은 순. 원데이는 착용일수에 비례하고, 한달용은 매월 교체 기준입니다.</p>
        </div>
        <ol class="ledger" id="ledger">
{items}
        </ol>
        <p class="fine">* 한달용 3종의 관리액은 1병 = 1개월 가정으로 36개월 36병({krw(sol['cost_3y_krw'])})을 동일하게 가산했습니다(제조사 공식 사용기간 문구 미확인). 원데이 2종은 관리액 0원입니다. 렌즈는 난시·다공점 포함 구분 없이 근시용 공개 예약 판매가 기준입니다.</p>
      </section>

{next_actions_html(root, cat_key)}

      <section class="ref-box" aria-labelledby="sol-title">
        <p class="section-label">ASSUMPTION · 관리액 가정</p>
        <h2 class="ref-title" id="sol-title">관리액 1병 = 1개월 가정</h2>
        <p>한달용 렌즈 3종에는 다목적 관리액 <a href="{esc(sol['source'] and SOURCES[sol['source']]['url'])}" target="_blank" rel="noopener noreferrer">{esc(sol['item'])}</a>(다이소몰 {krw(sol['price_krw'])})를 <b>1병 = 1개월</b>로 가정해 36병({krw(sol['cost_3y_krw'])})을 같은 금액으로 더했습니다. 이 가정은 제조사 공식 사용기간 문구가 아닌 계산 가정입니다(미확인). 개봉 후 사용기한·1회 사용량에 따라 실제 병 수는 달라집니다. 원데이 2종은 관리액이 필요 없어 0원입니다.</p>
        <p class="fine">{esc(sol['basis'])} · {esc(sol['monthly_usage']['assumption'])}</p>
      </section>

      <section class="ref-box" aria-labelledby="price-title">
        <p class="section-label">PRICE BASIS · 가격 기준</p>
        <h2 class="ref-title" id="price-title">가격은 안경원 공개 예약 판매가</h2>
        <p>콘택트렌즈는 의료기기로 온라인 판매가 불가해 안경원 공개 <b>예약 판매가(매장 수령·예약 기준)</b>를 사용했습니다. 각 모델 소비자가와 판매가 차이가 큽니다(예: 아큐브 비타 소비자가 ₩70,000 → 판매가 ₩32,000). 쿠폰·포인트·배송비는 반영하지 않았고, 검안·시력검사 등 안경원 상담 비용은 계산 범위 밖입니다.</p>
      </section>
    </div>
  </div>
</main>
{site_footer(root)}
{json_script(contacts_js_data())}
<script src="{root}assets/site.js"></script>
</body>
</html>
'''
    page = page_head("contacts", title, desc, "contacts/", "og-contacts.png", "콘택트렌즈 3년 영수증 — AI 1위 원데이 vs 한달용, 손익분기 주 1.5일", root, ld) + "\n" + body
    (BASE / "contacts" / "index.html").write_text(page, encoding="utf-8")
    return len(page)


# ==========================================================================
# 7. 방법론·출처·한계 페이지
# ==========================================================================
def build_method():
    root = "../"
    n_sources = len(SOURCES)
    rules = DS["calculation_rules"]
    ins = DS["insurance_reference"]
    sol = SOLUTION

    # 출처 그룹 (JSON 순서 그대로: CGM·요양비 16 / 프린터 27 / 콘택트렌즈 7)
    sids = list(SOURCES.keys())
    groups = [
        ("01", "연속혈당측정기(CGM) · 요양비", sids[:16]),
        ("02", "프린터 · 스캐너", sids[16:43]),
        ("03", "콘택트렌즈", sids[43:]),
    ]
    groups_html = []
    for gno, gname, gsids in groups:
        lis = []
        for sid in gsids:
            s = SOURCES[sid]
            lis.append(f'''          <li class="source-item anchor-flash" id="s-{sid}">
            <span class="src-no" aria-hidden="true"></span>
            <div>
              <p class="src-label"><a href="{esc(s['url'])}" target="_blank" rel="noopener noreferrer">{esc(s['label'])}</a></p>
              <p class="src-meta">{esc(KIND_KO.get(s['kind'], s['kind']))} · 확인일 {esc(s['verified_date'])} · {esc(host_of(s['url']))}</p>
              <p class="src-ev">{esc(s['evidence'])}</p>
              <span class="src-url">{esc(s['url'])}</span>
            </div>
          </li>''')
        groups_html.append(
            f'        <h3 class="source-group-title">{gno} · {esc(gname)} — {len(gsids)}건</h3>\n'
            '        <ol class="source-list">\n' + "\n".join(lis) + '\n        </ol>'
        )
    groups_html = "\n".join(groups_html)

    unverified_rows = [
        ("CGM", "바로잰 Fit 보정용 혈당측정기·혈당검사지", "별도·미확인 (0원 아님)",
         "한독 공식몰 단일 가격·보정 1회당 검사지 수량이 공식 출처로 확인되지 않음(null). 참고: 닥다몰 바로잰2 시험지 100매 판매가 23,000원(검색 결과, 계산 미반영)."),
        ("CGM", "요양비 지급률·본인부담", "계산 미반영",
         "별표 5·6 지급률 세부 수치를 이번 조사에서 판독하지 않음. 일당 기준금액(1형 성인 10,000원·19세 미만 11,000원)만 참고 표시. 대리청구 페이지의 리브레 2 판매총액 100,000원·예상 본인부담 10/20/30%는 참고값."),
        ("CGM", "덱스콤 G7 센서 유예기간 12시간", "미반영(보수적)", "공식 안내의 사용 10일 후 추가 12시간 유예를 계산에 넣지 않고 10일만 반영."),
        ("CGM", "바로잰 Fit 부착 테이프·알코올솜", "추가 비용 없음", "제품 구성에 포함(어플리케이터·센서 테이프·알코올솜)이라 추가 비용 없음."),
        ("프린터", "캐논 G3910 동봉 잉크 정량 여부", "가정 + 보수적 대안 병기",
         "동봉 잉크가 정품 1병 정량인지 문구 미확인 → 동봉 잉크 차감 없이 계산한 대안을 함께 기록(월 100장 221,186원·월 300장 285,557원)."),
        ("프린터", "자동 노즐·헤드 청소 잉크", "제외(미확인)", "출력매수에 포함되지 않는 소모, 수치 미확인(브라더·엡손)."),
        ("프린터", "삼성 SL-M2030W 드럼 등 기타 소모품", "제외(null)", "별도 드럼 미확인(토너 일체형 카트리지 구조)."),
        ("프린터", "삼성 SL-M2030W 본체 가격", "다나와 최저가 기준", "삼성 공식몰 판매가 페이지 미확인. 컴퓨존 판매가 228,800원 참고. 2026-12-29 갱신 최저가 158,900원."),
        ("프린터", "엡손 L3256 잉크 가격", "컴퓨존 판매가", "엡손 공식몰의 잉크 자체 판매가를 확인하지 못해 판매점(컴퓨존) 판매가 사용."),
        ("프린터", "캐논 G3910 잉크 가격", "캐논공식판매 판매가", "캐논 공식몰 가격 미확인 → 캐논공식판매 판매가 15,020원(정가 19,580원) 사용."),
        ("프린터", "SELPHY 배터리 팩 NB-CP2LI", "제외(가격 미확인)", "별매, 가정용 상시 전원 기준 불필요."),
        ("프린터", "SELPHY 용지 카세트 PCP-CP400", "추가 비용 없음", "CP1500 본체 기본 동봉(RP-108에는 미포함)."),
        ("프린터", "RP-108 출력매수 ‘최대 108매’", "제조사·판매처 표기", "ISO 문서 출력매수가 아님."),
        ("프린터", "브라더 출력매수 기준", "브라더 자체 방식", "브라더 Test Pattern ISO/IEC 24712 기준(ISO/IEC 24711 근거 아님)."),
        ("콘택트렌즈", "관리액 1병 = 1개월", "계산 가정(미확인)", "제조사 공식 사용기간 문구 미확인. 개봉 후 사용기한·1회 사용량에 따라 실제 병 수 달라짐."),
        ("콘택트렌즈", "가격 기준", "안경원 공개 예약 판매가", "의료기기로 온라인 판매 불가→ 매장 수령·예약 기준. 소비자가와 차이 큼. 쿠폰·포인트·배송비 미반영, 검안·상담 비용 제외."),
        ("콘택트렌즈", "한달용 교체 주기", "매월 교체 가정", "착용일수와 무관하게 36개월 × 양안 2개 = 72개로 계산."),
        ("공통", "배송비·쿠폰·카드 할인·이벤트 증정", "미반영", "표시 판매가 기준(가격은 2026-12-30 열람 페이지 기준)."),
        ("공통", "요양비 지원액", "미차감", "3년 TCO는 비급여 공식 판매가 기준."),
    ]
    uv_rows_html = "".join(
        f'            <tr><td>{esc(a)}</td><td>{esc(b)}</td><td>{esc(c)}</td><td>{esc(d)}</td></tr>' for a, b, c, d in unverified_rows
    )

    title = "계산식·출처·한계 — 고른 뒤 3년: 진짜 유지비 1위 방법론"
    desc = (
        "3년 총비용(TCO) 계산식 4가지와 공식 출처 50건 전체 목록, 미확인·제외 항목, 한계와 면책, AI 도구 사용 범위. "
        f"GenRank.com 한국 인덱스 {WEEK} 주차 · 가격 2026-12-30 확인 · 독립 재계산 오류 0건."
    )
    ld = {
        "@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
        "url": SITE_URL + "method/", "inLanguage": "ko-KR", "dateModified": COLLECTED, "isBasedOn": GENRANK_BASE,
    }

    cat_models = {
        "products-health-monitors": CGM_MODELS,
        "products-electronics-printers": PRINTER_ALL,
        "products-health-contacts": CONTACT_MODELS,
    }

    def scope_items(cat_key):
        parts = []
        for m in cat_models[cat_key]:
            g = m["genrank"]
            parts.append(f"#{g['rank']} {esc(g['name'])}")
        return " · ".join(parts)

    body = f'''{site_header(root, "method", None)}
<main id="main" class="wrap">
  <nav class="breadcrumb" aria-label="현재 위치"><a href="{root}">고른 뒤 3년</a><span aria-hidden="true">/</span><span>방법론·출처</span></nav>
  <header class="page-hero">
    <p class="kicker">METHOD · 계산식 · 출처 {n_sources}건 · 한계 · 면책</p>
    <h1 class="page-title">계산식·출처·한계</h1>
    <p class="page-deck">이 사이트의 모든 숫자가 어떻게 나왔는지, 확인한 공식 출처 {n_sources}건과 확인하지 못한 항목을 그대로 공개합니다. 확인하지 못한 비용은 0원으로 적지 않았습니다.</p>
  </header>

  <section class="section" aria-labelledby="overview-title">
    <div class="section-head"><div><p class="section-label">DATA · 데이터 개요</p><h2 class="section-title" id="overview-title">데이터 개요</h2></div></div>
    <dl class="meta-dl">
      <dt>출처</dt><dd>GenRank.com 한국 인덱스 {WEEK} 주차 (방법론 v{DS['meta']['genrank_methodology_version']}) — <a href="{GENRANK_BASE}" target="_blank" rel="noopener noreferrer">www.genrank.com/ko-kr</a> · 가격·교체 주기는 공식 판매처·제조사 페이지 {COLLECTED} 직접 확인</dd>
      <dt>수집 기준일</dt><dd>{COLLECTED}</dd>
      <dt>범위</dt><dd>3개 카테고리 · {len(CGM_MODELS) + len(PRINTER_ALL) + len(CONTACT_MODELS)}개 모델 (연속혈당측정기 {len(CGM_MODELS)} · 프린터 {len(PRINTER_ALL)} · 콘택트렌즈 {len(CONTACT_MODELS)})</dd>
      <dt>기간</dt><dd>3년 = 1,095일 = 36개월 (선택 기간 1·2·3년, 프린터 월 출력량 50~500장, 주 착용일수 1~7일)</dd>
      <dt>통화·가격</dt><dd>대한민국 원(KRW) · 부가세 포함 · 배송비·쿠폰·카드 할인·이벤트 증정 미반영</dd>
      <dt>공식 출처</dt><dd>{n_sources}건 — 모두 URL·확인일({COLLECTED})·근거 문구 기록</dd>
      <dt>검증</dt><dd>독립 재계산(<a href="../verify.py">verify.py</a>)으로 계산값 20개·순위표 4개·GenRank 순위·출처 {n_sources}건 대조 — 오류 0건 · 경고 0건</dd>
      <dt>사용 API</dt><dd>GenRank API v2를 <span class="mono">fetch_genrank.py</span>가 <span class="mono">urllib.request</span>로 직접 호출: <span class="mono">GET /categories?language=ko&amp;limit=1000</span> · <span class="mono">GET /categories/{{key}}/rankings?language=ko</span> · <span class="mono">GET /categories/{{key}}/history?language=ko&amp;weeks=11&amp;top=15</span> (한국 3개 카테고리) — API 키는 금고·Repository secret의 <span class="mono">GENRANK_API_KEY</span> 환경변수에서만 읽고 저장소에 포함하지 않음</dd>
      <dt>갱신 구조</dt><dd><span class="mono">python3 build.py --refresh</span> → <span class="mono">fetch_genrank.py</span>가 API v2 응답을 받아 <span class="mono">data/</span>의 JSON<small>(rank·hist·categories)</small>을 원자적으로 교체 → <span class="mono">build.py</span>가 정적 HTML 재생성. 주간 자동 갱신은 <span class="mono">ci/refresh-data.yml</span> Actions 템플릿을 <span class="mono">.github/workflows/refresh-data.yml</span>로 두면 매주 월요일 06:00 KST에 같은 과정을 자동 실행·커밋합니다. 브라우저 런타임에는 API 키가 없어 사이트가 직접 외부 API를 호출하지 않습니다.</dd>
    </dl>
  </section>

  <section class="section" aria-labelledby="formula-title">
    <div class="section-head"><div><p class="section-label">FORMULAS · 계산식</p><h2 class="section-title" id="formula-title">카테고리별 계산식</h2></div></div>
    <div class="method-grid">
      <article class="formula-card">
        <h3>연속혈당측정기(CGM)</h3>
        <p>필요 센서 수 = ⌈기간 일수 ÷ 공식 착용일수⌉. 비용 = 필요 센서 수 × 센서 1개 판매가.</p>
        <span class="formula">⌈1,095일 ÷ 10일⌉ = 110개 (덱스콤 G7) · ⌈1,095 ÷ 14⌉ = 79개 (리브레 2) · ⌈1,095 ÷ 15⌉ = 73개 (케어센스 에어·바로잰 Fit)</span>
        <p>꾸러미(다개입)를 켜면 개당 단가가 가장 낮은 공식 꾸러미를 최대한 채우고 넘은 수량은 단품가로 계산합니다. 예: 리브레 2 스마트 패키지(7개 ₩646,800) 11팩 + 싱글 2개 = ₩7,323,800. 케어센스 에어 6개(90일 ₩450,000) 12팩 + 1개 = ₩5,485,000.</p>
        <p>요양비 기준금액(1형 성인 {krw(ins['daily_benchmark_krw']['type1_all_others'])}/일 · 19세 미만 {krw(ins['daily_benchmark_krw']['type1_under19'])}/일)은 참고로만 표시하고 비급여 판매가에서 차감하지 않았습니다. 바로잰 Fit은 보정 비용 미확인(null) → 센서 가격만 계산하고 “별도·미확인”으로 표시합니다.</p>
      </article>
      <article class="formula-card">
        <h3>프린터 — 문서</h3>
        <p>3년 총매수 = 월 출력량 × 36개월. 3년 비용 = 본체 + 잉크(토너)비.</p>
        <span class="formula">잉크비 = Σ색상 max(0, 총매수 − 동봉 잉크 커버 매수) ÷ 공식 출력매수 × 병 판매가 (원 단위 반올림)</span>
        <p>모든 페이지가 4색을 쓰는 복합 문서 1장 기준이며 흑백 전용 문서는 더 저렴합니다. ‘동봉 잉크 포함’을 끄면 동봉 커버를 0으로 보는 보수적 계산입니다. 공식 출력매수는 ISO/IEC 24712 기준(브라더는 자체 방식, ISO/IEC 24711 근거 아님).</p>
        <p>삼성 SL-M2030W(흑백 레이저): (총매수 − 번들 토너 500매) ÷ 1,000매 × {krw(108000)}. 대용량 MLT-K200L(1,500매 {krw(142000)}) 대안을 함께 표시합니다.</p>
      </article>
      <article class="formula-card">
        <h3>프린터 — 사진 (별도 영수증)</h3>
        <p>월 20장 사진 × 36개월 = 720장. 세트 단위 구매로 올림 계산합니다.</p>
        <span class="formula">필요 세트 = ⌈720장 ÷ 108매⌉ = 7세트. 3년 비용 = ₩207,000 + 7 × ₩39,000 = ₩480,000</span>
        <p>비례 계산 참고값은 ₩260,000. RP-108 ‘최대 108매’는 제조사·판매처 표기로 ISO 문서 출력매수가 아닙니다. 용지 카세트는 본체 기본 동봉, 배터리 팩은 가정용 상시 전원 기준 제외(가격 미확인).</p>
      </article>
      <article class="formula-card">
        <h3>콘택트렌즈</h3>
        <p>양안 착용, 원데이는 착용일수에 비례, 한달용은 착용일수와 무관하게 매월 교체로 가정합니다.</p>
        <span class="formula">원데이 = ⌈기간 일수 × (주 착용일수 ÷ 7) × 양안 2개 ÷ 팩 수량⌉ × 팩 판매가</span>
        <span class="formula">한달용 = (기간 개월 × 양안 2개 ÷ 6매) × 팩 판매가 + 관리액(기간 개월 × 1병 × {krw(sol['price_krw'])})</span>
        <p>3년 매일 착용 기준: 원데이 2,190개(30매 73팩), 한달용 72개(6매 12팩). 관리액 1병 = 1개월은 계산 가정입니다(제조사 공식 문구 미확인). 알콘 데일리스 토탈원은 90P({krw(101000)}) 대용량 옵션을 켤 수 있습니다(3년 25팩 ₩2,525,000).</p>
      </article>
    </div>
  </section>

  <section class="section" aria-labelledby="scope-title">
    <div class="section-head"><div><p class="section-label">SCOPE · 계산 범위</p><h2 class="section-title" id="scope-title">어떤 모델을 계산했나</h2></div></div>
    <p class="section-deck">각 카테고리 상위 15위 중 소모품·교체 주기가 명확하고 공식 판매가를 확인할 수 있는 모델만 골랐습니다. 15위 밖 모델과 다른 품목은 계산하지 않았습니다.</p>
    <dl class="meta-dl" style="margin-top:14px">
      <dt>가정용 건강 측정기기</dt><dd>연속혈당측정기 {len(CGM_MODELS)}종 — {scope_items('products-health-monitors')}</dd>
      <dt>프린터 및 스캐너 — 문서</dt><dd>{len(PRINTER_DOC)}종 — {scope_items('products-electronics-printers').split(' · 캐논 SELPHY CP1500')[0]}</dd>
      <dt>프린터 및 스캐너 — 사진</dt><dd>1종 — #1 캐논 SELPHY CP1500 (포토프린터, 별도 영수증)</dd>
      <dt>콘택트렌즈</dt><dd>{len(CONTACT_MODELS)}종 — {scope_items('products-health-contacts')}</dd>
    </dl>
  </section>

  <section class="section" aria-labelledby="unverified-title">
    <div class="section-head"><div><p class="section-label">UNVERIFIED · 미확인·제외</p><h2 class="section-title" id="unverified-title">확인하지 못한 항목과 처리</h2></div></div>
    <div class="table-scroll">
      <table class="data-table">
        <thead><tr><th scope="col">구분</th><th scope="col">항목</th><th scope="col">처리</th><th scope="col">사유</th></tr></thead>
        <tbody>
{uv_rows_html}
        </tbody>
      </table>
    </div>
  </section>

  <section class="section" aria-labelledby="sources-title">
    <div class="section-head"><div><p class="section-label">SOURCES · 공식 출처 전체</p><h2 class="section-title" id="sources-title">공식 출처 {n_sources}건 전체 목록</h2><p class="section-deck">모든 출처는 {COLLECTED}에 직접 열람했고, 각 항목에 가격·사양 근거 문구를 그대로 적었습니다. 링크를 누르면 원문 판매·제품 페이지로 이동합니다.</p></div></div>
{groups_html}
  </section>

  <section class="section" aria-labelledby="verify-title">
    <div class="section-head"><div><p class="section-label">VERIFY · 검증과 재현</p><h2 class="section-title" id="verify-title">검증·재현 방법</h2></div></div>
    <div class="two-col">
      <div>
        <p><a href="../verify.py">verify.py</a>가 <span class="mono">data/tco_verified_sources.json</span>을 독립적으로 다시 계산해 <span class="mono">data/tco_calc_results.json</span>과 대조합니다. 검증 항목: ① 출처 {n_sources}건 모두 URL·확인일({COLLECTED})·근거 보유 ② 모델의 GenRank 순위·이름·slug·점수가 {WEEK} 주차 순위 파일과 일치 ③ 카테고리별 3년 TCO 재계산값과 저장값 일치(계산값 20개·순위표 4개) ④ 확인 못 한 비용(null)에 미확인 사유 부착, 0원 대체 없음 ⑤ 결과 요약표와 재계산 순위 일치.</p>
        <p class="verdict" style="margin-top:14px">검증 결과: <b>오류 0건 · 경고 0건</b> (<span class="mono">data/tco_calc_results.json</span>의 <span class="mono">ok: true</span>).</p>
      </div>
      <div>
        <p>빌드: <span class="mono">python3 build.py</span> → 정적 HTML·사이트맵·robots 생성(데이터는 <span class="mono">data/</span>의 JSON만 읽음). 갱신: <span class="mono">GENRANK_API_KEY=... python3 build.py --refresh</span> → <span class="mono">fetch_genrank.py</span>가 GenRank API v2를 호출해 <span class="mono">data/</span> 스냅샷을 다시 쓴 뒤 빌드.</p>
        <p>로컬 미리보기: <span class="mono">python3 -m http.server 8000</span> 후 <span class="mono">http://localhost:8000/</span>.</p>
        <p>GenRank API v2 응답 스냅샷: <span class="mono">data/rank_products-*.json</span>({WEEK} 주차 순위), <span class="mono">data/hist_products-*.json</span>(최근 10~11주 히스토리), <span class="mono">data/categories_ko.json</span>(카테고리 목록). API 키는 어디에도 저장되어 있지 않으며 빌드가 키 접두사 패턴을 자동 검사합니다.</p>
        <p>오류 처리: <span class="mono">fetch_genrank.py</span>는 HTTP 오류·빈 응답·형식 오류가 나면 그 파일의 기존 스냅샷을 그대로 두고 실패를 알립니다(종료코드 1). 사이트는 데이터가 비거나 계산이 실패하면 정적 기본 영수증을 유지한 채 안내 문구를 표시합니다.</p>
      </div>
    </div>
  </section>

  <section class="section" aria-labelledby="limits-title">
    <div class="section-head"><div><p class="section-label">LIMITS · 한계와 면책</p><h2 class="section-title" id="limits-title">한계와 면책</h2></div></div>
    <ul class="principles">
      <li><b>AI 추천 순위는 품질·판매 순위가 아닙니다.</b> GenRank.com 순위는 여러 AI 서비스가 같은 질문에 답한 내용에서 브랜드가 추천·언급된 정도를 점수화한 지수입니다. 제품의 품질·내구성·안전성·판매량을 보장하지 않습니다.</li>
      <li><b>가격은 {COLLECTED} 확인 시점 기준입니다.</b> 공개 판매가가 변동하거나 판매처·프로모션에 따라 달라질 수 있습니다.</li>
      <li><b>3년 총비용은 명시된 가정 아래의 계산값입니다.</b> 사용 기간·월 출력량·주 착용일수·관리액 포함 여부 등 조건을 바꾸면 결과가 달라집니다.</li>
      <li><b>의료기기·의약품 관련 내용은 정보 제공 목적입니다.</b> 의사·약사·안경사 등 전문가의 진단·처방을 대신하지 않습니다.</li>
      <li><b>이 사이트는 GenRank.com과 별개로 제작된 공모전 출품작입니다.</b> GenRank.com의 공식 입장이 아니며, 데이터 인용 시 “출처: GenRank.com”을 표기합니다.</li>
      <li><b>추적 스크립트·쿠키·외부 광고가 없습니다.</b> 외부 링크는 모두 새 창으로 열립니다.</li>
    </ul>
  </section>

  <section class="section" aria-labelledby="ai-title">
    <div class="section-head"><div><p class="section-label">AI TOOLS · AI 도구 사용 범위</p><h2 class="section-title" id="ai-title">AI 도구 사용 범위</h2></div></div>
    <ul class="principles">
      <li><b>데이터 수집</b> — GenRank API v2 호출은 <span class="mono">fetch_genrank.py</span>가 서버 측(빌드·GitHub Actions)에서 <span class="mono">urllib.request</span>로 수행하며(API 키는 저장소 밖 금고·Repository secret의 환경변수에만 보관), 응답 스냅샷을 <span class="mono">data/</span>에 저장합니다. 가격·교체 주기·출력매수는 {COLLECTED}에 공식 판매처·제조사 페이지를 직접 열어 기록했고, AI가 가격을 추정해 넣은 값은 없습니다.</li>
      <li><b>제작</b> — 정적 생성 스크립트(build.py)와 문구 초안은 AI 어시스턴트의 도움으로 작성했습니다. 화면의 모든 숫자는 <span class="mono">data/</span>의 JSON에서만 생성되며, 출처를 확인하지 못한 값은 0원으로 바꾸지 않고 null·“별도·미확인”으로 표기했습니다.</li>
      <li><b>검증</b> — 계산 결과는 독립 재계산 스크립트(verify.py)로 다시 대조했고 오류 0건을 확인했습니다.</li>
    </ul>
  </section>
</main>
{site_footer(root)}
<script src="{root}assets/site.js"></script>
</body>
</html>
'''
    page = page_head("method", title, desc, "method/", "og-image.png", "계산식·출처·한계 — 고른 뒤 3년: 진짜 유지비 1위", root, ld) + "\n" + body
    (BASE / "method" / "index.html").write_text(page, encoding="utf-8")
    return len(page)


# ==========================================================================
# 8. 사이트맵 · robots · 폰트 서브셋 · 메인
# ==========================================================================
def write_sitemap_robots():
    pages = [("", "1.0", "weekly"), ("cgm/", "0.9", "weekly"), ("printer/", "0.9", "weekly"), ("contacts/", "0.9", "weekly"), ("method/", "0.6", "monthly")]
    urls = "\n".join(
        f'  <url><loc>{SITE_URL}{path}</loc><lastmod>{COLLECTED}</lastmod><changefreq>{freq}</changefreq><priority>{prio}</priority></url>'
        for path, prio, freq in pages
    )
    (BASE / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + "\n</urlset>\n", encoding="utf-8"
    )
    (BASE / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}sitemap.xml\n", encoding="utf-8"
    )
    (BASE / ".nojekyll").write_text("", encoding="utf-8")


def collect_chars(html_pages):
    chars = set(string.ascii_letters + string.digits + string.punctuation + " ")
    chars |= set("₩→←↑↓▲▼·•※×÷⌈⌉−–—…“”‘’「」『』§©")
    for p in html_pages:
        t = re.sub(r"<script\b.*?</script>", " ", p, flags=re.S | re.I)
        t = re.sub(r"<style\b.*?</style>", " ", t, flags=re.S | re.I)
        t = re.sub(r"<[^>]+>", " ", t)
        t = html.unescape(t)
        chars |= set(t)
    for extra in [ASSETS / "site.js", ASSETS / "site.css"]:
        if extra.exists():
            chars |= set(extra.read_text(encoding="utf-8"))
    for c in "\n\r\t":
        chars.discard(c)
    return "".join(sorted(chars))


def subset_fonts(text):
    font_dir = Path(os.environ.get("RC_FONT_DIR", "/usr/share/fonts/pickle-hwp"))
    fonts = {
        "noto-serif-sub.woff2": "NotoSerifCJKkr-Regular.ttf",
        "noto-sans-sub.woff2": "NotoSansCJKkr-Regular.ttf",
        "noto-mono-sub.woff2": "NotoSansMonoCJKkr-Regular.ttf",
    }
    try:
        from fontTools import subset
    except Exception as e:  # pragma: no cover
        print("  [font] fontTools 없음 — 서브셋 건너뜀:", e)
        return
    out_dir = ASSETS / "fonts"
    out_dir.mkdir(parents=True, exist_ok=True)
    for out_name, src_name in fonts.items():
        src = font_dir / src_name
        if not src.exists():
            print(f"  [font] 원본 없음({src}) — {out_name} 건너뜀 (RC_FONT_DIR 로 지정 가능)")
            continue
        opts = subset.Options()
        opts.flavor = "woff2"
        opts.name_IDs = [1, 2, 3, 4, 6]
        opts.name_languages = [0x409]
        opts.notdef_outline = True
        font = subset.load_font(str(src), opts)
        ss = subset.Subsetter(options=opts)
        ss.populate(text=text)
        ss.subset(font)
        out_path = out_dir / out_name
        subset.save_font(font, str(out_path), opts)
        print(f"  [font] {out_name}: {out_path.stat().st_size:,} bytes ({len(text):,} chars)")


def main():
    refresh = "--refresh" in sys.argv[1:]
    refresh_ok = True
    if refresh:
        print("GenRank API v2 갱신(fetch_genrank.py) — API 키는 환경변수 GENRANK_API_KEY에서만 읽습니다.")
        rc = subprocess.run([sys.executable, str(BASE / "fetch_genrank.py")], cwd=str(BASE)).returncode
        refresh_ok = rc == 0
        if not refresh_ok:
            print("[refresh] GenRank API 갱신 실패 — 기존 data/ 스냅샷을 그대로 사용해 빌드를 계속합니다.", file=sys.stderr)
    print("빌드 시작:", BASE)
    sizes = {}
    sizes["index.html"] = build_landing()
    sizes["cgm/index.html"] = build_cgm()
    sizes["printer/index.html"] = build_printer()
    sizes["contacts/index.html"] = build_contacts()
    sizes["method/index.html"] = build_method()
    write_sitemap_robots()
    print("페이지 생성:")
    for k, v in sizes.items():
        print(f"  {k}: {v:,} bytes")
    html_pages = [
        (BASE / "index.html").read_text(encoding="utf-8"),
        (BASE / "cgm" / "index.html").read_text(encoding="utf-8"),
        (BASE / "printer" / "index.html").read_text(encoding="utf-8"),
        (BASE / "contacts" / "index.html").read_text(encoding="utf-8"),
        (BASE / "method" / "index.html").read_text(encoding="utf-8"),
    ]
    print("폰트 서브셋:")
    subset_fonts(collect_chars(html_pages))
    # 비밀값 검증 (API 키 접두사는 소스에 리터럴로 적지 않고 조합해 검사; 환경변수에 키가 있으면 그 값도 대조)
    needle = "gr" + "k_"
    env_key = (os.environ.get("GENRANK_API_KEY") or "").strip()
    scan_exts = (".html", ".js", ".css", ".json", ".xml", ".txt", ".md", ".py", ".yml", ".yaml")
    leak = []
    for p in list(BASE.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in scan_exts:
            continue
        if ".git" in p.parts:
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        hit = needle in txt or (bool(env_key) and len(env_key) >= 8 and env_key in txt)
        if hit and "build.py" not in p.name:
            leak.append(str(p.relative_to(BASE)))
    print("비밀값 검사(API 키 접두사·환경변수 값):", "누출 0건" if not leak else f"누출 발견! {leak}")
    if leak:
        return 1
    print("빌드 완료.")
    return 0 if refresh_ok else 1


if __name__ == "__main__":
    sys.exit(main())
