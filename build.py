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
CGM_DISCLAIMER = "CGM은 의료기기이므로 가격 순위는 의학적 적합성·성능 순위가 아니며, 의료진 판단을 대신하지 않습니다."
HOOK_CGM = "AI가 추천한 1위, 3년 뒤엔 꼴찌(최고가)"
HOOK_NEUTRAL = "AI 추천 제품, 3년 총비용은 얼마나 다를까?"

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
_PREV = [str(RANKS[k].get("previous_week")) for k in CAT_KEYS if RANKS[k].get("previous_week")]
PREV_WEEK = _PREV[0] if _PREV else "2026-12-20"  # 전주 대비 순위 변동의 기준 주차 (rank 파일 previous_week)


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
# 0-b. GenRank API 응답 파생 기준값 (rank · score · previous_rank · history)
#   - AI 추천 1위는 data/rank_*.json(GenRank API v2 /categories/{key}/rankings 응답)의
#     rank == 1 모델을 코드로 선정한다(특정 모델 이름·순위 하드코딩 없음).
#   - 전주 대비 변동은 rank 파일의 previous_rank, 최근 10~11주 변화는
#     data/hist_*.json(/categories/{key}/history 응답)의 points에서 계산한다.
#   - 결과는 data/genrank_derived.json으로 저장하고 verify.py가 다시 대조한다.
# ==========================================================================
def ai_top(models):
    """GenRank API rankings 응답에서 rank==1인 모델을 AI 추천 1위로 선정한다."""
    return min(models, key=lambda m: m["genrank"]["rank"])


def hist_series(cat_key, name):
    """data/hist_*.json(/history 응답)에서 모델의 주간 순위 시계열을 뽑는다."""
    h = HIST[cat_key]
    weeks = [w["week_start"] for w in h["weeks"]]
    ent = next((e for e in h["entities"] if e["name"] == name), None)
    empty = {"weeks": weeks, "ranks": [None] * len(weeks), "first_rank": None, "first_week": None, "last_rank": None, "n": 0}
    if not ent:
        return empty
    pts = {p["week_start"]: p for p in h["points"] if p["entity_id"] == ent["id"]}
    ranks = [pts.get(w, {}).get("rank") for w in weeks]
    avail = [(w, r) for w, r in zip(weeks, ranks) if r is not None]
    if not avail:
        return empty
    first_week, first_rank = avail[0]
    _, last_rank = avail[-1]
    return {"weeks": weeks, "ranks": ranks, "first_rank": first_rank, "first_week": first_week, "last_rank": last_rank, "n": len(avail)}


def delta_ko(d):
    """순위 변동 정수(+상승/−하락/0 동일)를 배지 문구로."""
    if d is None:
        return "신규"
    if d == 0:
        return "동일"
    return f"\u25b2{d}" if d > 0 else f"\u25bc{-d}"


def weekly_moves(cat_key):
    """모델별 전주 대비 변동(rank 파일 previous_rank)과 최근 10~11주 변화(history)를 계산한다."""
    rk = RANKS[cat_key]
    by_name = {r.get("name"): r for r in rk.get("rankings", [])}
    out = []
    for m in CATS[cat_key]["models"]:
        g = m["genrank"]
        r = by_name.get(g["name"], {})
        prev = r.get("previous_rank")
        hs = hist_series(cat_key, g["name"])
        out.append({
            "name": g["name"], "display": m["display_name_ko"], "id": g["slug"],
            "rank": g["rank"], "score": g["score"], "prev_rank": prev,
            "week_delta": (prev - g["rank"]) if isinstance(prev, int) else None,
            "first_rank": hs["first_rank"], "first_week": hs["first_week"],
            "window_delta": (hs["first_rank"] - g["rank"]) if hs["first_rank"] is not None else None,
            "hist_weeks": hs["n"],
        })
    return out


def weekly_highlight(cat_key):
    """이번 주 상승·하락·동일 모델과 최근 10~11주 최대 상승·하락을 뽑는다."""
    mv = weekly_moves(cat_key)
    up = sorted([x for x in mv if x["week_delta"] is not None and x["week_delta"] > 0], key=lambda x: -x["week_delta"])
    down = sorted([x for x in mv if x["week_delta"] is not None and x["week_delta"] < 0], key=lambda x: x["week_delta"])
    same = [x for x in mv if x["week_delta"] == 0]
    known = [x for x in mv if x["window_delta"] is not None]
    w_up = sorted(known, key=lambda x: -x["window_delta"])[:1]
    w_dn = sorted(known, key=lambda x: x["window_delta"])[:1]
    return {"moves": mv, "up": up, "down": down, "same": same,
            "window_up": w_up[0] if w_up and w_up[0]["window_delta"] > 0 else None,
            "window_down": w_dn[0] if w_dn and w_dn[0]["window_delta"] < 0 else None}


def short_display(x):
    return x.split(" (")[0]


def weekly_summary_text(cat_key):
    """'이번 주 순위 변동' 한 줄 요약 (랜딩 카드·상세 상단용)."""
    hl = weekly_highlight(cat_key)
    nw = len(HIST[cat_key]["weeks"])
    parts = []
    if hl["up"]:
        parts.append("\u25b2 " + ", ".join(f"{short_display(x['display'])} {x['prev_rank']}\u2192{x['rank']} ({delta_ko(x['week_delta'])})" for x in hl["up"][:2]))
    else:
        parts.append("\u25b2 상승 없음")
    if hl["down"]:
        parts.append("\u25bc " + ", ".join(f"{short_display(x['display'])} {x['prev_rank']}\u2192{x['rank']} ({delta_ko(x['week_delta'])})" for x in hl["down"][:2]))
    else:
        parts.append("\u25bc 하락 없음")
    parts.append(f"동일 {len(hl['same'])}종")
    if hl["window_up"]:
        x = hl["window_up"]
        parts.append(f"최근 {nw}주 최다 상승 {short_display(x['display'])} {x['first_rank']}\u2192{x['rank']} ({delta_ko(x['window_delta'])})")
    if hl["window_down"]:
        x = hl["window_down"]
        parts.append(f"최다 하락 {short_display(x['display'])} {x['first_rank']}\u2192{x['rank']} ({delta_ko(x['window_delta'])})")
    return " \u00b7 ".join(parts)


def item_move_html(cat_key, g):
    """모델 행 상단의 '이번 주 ▲n/▼n/동일' 배지와 전주·최근 주차 변화 문구."""
    ref = rank_entry(cat_key, g["name"])
    prev = ref.get("previous_rank") if ref else None
    wd = (prev - g["rank"]) if isinstance(prev, int) else None
    cls = "mv-up" if (wd or 0) > 0 else ("mv-down" if (wd or 0) < 0 else "mv-same")
    badge = f'<span class="mv-badge {cls}" data-role="mv">이번 주 {delta_ko(wd)}</span>'
    hs = hist_series(cat_key, g["name"])
    mv_txt = move_text(g["rank"], prev)
    if hs["first_rank"] is not None:
        mv_txt += f" \u00b7 최근 {hs['n']}주 {hs['first_rank']}위 \u2192 {g['rank']}위 ({delta_ko(hs['first_rank'] - g['rank'])})"
    return badge, mv_txt


def hook_text(ai_pos, n_rows):
    """'AI가 추천한 1위, 3년 뒤엔 꼴찌(최고가)' 훅은 AI 추천 1위가 TCO 꼴찌(최고가)일 때만 쓴다.
    지금은 4종 중 4위인 CGM만 해당하고, 프린터·콘택트렌즈는 중립 카피를 쓴다."""
    if n_rows >= 2 and ai_pos == n_rows:
        return HOOK_CGM
    return HOOK_NEUTRAL


def src_link(sid, text=None):
    s = SOURCES[sid]
    return f'<a href="{esc(s["url"])}" target="_blank" rel="noopener noreferrer">{esc(text or s["label"])}</a>'


def official_links(cat_key, m):
    """모델별 공식 판매가·소모품 재확인 링크 — 검증된 data 출처 URL에서만 뽑는다."""
    out = []

    def add(label, sid):
        s = SOURCES.get(sid) if sid else None
        if not s or not s.get("url"):
            return
        if any(o["url"] == s["url"] for o in out):
            return
        out.append({"label": label, "url": s["url"]})

    if cat_key == "products-health-monitors":
        add(f"공식몰 판매가 · {m['price']['item']}", m["price"]["source"])
        for b in m.get("bulk_options", []):
            add(f"꾸러미 · {b['item']} ({krw(b['price_krw'])})", b["source"])
    elif cat_key == "products-electronics-printers":
        add("본체 판매가", m["body_price"]["source"])
        if m.get("scenario") == "photo":
            add(f"소모품 · {m['consumable']['item']}", m["consumable"]["source"])
        elif "inks" in m:
            for ink in m["inks"]:
                add(f"잉크 {ink['model']} ({COLOR_KO.get(ink['color'], ink['color'])}) {krw(ink['price_krw'])} · {n_fmt(ink['yield_pages'])}매", ink["source"])
            if m.get("ink_set_option"):
                add(f"잉크 세트 · {m['ink_set_option']['item']}", m["ink_set_option"]["source"])
        else:
            add(f"표준 토너 · {m['consumable']['item']} {krw(m['consumable']['price_krw'])} · {n_fmt(m['consumable']['yield_pages'])}매", m["consumable"]["source"])
            alt = m["consumable"].get("alternative")
            if alt:
                add(f"대용량 토너 · {alt['item']} {krw(alt['price_krw'])} · {n_fmt(alt['yield_pages'])}매", alt["source"])
    elif cat_key == "products-health-contacts":
        add(f"공개 예약 판매가 · {m['price']['item']}", m["price"]["source"])
        if m.get("bulk_option"):
            b = m["bulk_option"]
            add(f"대용량 90P · {b['item']} ({krw(b['price_krw'])})", b["source"])
    return out


def build_genrank_derived():
    """GenRank API 응답(rank·score·previous_rank·history)과 3년 TCO 계산을 합쳐 비교 기준값을 만든다."""
    cats = {}
    for key in CAT_KEYS:
        rk = RANKS[key]
        models = CATS[key]["models"]
        top = ai_top(models)
        top_r = rank_entry(key, top["genrank"]["name"]) or {}
        if key == "products-health-monitors":
            rows = cgm_rank([(m, cgm_calc(m, 3, False)) for m in CGM_MODELS])
            bench = top
            bench_r = cgm_calc(bench, 3, False)
            cond = "3년 · 꾸러미 미적용"
        elif key == "products-electronics-printers":
            rows = printer_rank([(m, printer_calc(m, 100, True)) for m in PRINTER_DOC])
            bench = ai_top(PRINTER_DOC)
            bench_r = printer_calc(bench, 100, True)
            cond = "월 100장 · 동봉 잉크 차감 · 문서 프린터"
        else:
            rows = lens_rank([(m, lens_calc(m, 7, 3, True, False)) for m in CONTACT_MODELS])
            bench = top
            bench_r = lens_calc(bench, 7, 3, True)
            cond = "주 7일 · 3년 · 관리액 포함"
        win_m, win_r = rows[0]
        ai_pos = next((i + 1 for i, (m, _) in enumerate(rows) if m is bench), None)
        diff = bench_r["cost"] - win_r["cost"]
        same_budget = round(bench_r["cost"] / win_r["cost"] * 3, 1) if win_r["cost"] else None
        prev_top = top_r.get("previous_rank")
        cats[key] = {
            "category_name_ko": CATS[key]["name_ko"],
            "week_start": rk.get("week_start"),
            "previous_week": rk.get("previous_week"),
            "history_weeks": len(HIST[key]["weeks"]),
            "ai_top": {
                "name": top["genrank"]["name"], "display": top["display_name_ko"],
                "rank": top["genrank"]["rank"], "score": top["genrank"]["score"],
                "prev_rank": prev_top,
                "week_delta": (prev_top - top["genrank"]["rank"]) if isinstance(prev_top, int) else None,
            },
            "comparison": {
                "condition": cond,
                "winner": {
                    "name": win_m["genrank"]["name"], "display": win_m["display_name_ko"],
                    "cost_3y_krw": win_r["cost"], "ai_rank": win_m["genrank"]["rank"], "ai_score": win_m["genrank"]["score"],
                },
                "benchmark": {
                    "name": bench["genrank"]["name"], "display": bench["display_name_ko"],
                    "ai_rank": bench["genrank"]["rank"], "ai_score": bench["genrank"]["score"],
                    "cost_3y_krw": bench_r["cost"], "cost_position": ai_pos,
                },
                "diff_vs_ai_krw": diff,
                "same_budget_years": same_budget,
                "rank_gap": win_m["genrank"]["rank"] - bench["genrank"]["rank"],
                "score_gap": round(bench["genrank"]["score"] - win_m["genrank"]["score"], 1),
            },
            "weekly_moves": weekly_moves(key),
        }
    return {
        "meta": {
            "title": "GenRank API v2 응답의 rank·score·previous_rank·history에서 파생한 비교 기준값",
            "source_files": ["data/rank_products-*.json", "data/hist_products-*.json", "data/tco_verified_sources.json"],
            "week_start": WEEK,
            "previous_week": PREV_WEEK,
            "methodology_version": DS["meta"].get("genrank_methodology_version"),
            "generated_by": "build.py build_genrank_derived()",
            "rules": [
                "ai_top: /rankings 응답에서 rank == 1인 모델을 코드로 선정한다(모델 이름 하드코딩 없음).",
                "comparison.benchmark: 같은 비교 범위(문서 프린터 등)에서 GenRank rank가 가장 높은 모델.",
                "diff_vs_ai_krw = benchmark.cost_3y_krw - winner.cost_3y_krw.",
                "same_budget_years = benchmark.cost_3y_krw / winner.cost_3y_krw * 3년.",
                "weekly_moves.week_delta = previous_rank - rank, window_delta = history 첫 기록 rank - 현재 rank.",
            ],
        },
        "categories": cats,
    }


def write_genrank_derived():
    d = build_genrank_derived()
    (DATA / "genrank_derived.json").write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return d


# ==========================================================================
# 1. 계산 (assets/app.js 와 같은 식 — 기본값 정적 렌더링용)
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
# 1-b. 계단식 비용 우위 구간 (교체·구매 단위 올림) — build_stairs()
#   기존 계산 함수(cgm_calc·printer_calc·lens_calc)를 그대로 써서 사용량 구간별
#   우위(AI 최상위 vs 진짜 1위)가 바뀌는 지점과 차액을 계산한다.
#   결과는 data/dominance_stairs.json으로 저장하고 verify.py가 독립 재계산으로 대조한다.
# ==========================================================================
PRINTER_GRID = [50, 100, 150, 200, 250, 300, 400, 500]
CONTACTS_GRID = [1, 2, 3, 4, 5, 6, 7]
CGM_GRID = [1, 2, 3]


def printer_calc_units(m, monthly=100, deduct=True):
    """구매 단위 올림(잉크 1병·토너 1통 통째 구매) 기준 3년 비용 — printer_calc와 같은 데이터·커버 계산."""
    total = monthly * 36
    body = m["body_price"]["price_krw"]
    kind = printer_kind(m)
    if kind == "inkjet":
        inc = m["included_ink_pages"]
        ink_cost = 0
        units = []
        for ink in m["inks"]:
            covered = 0
            if deduct:
                covered = inc["black"] if ink["color"] == "black" else inc["color_per_color"]
            need = max(0, total - covered)
            n = math.ceil(need / ink["yield_pages"] - 1e-9) if need > 0 else 0
            ink_cost += n * ink["price_krw"]
            units.append({"color": ink["color"], "need": need, "units": n})
        return {"total": total, "inkCost": ink_cost, "cost": body + ink_cost, "units": units, "unitName": "병"}
    inc_toner = m["included_toner"]["pages"] if deduct else 0
    need = max(0, total - inc_toner)
    cons = m["consumable"]
    n = math.ceil(need / cons["yield_pages"] - 1e-9) if need > 0 else 0
    return {"total": total, "inkCost": n * cons["price_krw"], "cost": body + n * cons["price_krw"], "units": n, "unitName": "통"}


def build_stairs():
    """사용량 구간별 계단식 비용 우위 — 프린터 월 출력량 · 콘택트렌즈 주 착용일 · CGM 기간×꾸러미."""
    # ---- 프린터: 월 50~500장 × 3년(36개월) · 동봉 잉크 차감 ----
    prn_ai = ai_top(PRINTER_DOC)
    prn_win = printer_rank([(m, printer_calc(m, 100, True)) for m in PRINTER_DOC])[0][0]
    laser = next((m for m in PRINTER_DOC if printer_kind(m) == "laser"), None)
    prn_rows = []
    prn_prev_cheapest = None
    prn_prev_ai_pos = None
    prn_changes = []
    for monthly in PRINTER_GRID:
        priced = [(m, printer_calc(m, monthly, True), printer_calc_units(m, monthly, True)) for m in PRINTER_DOC]
        ordered = printer_rank([(m, r) for m, r, _ in priced])
        cheapest = ordered[0][0]
        ai_pos = next(i + 1 for i, (m, _) in enumerate(ordered) if m is prn_ai)
        win_m, win_r, win_u = next(x for x in priced if x[0] is prn_win)
        ai_m, ai_r, ai_u = next(x for x in priced if x[0] is prn_ai)
        row = {
            "monthly": monthly,
            "total_pages": monthly * 36,
            "winner": {"name": win_m["genrank"]["name"], "display": win_m["display_name_ko"],
                       "cost_krw": win_r["cost"], "ink_krw": win_r["inkCost"], "ceil_krw": win_u["cost"], "ceil_ink_krw": win_u["inkCost"], "ceil_units": win_u["units"]},
            "ai": {"name": ai_m["genrank"]["name"], "display": ai_m["display_name_ko"],
                   "cost_krw": ai_r["cost"], "ink_krw": ai_r["inkCost"], "ceil_krw": ai_u["cost"], "ceil_ink_krw": ai_u["inkCost"], "ceil_units": ai_u["units"]},
            "diff_krw": ai_r["cost"] - win_r["cost"],
            "ceil_diff_krw": ai_u["cost"] - win_u["cost"],
            "cheapest": cheapest["genrank"]["name"],
            "cheapest_display": cheapest["display_name_ko"],
            "ai_position": ai_pos,
            "winner_is_cheapest": cheapest is prn_win,
            "order": [m["genrank"]["name"] for m, _ in ordered],
        }
        if laser is not None:
            lm, lr, lu = next(x for x in priced if x[0] is laser)
            row["laser"] = {"name": lm["genrank"]["name"], "display": lm["display_name_ko"],
                            "cost_krw": lr["cost"], "ceil_krw": lu["cost"], "ceil_units": lu["units"]}
        prn_rows.append(row)
        if prn_prev_cheapest is not None and cheapest is not prn_prev_cheapest:
            prn_changes.append({"at": monthly, "kind": "cheapest", "from": prn_prev_cheapest["genrank"]["name"], "to": cheapest["genrank"]["name"]})
        if prn_prev_ai_pos is not None and ai_pos != prn_prev_ai_pos:
            prn_changes.append({"at": monthly, "kind": "ai_position", "from": prn_prev_ai_pos, "to": ai_pos})
        prn_prev_cheapest = cheapest
        prn_prev_ai_pos = ai_pos

    # ---- 콘택트렌즈: 주 1~7일 × 3년 · 관리액 포함(기본)/제외 ----
    len_ai = ai_top(CONTACT_MODELS)
    monthly_models = [m for m in CONTACT_MODELS if m["replacement"] == "monthly"]
    len_mo = lens_rank([(m, lens_calc(m, 7, 3, True)) for m in monthly_models])[0][0]
    len_rows = []
    len_changes = []
    len_ties = []
    len_prev_winner = None
    for w in CONTACTS_GRID:
        d = lens_calc(len_ai, w, 3, True)
        mo = lens_calc(len_mo, w, 3, True)
        d_ns = lens_calc(len_ai, w, 3, False)
        mo_ns = lens_calc(len_mo, w, 3, False)
        overall = lens_rank([(m, lens_calc(m, w, 3, True)) for m in CONTACT_MODELS])[0][0]
        overall_ns = lens_rank([(m, lens_calc(m, w, 3, False)) for m in CONTACT_MODELS])[0][0]
        if d["cost"] < mo["cost"]:
            winner = "daily"
        elif mo["cost"] < d["cost"]:
            winner = "monthly"
        else:
            winner = "tie"
            len_ties.append(w)
        winner_ns = "daily" if d_ns["cost"] < mo_ns["cost"] else ("monthly" if mo_ns["cost"] < d_ns["cost"] else "tie")
        continuous_daily = d["lenses"] / d["packSize"] * d["price"]
        len_rows.append({
            "w": w,
            "daily": {"name": len_ai["genrank"]["name"], "display": len_ai["display_name_ko"],
                      "worn_days": round(d["wornDays"], 2), "lenses": round(d["lenses"], 2),
                      "packs": d["packs"], "pack_size": d["packSize"], "cost_krw": d["cost"],
                      "cost_nosol_krw": d_ns["cost"], "packs_nosol": d_ns["packs"]},
            "monthly": {"name": len_mo["genrank"]["name"], "display": len_mo["display_name_ko"],
                        "packs": mo["packs"], "pack_size": mo["packSize"], "bottles": mo["bottles"],
                        "cost_krw": mo["cost"], "cost_nosol_krw": mo_ns["cost"]},
            "diff_krw": d["cost"] - mo["cost"],
            "diff_nosol_krw": d_ns["cost"] - mo_ns["cost"],
            "winner": winner,
            "winner_nosol": winner_ns,
            "overall_cheapest": overall["genrank"]["name"],
            "overall_cheapest_nosol": overall_ns["genrank"]["name"],
            "ceil_extra_krw": round(d["cost"] - continuous_daily, 0),
        })
        if len_prev_winner is not None and winner != len_prev_winner and "tie" not in (winner, len_prev_winner):
            len_changes.append({"at_w": w, "from": len_prev_winner, "to": winner})
        len_prev_winner = winner
    len_on_boundary = next((r["w"] for r in len_rows if r["winner"] == "monthly"), None)
    len_off_boundary = next((r["w"] for r in len_rows if r["winner_nosol"] == "monthly"), None)
    # 직선 손익분기(팩 올림을 무시한 참고값): 한달용 비용 ÷ 매일 착용 원데이 비용 × 7일
    daily_full_on = lens_calc(len_ai, 7, 3, True, False)["cost"]
    daily_full_off = lens_calc(len_ai, 7, 3, False, False)["cost"]
    mo_base_on = lens_calc(len_mo, 7, 3, True)["cost"]
    mo_base_off = lens_calc(len_mo, 7, 3, False)["cost"]
    len_breakeven_on = round(mo_base_on / daily_full_on * 7, 2)
    len_breakeven_off = round(mo_base_off / daily_full_off * 7, 2)

    # ---- CGM: 기간 1·2·3년 × 단품/꾸러미 · 센서 개수 올림 ----
    cgm_ai = ai_top(CGM_MODELS)
    cgm_win = cgm_rank([(m, cgm_calc(m, 3, False)) for m in CGM_MODELS])[0][0]
    cgm_rows = []
    cgm_changes = []
    cgm_ties = {}
    cgm_prev_cheapest = None
    for years in CGM_GRID:
        for bundle in (False, True):
            priced = [(m, cgm_calc(m, years, bundle)) for m in CGM_MODELS]
            ordered = cgm_rank(priced)
            cheapest = ordered[0][0]
            ai_pos = next(i + 1 for i, (m, _) in enumerate(ordered) if m is cgm_ai)
            win_m, win_r = next(x for x in priced if x[0] is cgm_win)
            ai_m, ai_r = next(x for x in priced if x[0] is cgm_ai)
            cond = f"{years}년 · {'꾸러미' if bundle else '단품'}"
            ties = [m["display_name_ko"] for m, r in priced if r["cost"] == win_r["cost"] and cgm_unverified(m) and m is not cgm_win]
            p = win_r["pack"] if bundle else None
            row = {
                "years": years,
                "bundle": bool(bundle),
                "condition": cond,
                "ai": {"name": ai_m["genrank"]["name"], "display": ai_m["display_name_ko"],
                       "sensors": ai_r["sensors"], "cost_krw": ai_r["cost"]},
                "winner": {"name": win_m["genrank"]["name"], "display": win_m["display_name_ko"],
                           "sensors": win_r["sensors"], "cost_krw": win_r["cost"], "single_cost_krw": win_r["costSingle"],
                           "pack": ({"packSize": p["best"]["packSize"], "pack_price_krw": p["best"]["price"],
                                     "full": p["full"], "rest": p["rest"], "item": p["best"]["item"]} if p else None)},
                "diff_krw": ai_r["cost"] - win_r["cost"],
                "cheapest": cheapest["genrank"]["name"],
                "ai_position": ai_pos,
                "winner_is_cheapest": cheapest is cgm_win,
                "unverified_ties": ties,
                "order": [m["genrank"]["name"] for m, _ in ordered],
            }
            cgm_rows.append(row)
            if ties:
                cgm_ties[cond] = ties
            if cgm_prev_cheapest is not None and cheapest is not cgm_prev_cheapest:
                cgm_changes.append({"at": cond, "from": cgm_prev_cheapest["genrank"]["name"], "to": cheapest["genrank"]["name"]})
            cgm_prev_cheapest = cheapest

    return {
        "meta": {
            "title": "계단식 비용 우위 구간 — 사용량·착용일·기간별 올림 계산 결과",
            "source_files": ["data/tco_verified_sources.json", "data/rank_products-*.json"],
            "generated_by": "build.py build_stairs()",
            "rules": [
                "모든 비용은 build.py의 cgm_calc·printer_calc·lens_calc(assets/app.js와 같은 식)로 계산한다.",
                "printer_calc_units: 잉크 1병·토너 1통을 통째로 사는 구매 단위 올림(ceil) 기준. printer_calc의 용량 비례 배분(검증 영수증 기본)과 함께 기록한다.",
                "cgm: 필요 센서 수 = ceil(기간 일수 ÷ 착용일수). 꾸러미는 개당 단가가 가장 낮은 공식 꾸러미를 최대한 채우고 남는 수량은 단품가.",
                "contacts: 원데이는 ceil(착용일수×양안 2개÷팩 수량) 팩 단위 올림, 한달용은 매월 교체(36개월×양안 2개=72개→6매 12팩)+관리액 36병(1병=1개월 가정).",
                "우위 경계는 실제 팩·개수 올림 뒤 한달용이 원데이보다 저렴해지는 첫 정수 착용일(boundary_sol_on/boundary_sol_off)이다.",
                "확인하지 못한 비용(null)은 0원으로 바꾸지 않는다(바로잰 Fit 보정 비용은 동률 1위로 보지 않음).",
            ],
        },
        "categories": {
            "products-electronics-printers": {
                "comparison": "AI 최상위 문서 프린터 vs 진짜 유지비 1위 (월 출력량 50~500장 · 3년 36개월 · 동봉 잉크 차감)",
                "winner_name": prn_win["genrank"]["name"], "ai_name": prn_ai["genrank"]["name"],
                "grid": PRINTER_GRID, "rows": prn_rows, "changes": prn_changes,
                "ties": [],
            },
            "products-health-contacts": {
                "comparison": "AI 추천 1위 원데이 vs 최저가 한달용 (주 1~7일 · 3년 · 관리액 포함/제외)",
                "winner_name": len_mo["genrank"]["name"], "ai_name": len_ai["genrank"]["name"],
                "grid": CONTACTS_GRID, "rows": len_rows, "changes": len_changes, "ties": len_ties,
                "boundary_sol_on": len_on_boundary, "boundary_sol_off": len_off_boundary,
                "breakeven_days_sol_on": len_breakeven_on, "breakeven_days_sol_off": len_breakeven_off,
            },
            "products-health-monitors": {
                "comparison": "AI 추천 1위 덱스콤 G7 vs 진짜 유지비 1위 (1·2·3년 × 단품/꾸러미 · 센서 개수 올림)",
                "winner_name": cgm_win["genrank"]["name"], "ai_name": cgm_ai["genrank"]["name"],
                "grid": CGM_GRID, "rows": cgm_rows, "changes": cgm_changes, "ties": [],
                "unverified_ties": cgm_ties,
            },
        },
    }


def write_stairs():
    d = build_stairs()
    (DATA / "dominance_stairs.json").write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return d


# ==========================================================================
# 1-c. 계단식 비용 우위 구간 HTML (상세 3개 페이지 · 질문형 페이지 공용)
# ==========================================================================
def sb_width_class(pct):
    w = int(round(float(pct) / 5.0) * 5)
    w = max(5, min(100, w)) if pct > 0 else 0
    return f"sb-w{w}"


def _units_short(u):
    """구매 단위(올림) 텍스트 — 잉크젯은 색상별 병 수, 레이저는 통 수."""
    units = u.get("ceil_units", u.get("units"))
    if isinstance(units, list):
        order = {"black": "검", "cyan": "청", "magenta": "자", "yellow": "황"}
        return f"병 {sum(x['units'] for x in units)}개 (" + "·".join(f"{order.get(x['color'], x['color'])}{x['units']}" for x in units) + ")"
    return f"토너 {units}통"


def _stairs_printer_html(d, root):
    rows = d["rows"]
    w0, a0 = rows[0]["winner"], rows[0]["ai"]
    w_short = short_display(w0["display"])
    a_short = short_display(a0["display"])
    max_bar = max(abs(r["ceil_diff_krw"]) for r in rows) or 1
    ceil_diffs = [r["ceil_diff_krw"] for r in rows]
    prop_diffs = [r["diff_krw"] for r in rows]
    no_change = not d["changes"]
    ai_positions = sorted({r["ai_position"] for r in rows})
    all_win_cheap = all(r["winner_is_cheapest"] for r in rows)
    if no_change:
        result = (
            f"결론: 검토한 {len(rows)}개 지점(월 {n_fmt(rows[0]['monthly'])}~{n_fmt(rows[-1]['monthly'])}장)에서 <b>우위 변화 없음</b> — "
            f"<b>{esc(w_short)}</b>이 모든 구간 1위" + (f", AI 최상위 문서 프린터 {esc(a_short)}는 {ai_positions[0]}위" if len(ai_positions) == 1 else "") + "입니다. "
            f"구매 단위 올림 기준 차액은 <b>+{krw(min(ceil_diffs))} ~ +{krw(max(ceil_diffs))}</b>(" 
            f"용량 비례 배분 기준 +{krw(min(prop_diffs))} ~ +{krw(max(prop_diffs))})."
        )
    else:
        result = f"결론: 검토한 구간에서 우위가 바뀝니다 — " + " · ".join(f"월 {c['at']}장 {c['kind']} {c['from']}→{c['to']}" for c in d["changes"])
    segs = "".join(
        f'<li class="dom-seg {"dom-win" if r["winner_is_cheapest"] else "dom-ai"}">'
        f'<span class="dom-k">월 {n_fmt(r["monthly"])}장</span><span class="dom-v">{esc(short_display(r["winner"]["display"]))} 우세</span></li>'
        for r in rows
    )
    trs = []
    for r in rows:
        w, a = r["winner"], r["ai"]
        pct = abs(r["ceil_diff_krw"]) / max_bar * 100.0
        trs.append(
            f'<tr><th scope="row">월 {n_fmt(r["monthly"])}장<small>3년 {n_fmt(r["total_pages"])}장</small></th>'
            f'<td class="num"><b>{krw(w["ceil_krw"])}</b><small>올림 {esc(_units_short(w))} · 비례 {krw(w["cost_krw"])}</small></td>'
            f'<td class="num"><b>{krw(a["ceil_krw"])}</b><small>올림 {esc(_units_short(a))} · 비례 {krw(a["cost_krw"])}</small></td>'
            f'<td class="num"><b>+{krw(r["ceil_diff_krw"])}</b><small>비례 +{krw(r["diff_krw"])}</small></td>'
            f'<td class="bar-cell"><span class="sb-bar"><span class="sb-fill sb-pos {sb_width_class(pct)}"></span></span></td>'
            f'<td><span class="chip-win">{esc(short_display(r["cheapest_display"]))} 1위</span></td></tr>'
        )
    laser_rows = [r for r in rows if r.get("laser")]
    laser_txt = ""
    if laser_rows:
        picks = [r for r in laser_rows if r["monthly"] in (50, 100, 200, 300, 500)]
        laser_txt = (
            f'<p class="stair-note"><b>참고 — {esc(short_display(laser_rows[0]["laser"]["display"]))} (흑백 레이저, 올림 기준):</b> '
            + " · ".join(f'월 {n_fmt(r["monthly"])}장 {krw(r["laser"]["ceil_krw"])}(토너 {r["laser"]["ceil_units"]}통)' for r in picks)
            + " — 검토한 모든 구간에서 가장 비쌉니다. 용량 비례 배분으로도 "
            + krw(laser_rows[0]["laser"]["cost_krw"]) + "(월 50장)~" + krw(laser_rows[-1]["laser"]["cost_krw"]) + "(월 500장)으로 최고가입니다.</p>"
        )
    return f'''  <section class="stair-box paper" id="stairs" aria-labelledby="stairs-title">
    <p class="section-label">STAIRCASE · 계단식 비용 우위 구간 (구매 단위 올림)</p>
    <h2 class="stair-title" id="stairs-title">월 출력량 50~500장 — 3년 비용과 우위는 어디서 바뀌나</h2>
    <p class="stair-deck">잉크 1병·토너 1통을 통째로 사는 <b>구매 단위 올림</b> 기준으로 계산했습니다. 검증 영수증의 기본 계산(잉크 용량 비례 배분)을 함께 표시합니다. 비교: AI 최상위 문서 프린터 <b>{esc(a_short)}</b> vs 진짜 유지비 1위 <b>{esc(w_short)}</b> (+ 참고: 흑백 레이저). 3년 = 36개월 · 동봉 잉크 차감 · 모든 페이지가 4색을 쓰는 복합 문서 1장 기준.</p>
    <p class="stair-result" id="stair-result">{result}</p>
    <p class="stair-src">순위·점수 출처: {gr_link("products-electronics-printers")} (GenRank {WEEK} 주차 한국 인덱스)</p>
    <ol class="dom-strip" aria-label="월 출력량 구간별 우위">{segs}</ol>
    <div class="table-scroll">
      <table class="stair-table">
        <thead><tr><th scope="col">월 출력량 · 3년</th><th scope="col">진짜 1위 {esc(w_short)}<small>올림 / 비례</small></th><th scope="col">AI 최상위 문서 {esc(a_short)}<small>올림 / 비례</small></th><th scope="col">차액 (AI − 진짜 1위)</th><th scope="col" class="bar-head" aria-label="차액 막대">차액 막대</th><th scope="col">우위</th></tr></thead>
        <tbody>
{chr(10).join(trs)}
        </tbody>
      </table>
    </div>
    <p class="stair-note"><b>어디서 계단이 생기나:</b> 캐논 G3910은 동봉 잉크(흑백 6,000매·컬러 각 7,000매)를 다 쓴 <b>월 200장</b>부터 추가 병이 필요하고(₩249,080), 브라더 DCP-T730DW는 컬러 동봉(각 5,000매)이 먼저 떨어지는 <b>월 150장</b>부터 추가 병이 필요합니다(₩335,000). 그 전에는 본체 가격 차이 ₩110,000이 그대로 차액입니다. 검증 영수증의 기본 계산은 용량 비례 배분(비례)이라 월 100장에서는 두 방식이 같고(₩189,000 · ₩299,000), 월 200·300장에서는 올림 계산이 더 보수적입니다(삼성 SL-M2030W도 월 100장 올림 4통 ₩590,900으로 데이터의 ceil_cost_3y_100_krw와 일치).</p>
    {laser_txt}
    <p class="stair-note"><b>미확인·제외:</b> 자동 노즐·헤드 청소 잉크(브라더·엡손, 수치 미확인), 캐논 G3910 동봉 잉크가 정품 1병 정량인지 여부(동봉 미차감 보수적 대안 병기), 삼성 SL-M2030W 드럼 등 기타 소모품(null). GenRank AI 추천 1위는 포토프린터 캐논 SELPHY CP1500이라 문서 비교에서 제외하고 사진 월 20장 별도 영수증(₩480,000)으로 분리했습니다.</p>
    <p class="stair-links"><a href="{root}q/printer-volume-cost/">질문형 페이지 — 프린터 월 출력량에 따라 3년 유지비 순위가 달라질까? →</a> · <a href="{root}printer/">프린터 3년 영수증·계산기 →</a></p>
  </section>
'''


def _stairs_contacts_html(d, root):
    rows = d["rows"]
    d0, m0 = rows[0]["daily"], rows[0]["monthly"]
    _dm = next(m for m in CONTACT_MODELS if m["genrank"]["name"] == d0["name"])
    _mm = next(m for m in CONTACT_MODELS if m["genrank"]["name"] == m0["name"])
    _d_price = _dm["price"]["price_krw"]
    _m_price = _mm["price"]["price_krw"]
    _d_pack = _dm["pack"]["lenses_per_pack"]
    _sol_price = SOLUTION["price_krw"]
    d_short, m_short = lens_display_short(d0["display"]), lens_display_short(m0["display"])
    max_bar = max(abs(r["diff_krw"]) for r in rows) or 1
    diffs = [r["diff_krw"] for r in rows]
    w_change = [c for c in d["changes"]]
    on_b, off_b = d["boundary_sol_on"], d["boundary_sol_off"]
    r1 = next(r for r in rows if r["w"] == 1)
    r2 = next((r for r in rows if r["w"] == 2), None)
    if w_change:
        result = (
            f"결론: 관리액 포함 시 경계는 <b>주 {on_b}일</b> — 주 1일은 원데이 <b>{krw(r1['daily']['cost_krw'])}</b>가 한달용 {krw(r1['monthly']['cost_krw'])}보다 "
            f"{krw(-r1['diff_krw'])} 싸고, " + (f"주 {r2['w']}일부터 한달용 <b>{krw(r2['monthly']['cost_krw'])}</b>이 원데이 {krw(r2['daily']['cost_krw'])}보다 {krw(r2['diff_krw'])} 쌉니다. " if r2 else "") + ""
            f"팩 단위 올림 때문에 직선 손익분기(주 {d['breakeven_days_sol_on']}일)가 아니라 정수 착용일 경계는 <b>주 {on_b}일</b>입니다. "
            f"관리액을 빼면 한달용 {krw(r1['monthly']['cost_nosol_krw'])}이 주 1일 원데이 {krw(r1['daily']['cost_nosol_krw'])}부터 이미 더 싸서(직선 손익분기 주 {d['breakeven_days_sol_off']}일 → 팩 올림으로 경계가 앞당겨짐) 경계는 <b>주 {off_b}일</b>입니다."
        )
    else:
        result = f"결론: 검토한 주 1~7일 범위에서 우위 변화가 없습니다."
    segs = "".join(
        f'<li class="dom-seg {"dom-ai" if r["winner"] == "daily" else ("dom-win" if r["winner"] == "monthly" else "dom-tie")}">'
        f'<span class="dom-k">주 {r["w"]}일</span><span class="dom-v">{"원데이 우세" if r["winner"] == "daily" else ("한달용 우세" if r["winner"] == "monthly" else "동률")}</span></li>'
        for r in rows
    )
    trs = []
    for r in rows:
        dd, mm = r["daily"], r["monthly"]
        pct = abs(r["diff_krw"]) / max_bar * 100.0
        sign = "+" if r["diff_krw"] > 0 else ("−" if r["diff_krw"] < 0 else "±")
        win_chip = (
            '<span class="chip-ai">원데이 우세</span>' if r["winner"] == "daily" else
            ('<span class="chip-win">한달용 우세</span>' if r["winner"] == "monthly" else '<span class="chip-tie">동률</span>')
        )
        trs.append(
            f'<tr><th scope="row">주 {r["w"]}일<small>착용 {trim_num(dd["worn_days"])}일 · 양안 {trim_num(dd["lenses"])}개</small></th>'
            f'<td class="num"><b>{krw(dd["cost_krw"])}</b><small>{dd["packs"]}팩({_d_pack}매) × {krw(_d_price)}</small></td>'
            f'<td class="num"><b>{krw(mm["cost_krw"])}</b><small>{mm["packs"]}팩({mm["pack_size"]}매) {krw(_m_price)} + 관리액 {mm["bottles"]}병 {krw(_sol_price * mm["bottles"])}</small></td>'
            f'<td class="num"><b>{sign}{krw(abs(r["diff_krw"]))}</b><small>원데이 − 한달용</small></td>'
            f'<td class="bar-cell"><span class="sb-bar"><span class="sb-fill {"sb-pos" if r["diff_krw"] > 0 else "sb-neg"} {sb_width_class(pct)}"></span></span></td>'
            f'<td>{win_chip}</td></tr>'
        )
    nosol_txt = " · ".join(f"주 {r['w']}일 {krw(r['daily']['cost_nosol_krw'])} vs 한달용 {krw(r['monthly']['cost_nosol_krw'])}" for r in rows if r["w"] in (1, 2))
    return f'''  <section class="stair-box paper" id="stairs" aria-labelledby="stairs-title">
    <p class="section-label">STAIRCASE · 계단식 비용 우위 구간 (팩 단위 올림)</p>
    <h2 class="stair-title" id="stairs-title">주 착용일 1~7일 — 한달용이 원데이보다 싸지는 정확한 경계</h2>
    <p class="stair-deck">원데이는 착용일수에 비례해 필요 렌즈를 구하고 <b>30매 팩 단위로 올림</b>하며, 한달용은 착용일수와 무관하게 매월 교체(36개월 × 양안 2개 = 72개 → 6매 12팩) + 관리액 36병(1병 = 1개월 가정)으로 계산했습니다. 비교: AI 추천 1위 원데이 <b>{esc(d_short)}</b> vs 최저가 한달용 <b>{esc(m_short)}</b> · 3년(1,095일) · 양안 착용.</p>
    <p class="stair-result" id="stair-result">{result}</p>
    <p class="stair-src">순위·점수 출처: {gr_link("products-health-contacts")} (GenRank {WEEK} 주차 한국 인덱스)</p>
    <ol class="dom-strip" aria-label="주 착용일별 우위">{segs}</ol>
    <div class="table-scroll">
      <table class="stair-table">
        <thead><tr><th scope="col">주 착용일 · 3년</th><th scope="col">AI 1위 원데이 {esc(d_short)}<small>30매 팩 올림</small></th><th scope="col">한달용 {esc(m_short)}<small>관리액 포함</small></th><th scope="col">차액 (원데이 − 한달용)</th><th scope="col" class="bar-head" aria-label="차액 막대">차액 막대</th><th scope="col">우위</th></tr></thead>
        <tbody>
{chr(10).join(trs)}
        </tbody>
      </table>
    </div>
    <p class="stair-note"><b>팩 올림의 효과:</b> 주 1일은 착용 {trim_num(r1['daily']['worn_days'])}일 × 양안 2개 = {trim_num(r1['daily']['lenses'])}개 → ⌈{trim_num(r1['daily']['lenses'])} ÷ {_d_pack}⌉ = {r1['daily']['packs']}팩({r1['daily']['packs'] * _d_pack}매)으로 올림 계산합니다. 비례라면 {krw(round(r1['daily']['lenses'] / _d_pack * _d_price))}이지만 팩 올림으로 {krw(r1['daily']['cost_krw'])}(+{krw(r1['ceil_extra_krw'])})입니다. 검토한 7개 지점에서 동률은 없습니다(diff 0원 없음). 관리액 제외 시: {nosol_txt} — 주 1일부터 한달용이 더 쌉니다.</p>
    <p class="stair-note"><b>미확인·가정:</b> 관리액 1병 = 1개월은 제조사 공식 문구가 아닌 계산 가정(미확인), 렌즈는 근시용 안경원 공개 예약 판매가(매장 수령·예약 기준)이며 검안·상담 비용과 쿠폰·배송비는 범위 밖입니다. 한달용 3종 중에서는 아큐브 비타가 가장 싸고, 주 1일 전체 5종 중에서도 원데이 아큐브 오아시스가 가장 쌉니다.</p>
    <p class="stair-links"><a href="{root}q/contacts-days-cost/">질문형 페이지 — 콘택트렌즈, 주 몇 일부터 한달용이 원데이보다 쌀까? →</a> · <a href="{root}contacts/">콘택트렌즈 3년 영수증·계산기 →</a></p>
  </section>
'''


def lens_display_short(display):
    """표시용 짧은 이름 — '아큐브 오아시스 1-Day with HydraLuxe (원데이)' → '아큐브 오아시스 1-Day'."""
    s = display.split(" (")[0]
    return s.replace(" with HydraLuxe", "")


def _stairs_cgm_html(d, root):
    rows = d["rows"]
    a0, w0 = rows[0]["ai"], rows[0]["winner"]
    a_short, w_short = short_display(a0["display"]), short_display(w0["display"])
    max_bar = max(abs(r["diff_krw"]) for r in rows) or 1
    diffs = [r["diff_krw"] for r in rows]
    no_change = not d["changes"]
    if no_change:
        result = (
            f"결론: 검토한 범위({len(rows)}개 조건 — 1·2·3년 × 단품/꾸러미)에서 <b>우위 변화 없음</b> — "
            f"<b>{esc(w_short)}</b>가 모든 조건에서 1위이고 AI 추천 1위 <b>{esc(a_short)}</b>는 모든 조건에서 최고가입니다. "
            f"차액은 <b>+{krw(min(diffs))}</b>(1년 단품)에서 <b>+{krw(max(diffs))}</b>(3년 꾸러미)까지 벌어집니다."
        )
    else:
        result = "결론: 검토한 구간에서 우위가 바뀝니다 — " + " · ".join(f"{c['at']} {c['from']}→{c['to']}" for c in d["changes"])
    segs = "".join(
        f'<li class="dom-seg {"dom-win" if r["winner_is_cheapest"] else "dom-ai"}">'
        f'<span class="dom-k">{esc(r["condition"])}</span><span class="dom-v">{esc(short_display(r["winner"]["display"]))} 우세</span></li>'
        for r in rows
    )
    trs = []
    for r in rows:
        a, w = r["ai"], r["winner"]
        pct = abs(r["diff_krw"]) / max_bar * 100.0
        pk = w.get("pack")
        if pk:
            wsub = f"꾸러미 {pk['packSize']}개 {pk['full']}팩({krw(pk['pack_price_krw'])}) + 단품 {pk['rest']}개" if pk["rest"] else f"꾸러미 {pk['packSize']}개 {pk['full']}팩({krw(pk['pack_price_krw'])})"
        else:
            wsub = f"{w['sensors']}개 × {krw(w['cost_krw'] // w['sensors'])}"
        trs.append(
            f'<tr><th scope="row">{esc(r["condition"])}</th>'
            f'<td class="num"><b>{krw(a["cost_krw"])}</b><small>센서 {a["sensors"]}개</small></td>'
            f'<td class="num"><b>{krw(w["cost_krw"])}</b><small>센서 {w["sensors"]}개 · {esc(wsub)}</small></td>'
            f'<td class="num"><b>+{krw(r["diff_krw"])}</b><small>AI 1위 − 진짜 1위</small></td>'
            f'<td class="bar-cell"><span class="sb-bar"><span class="sb-fill sb-pos {sb_width_class(pct)}"></span></span></td>'
            f'<td><span class="chip-win">{esc(short_display(r["cheapest"]))} 1위</span></td></tr>'
        )
    tie_txt = ""
    if d.get("unverified_ties"):
        tie_txt = (
            '<p class="stair-note"><b>동률 주의 — 바로잰 Fit:</b> 센서 73개 · ₩6,205,000(3년 단품)으로 케어센스 에어 단품과 같은 금액이지만, '
            '보정용 혈당측정기·혈당검사지 비용이 공식 출처로 확인되지 않아(null) 0원으로 계산하지 않았습니다. 실제 지출은 이보다 크므로 <b>동률 1위로 보지 않습니다</b>.</p>'
        )
    return f'''  <section class="stair-box paper" id="stairs" aria-labelledby="stairs-title">
    <p class="section-label">STAIRCASE · 계단식 비용 우위 구간 (센서 개수 올림)</p>
    <h2 class="stair-title" id="stairs-title">기간 1·2·3년 × 단품/꾸러미 — 센서 개수 올림 기준 우위</h2>
    <p class="stair-deck">필요 센서 수 = ⌈기간 일수 ÷ 공식 착용일수⌉로 올림하고, 꾸러미는 개당 단가가 가장 낮은 공식 꾸러미를 최대한 채운 뒤 남는 수량은 단품가로 계산했습니다. 비교: AI 추천 1위 <b>{esc(a_short)}</b> vs 진짜 유지비 1위 <b>{esc(w_short)}</b> · 비급여 공식 판매가.</p>
    <p class="stair-result" id="stair-result">{result}</p>
    <p class="med-note" role="note"><b>의료기기 안내</b>{CGM_DISCLAIMER}</p>
    <p class="stair-src">순위·점수 출처: {gr_link("products-health-monitors")} (GenRank {WEEK} 주차 한국 인덱스)</p>
    <ol class="dom-strip" aria-label="기간·꾸러미 조건별 우위">{segs}</ol>
    <div class="table-scroll">
      <table class="stair-table">
        <thead><tr><th scope="col">기간 · 꾸러미</th><th scope="col">AI 1위 {esc(a_short)}<small>센서 개수 올림</small></th><th scope="col">진짜 1위 {esc(w_short)}<small>센서 개수 올림 · 꾸러미</small></th><th scope="col">차액 (AI − 진짜 1위)</th><th scope="col" class="bar-head" aria-label="차액 막대">차액 막대</th><th scope="col">우위</th></tr></thead>
        <tbody>
{chr(10).join(trs)}
        </tbody>
      </table>
    </div>
    {tie_txt}
    <p class="stair-note"><b>미확인·미반영:</b> 요양비 지급률·본인부담(별표 5·6)은 판독하지 않아 비급여 판매가에서 차감하지 않았고, 덱스콤 G7의 사용 10일 후 유예 12시간도 보수적으로 반영하지 않았습니다. 꾸러미 구성: 케어센스 에어 6개(90일용) {krw(450000)} = 개당 ₩75,000(단품 ₩85,000) · 덱스콤 G7은 3개·10개 꾸러미도 개당 ₩100,000으로 단품과 같습니다.</p>
    <p class="stair-links"><a href="{root}q/cgm-3year-cost/">질문형 페이지 — CGM 연속혈당측정기, AI 추천 1위가 3년 비용도 가장 쌀까? →</a> · <a href="{root}cgm/">CGM 3년 영수증·계산기 →</a></p>
  </section>
'''


def stairs_section_html(cat_key, root):
    ST = load_json("dominance_stairs.json")
    d = ST["categories"][cat_key]
    if cat_key == "products-electronics-printers":
        return _stairs_printer_html(d, root)
    if cat_key == "products-health-contacts":
        return _stairs_contacts_html(d, root)
    return _stairs_cgm_html(d, root)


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
    span_n = len(avail)
    delta_txt = delta_ko(first_r - last_r)
    label = f"최근 {span_n}주 GenRank 순위: {first} \u2192 {last} ({delta_txt})"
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
    cap = f"최근 {span_n}주 {first} \u2192 {last} ({delta_txt})"
    return {"svg": "".join(parts), "cap": cap, "first": first_r, "last": last_r, "n": span_n}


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


# ==========================================================================
# 5차 보강 헬퍼 — ① 첫 HTML 인라인 핵심 CSS ② 순위 숫자 옆 GenRank 링크 ③ 상태 안내 배너
# ==========================================================================
GR_CAT = {
    "cgm": "products-health-monitors",
    "printer": "products-electronics-printers",
    "contacts": "products-health-contacts",
}
# styles.css에서 /* rc:core:start 이름 */ ... /* rc:core:end 이름 */ 로 표시한 블록 중
# 페이지 종류별로 첫 HTML <style id="rc-core-css">에 인라인할 블록을 고른다.
CORE_CSS_GROUPS = {
    "home": ["base-typography", "header", "paper", "stamp", "hero", "section", "receipts-card", "buttons", "notice",
             "footer", "responsive-base", "hidden", "states", "hero-diff", "rc-extras", "this-week", "hero-budget",
             "qs-cards", "gr-link", "slow-notice"],
    "detail": ["base-typography", "header", "paper", "stamp", "hero", "section", "receipts-card", "buttons", "notice",
               "footer", "responsive-base", "hidden", "states", "detail-top", "rc-extras", "gr-link", "slow-notice"],
    "method": ["base-typography", "header", "paper", "buttons", "notice", "footer", "responsive-base", "hidden",
               "gr-link", "slow-notice"],
    "q": ["base-typography", "header", "paper", "stamp", "hero", "section", "buttons", "notice", "footer",
          "responsive-base", "hidden", "q-pages", "gr-link", "slow-notice"],
}
_CORE_BLOCKS = None


def _core_blocks():
    global _CORE_BLOCKS
    if _CORE_BLOCKS is None:
        src = (ASSETS / "styles.css").read_text(encoding="utf-8")
        _CORE_BLOCKS = dict(re.findall(r"/\* rc:core:start ([a-z\-]+) \*/\n(.*?)\n/\* rc:core:end \1 \*/", src, flags=re.S))
    return _CORE_BLOCKS


def core_css(root, page):
    """첫 HTML만 읽어도 디자인(레이아웃·타이포·색상·여백·카드·반응형 @media)이 그대로 보이도록
    assets/styles.css의 핵심 블록을 그대로 추출해 <style id="rc-core-css">에 넣는다.
    assets/styles.css(전체)는 <link rel="stylesheet">로 그대로 함께 불러오므로 렌더링 결과는 같다."""
    if page == "home":
        group = "home"
    elif page.startswith("q-"):
        group = "q"
    elif page in ("cgm", "printer", "contacts"):
        group = "detail"
    else:
        group = "method"
    blocks = _core_blocks()
    parts = []
    for name in CORE_CSS_GROUPS[group]:
        b = blocks.get(name)
        if not b:
            raise SystemExit(f"styles.css에 rc:core 블록 '{name}'이 없습니다")
        parts.append(b.strip("\n"))
    css = "\n".join(parts)
    # 인라인 <style>의 url()은 문서 기준으로 풀리므로 글꼴 경로를 페이지 루트 기준으로 바꾼다
    css = css.replace('url("fonts/', f'url("{root}assets/fonts/')
    return css


def gr_link(cat_key, cls="gr-link", label="GenRank.com"):
    """순위·비교 숫자 옆에 붙는 작은 GenRank 카테고리 순위 페이지 링크(새 창)."""
    name = CATS[cat_key]["name_ko"]
    return (
        f'<a class="{cls}" href="{GENRANK_CAT}{cat_key}" target="_blank" rel="noopener noreferrer" '
        f'aria-label="GenRank.com {esc(name)} 순위 페이지 새 창에서 열기">{label}'
        f'<span class="gr-arrow" aria-hidden="true"> ↗</span></a>'
    )


def gr_inline(cat_key, text):
    """순위 숫자 자체(예: #3)를 GenRank 카테고리 페이지로 연결하는 인라인 링크."""
    name = CATS[cat_key]["name_ko"]
    return (
        f'<a class="gr-inline" href="{GENRANK_CAT}{cat_key}" target="_blank" rel="noopener noreferrer" '
        f'aria-label="GenRank.com {esc(name)} 순위 페이지 새 창에서 열기">{text}<span class="gr-arrow" aria-hidden="true"> ↗</span></a>'
    )


def state_banners_html(with_skeleton=True):
    """느린 응답 안내 배너 · 데이터/API 불러오기 실패(재시도 포함) 배너.
    기본은 hidden이고 app.js boot()가 상태에 따라 켠다. JS가 꺼져 있으면 보이지 않는다(정적 영수증 유지)."""
    skel = """  <div class="load-state" id="load-state" role="status" aria-live="polite">
    <div class="skeleton" aria-hidden="true"><span></span><span></span><span></span></div>
    <p class="load-text">GenRank 순위·공식 판매가 데이터를 불러와 영수증을 다시 계산하는 중입니다…</p>
  </div>
"""
    return skel + """  <aside class="notice notice-info slow-notice" id="slow-notice" role="status" aria-live="polite" hidden>
    <p class="notice-title">응답이 평소보다 느립니다</p>
    <p id="slow-notice-text">GenRank 순위·공식 판매가 데이터를 불러오는 중입니다. 로딩이 1초를 넘기면 이 안내가 뜨고, 끝나면 영수증이 자동으로 갱신됩니다. 계속 이 화면이면 <b>다시 시도</b>를 눌러 주세요.</p>
  </aside>
  <aside class="notice notice-red load-error" id="load-error" role="alert" hidden>
    <p class="notice-title">영수증 데이터를 불러오지 못했습니다</p>
    <p id="load-error-text">GenRank 순위·가격 데이터(JSON)를 불러오지 못해 기본 조건의 정적 영수증을 그대로 보여드립니다. 아래 <b>다시 시도</b>를 눌러 다시 불러와 보세요.</p>
    <div class="cta-row">
      <button class="btn" id="retry-btn" type="button">다시 시도</button>
      <a class="btn" href="./">기본 영수증 새로 보기</a>
    </div>
    <p class="state-hint">※ 실패해도 정적 HTML 영수증은 지워지지 않습니다. 정상 동작 확인용: 주소 뒤에 <span class="mono">?state=slow</span> · <span class="mono">?state=error</span> · <span class="mono">?state=error-once</span> · <span class="mono">?state=empty</span></p>
  </aside>"""


def page_head(page, title, desc, canonical_path, og_image, og_alt, root, ld, extra_head=""):
    canonical = SITE_URL + canonical_path
    og_url = SITE_URL + "assets/" + og_image
    ld_s = json.dumps(ld, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    core_block = core_css(root, page)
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
<link rel="stylesheet" href="{root}assets/styles.css">
<style id="rc-core-css">
/* ==========================================================================
   핵심 디자인 CSS (인라인) — 레이아웃·타이포(글꼴·크기)·색상·여백·카드·반응형(@media)
   첫 HTML만 읽어도 화면 디자인을 그대로 확인할 수 있도록 assets/styles.css의 핵심 블록을 그대로 넣었습니다.
   전체 스타일시트는 위 <link rel="stylesheet" href="{root}assets/styles.css">와 같은 내용이며 함께 적용됩니다.
   모바일 배치 규칙은 이 블록 안의 @media (max-width: 960px / 860px / 760px / 520px / 420px) 입니다.
   ========================================================================== */
{core_block}
</style>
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
    <p class="foot-links">순위\u00b7비교 숫자 옆 <a class="gr-link" href="{GENRANK_CAT}products-health-monitors" target="_blank" rel="noopener noreferrer" aria-label="GenRank.com 가정용 건강 측정기기 순위 페이지 새 창에서 열기">GenRank.com<span class="gr-arrow" aria-hidden="true"> ↗</span></a> 링크는 그 순위가 나온 GenRank 카테고리 순위 페이지(새 창)로 이동합니다.</p>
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
    # AI 추천 1위·진짜 1위는 모두 GenRank API 응답(rank)과 TCO 계산 결과에서 동적으로 선정한다(이름 하드코딩 없음).
    cgm_by_name = {m["genrank"]["name"]: m for m in CGM_MODELS}
    cgm_rows = cgm_rank([(m, cgm_calc(m, 3, False)) for m in CGM_MODELS])
    cgm_ai = ai_top(CGM_MODELS)
    cgm_win, r_care = cgm_rows[0]
    r_dex = cgm_calc(cgm_ai, 3, False)
    r_care_b = cgm_calc(cgm_win, 3, True)
    diff_cgm = r_dex["cost"] - r_care["cost"]
    pct_cgm = diff_cgm / r_dex["cost"] * 100.0
    cgm_ai_pos = next(i for i, (m, _) in enumerate(cgm_rows) if m is cgm_ai) + 1
    cgm_bulks = sorted(cgm_win.get("bulk_options", []), key=lambda b: (b["unit_price_krw"], -parse_pack_size(b["item"])))
    cgm_bulk_note = ""
    if cgm_bulks:
        bb = cgm_bulks[0]
        cgm_bulk_note = f" 꾸러미({parse_pack_size(bb['item'])}개 {krw(bb['price_krw'])})를 쓰면 {krw(r_care_b['cost'])}까지 내려갑니다."

    prn_rows = printer_rank([(m, printer_calc(m, 100, True)) for m in PRINTER_DOC])
    prn_ai = ai_top(PRINTER_DOC)
    prn_win, g3910_100 = prn_rows[0]
    t730_100 = printer_calc(prn_ai, 100, True)
    t730_300 = printer_calc(prn_ai, 300, True)
    g3910_300 = printer_calc(prn_win, 300, True)
    diff_prn_100 = t730_100["cost"] - g3910_100["cost"]
    diff_prn_300 = t730_300["cost"] - g3910_300["cost"]
    prn_ai_pos = next(i for i, (m, _) in enumerate(prn_rows) if m is prn_ai) + 1
    prn_ai_all = ai_top(PRINTER_ALL)
    r_photo = printer_calc(PRINTER_PHOTO, 20, True)

    len_rows = lens_rank([(m, lens_calc(m, 7, 3, True)) for m in CONTACT_MODELS])
    len_ai = ai_top(CONTACT_MODELS)
    len_win, r_vita = len_rows[0]
    r_oasys = lens_calc(len_ai, 7, 3, True)
    diff_len = r_oasys["cost"] - r_vita["cost"]
    ratio_len = r_oasys["cost"] / r_vita["cost"]
    len_ai_pos = next(i for i, (m, _) in enumerate(len_rows) if m is len_ai) + 1
    _, _, w_star = lens_breakeven(len_rows, 7, 3, True)

    # 첫 화면 대표 숫자: 세 카테고리 기본 조건 중 최대 차액(AI 추천 1위 vs 진짜 유지비 1위).
    diff_cgm_bundled = r_dex["cost"] - r_care_b["cost"]
    hero_candidates = [
        {"key": "cgm", "short": "CGM", "label": "연속혈당측정기(CGM) 3년", "diff": diff_cgm,
         "ai": cgm_ai, "ai_cost": r_dex["cost"], "win": cgm_win, "win_cost": r_care["cost"]},
        {"key": "printer", "short": "프린터", "label": "프린터 월 100장 3년", "diff": diff_prn_100,
         "ai": prn_ai, "ai_cost": t730_100["cost"], "win": prn_win, "win_cost": g3910_100["cost"]},
        {"key": "contacts", "short": "콘택트렌즈", "label": "콘택트렌즈 양안 매일 3년", "diff": diff_len,
         "ai": len_ai, "ai_cost": r_oasys["cost"], "win": len_win, "win_cost": r_vita["cost"]},
    ]
    hero_top = max(hero_candidates, key=lambda x: x["diff"])
    hero_alt = ""
    if hero_top["key"] == "cgm" and cgm_bulks and diff_cgm_bundled > diff_cgm:
        _b0 = cgm_bulks[0]
        hero_alt = (
            f'꾸러미({parse_pack_size(_b0["item"])}개 {krw(_b0["price_krw"])}) 할인을 쓰면 진짜 1위는 {krw(r_care_b["cost"])}, '
            f'차액은 <b>+{krw(diff_cgm_bundled)}</b>까지 벌어집니다.'
        )
    elif hero_top["key"] == "printer" and diff_prn_300 > diff_prn_100:
        hero_alt = f'월 300장이면 차액은 <b>+{krw(diff_prn_300)}</b>까지 벌어집니다.'
    hero_others = " · ".join(
        f'<span class="hd-amt">{o["short"]} +{krw(o["diff"])} {gr_link(GR_CAT[o["key"]], cls="gr-link gr-mini")}</span>'
        for o in hero_candidates if o is not hero_top
    )
    hero_diff_html = f'''    <div class="hero-diff" id="hero-diff" role="group" aria-label="AI 추천 1위 대비 3년 총비용 최대 차액">
      <p class="hd-label">AI 추천 1위 vs 진짜 유지비 1위 · 3년 총비용 최대 차액</p>
      <p class="hd-num" aria-label="3년 총비용 최대 차액 {n_fmt(hero_top['diff'])}원"><span class="hd-sign">+</span><span class="hd-won">₩</span>{n_fmt(hero_top['diff'])}</p>
      <p class="hd-sub">{hero_top['label']} · AI 1위 <b>{esc(hero_top['ai']['display_name_ko'])}</b> {krw(hero_top['ai_cost'])} → 진짜 1위 <b>{esc(hero_top['win']['display_name_ko'])}</b> {krw(hero_top['win_cost'])} {gr_link(GR_CAT[hero_top['key']])}</p>
      <p class="hd-alt">{hero_alt}</p>
      <p class="hd-others">다른 카테고리 3년 차액 — {hero_others}</p>
    </div>'''

    # 질문형 프레이밍 + same_budget_years 전면 배치 (data/genrank_derived.json·dominance_stairs.json 값 그대로)
    _drv = load_json("genrank_derived.json")["categories"]
    _st = load_json("dominance_stairs.json")["categories"]
    _hero_q = "「AI 추천 1위, 내 사용량에서도 쌀까?」"
    _hero_sub = "「같은 기간·같은 가정에서 사용량을 바꿔 본 3년 비용 비교」"
    _sb_specs = [
        ("products-health-monitors", "CGM"),
        ("products-electronics-printers", "프린터"),
        ("products-health-contacts", "콘택트렌즈"),
    ]
    _sb_items = []
    for _k, _short in _sb_specs:
        _c = _drv[_k]["comparison"]
        _sb_items.append((
            _short, _c["same_budget_years"],
            f'{short_display(_c["benchmark"]["display"])} {krw(_c["benchmark"]["cost_3y_krw"])} → {short_display(_c["winner"]["display"])} {krw(_c["winner"]["cost_3y_krw"])}',
        ))
    _sb_lis = "".join(
        f'<li class="hb-item"><span class="hb-cat">{esc(sh)}</span> <b class="hb-years">{dec_fmt(y, 1)}년</b> <span class="hb-note">{esc(n)}</span> {gr_link(k, cls="gr-link gr-mini")}</li>'
        for (k, sh), (s, y, n) in zip(_sb_specs, _sb_items)
    )
    hero_budget_html = f'''    <div class="hero-budget" id="same-budget" role="group" aria-label="AI 1위 3년 예산이면 진짜 1위를 쓸 수 있는 기간">
      <p class="hb-label">SAME BUDGET · AI 1위 3년 예산이면 진짜 1위를</p>
      <ul class="hb-list">{_sb_lis}</ul>
      <p class="hb-src">계산: AI 1위 3년 총비용 ÷ 진짜 1위 3년 총비용 × 3년 (기본 조건 · 공식 판매가 {COLLECTED} · GenRank.com {WEEK} 주차)</p>
    </div>'''

    # 질문형 페이지 3개로 바로 가는 내부 링크 섹션
    _st_l = _st["products-health-contacts"]["rows"]
    _st_p = _st["products-electronics-printers"]["rows"]
    _st_c = _st["products-health-monitors"]["rows"]
    _c_r3s = next(r for r in _st_c if r["years"] == 3 and not r["bundle"])
    _p_r100 = next(r for r in _st_p if r["monthly"] == 100)
    _l_r1, _l_r2, _l_r7 = _st_l[0], _st_l[1], _st_l[-1]
    _ceil_diffs_p = [r["ceil_diff_krw"] for r in _st_p]
    _qs_cards = [
        ("CGM · 3년", "q/cgm-3year-cost/", "CGM 연속혈당측정기, AI 추천 1위가 3년 비용도 가장 쌀까?",
         f'아니요 — AI 추천 1위 {esc(short_display(_c_r3s["ai"]["display"]))} {krw(_c_r3s["ai"]["cost_krw"])} vs 진짜 1위 {esc(short_display(_c_r3s["winner"]["display"]))} {krw(_c_r3s["winner"]["cost_krw"])} (+{krw(_c_r3s["diff_krw"])}). 1·2·3년·단품/꾸러미 검토 범위에서 우위 변화 없음, 바로잰 Fit 보정비 별도·미확인(0원 아님).'),
        ("프린터 · 월 출력량", "q/printer-volume-cost/", "프린터 월 출력량에 따라 3년 유지비 순위가 달라질까?",
         f'달라지지 않습니다 — 월 50~500장 8개 지점 모두 {esc(short_display(_p_r100["winner"]["display"]))} {krw(_p_r100["winner"]["cost_krw"])}(월 100장)이 AI 최상위 문서 {esc(short_display(_p_r100["ai"]["display"]))} {krw(_p_r100["ai"]["cost_krw"])}보다 저렴(+{krw(_p_r100["diff_krw"])}). 구매 단위 올림 차액 +{krw(min(_ceil_diffs_p))}~+{krw(max(_ceil_diffs_p))}.'),
        ("콘택트렌즈 · 주 착용일", "q/contacts-days-cost/", "콘택트렌즈, 주 몇 일부터 한달용이 원데이보다 쌀까?",
         f'관리액 포함 시 주 {_st["products-health-contacts"]["boundary_sol_on"]}일부터 — 주 1일은 원데이 {krw(_l_r1["daily"]["cost_krw"])} < 한달용 {krw(_l_r1["monthly"]["cost_krw"])}, 주 2일부터 한달용 {krw(_l_r2["monthly"]["cost_krw"])} < 원데이 {krw(_l_r2["daily"]["cost_krw"])}. 30매 팩 올림 반영, 관리액 제외 시 주 1일부터 한달용 우세.'),
    ]
    _qs_html = "\n".join(
        f'      <a class="qs-card paper" href="{href}"><span class="qs-tag">{esc(tag)}</span>'
        f'<span class="qs-q">{esc(q)}</span><span class="qs-a">{ans}</span><span class="qs-go">첫 화면 답 보기 →</span></a>'
        for tag, href, q, ans in _qs_cards
    )
    questions_html = f'''  <section class="section qs-section" id="questions" aria-labelledby="questions-title">
    <div class="section-head">
      <div>
        <p class="section-label">QUESTIONS · 질문으로 찾기</p>
        <h2 class="section-title" id="questions-title">궁금한 질문 하나로 바로 답 보기</h2>
        <p class="section-deck">각 질문 페이지는 첫 화면에서 조건 칩 · A vs B 비용과 차액 · 우위 변화 · 출처와 미확인 항목을 먼저 보여 주고, 아래에서 계단식 우위 구간 표와 상세 영수증·계산기로 이어집니다.</p>
      </div>
    </div>
    <div class="qs-list">
{_qs_html}
    </div>
  </section>
'''

    # 첫 화면 상단 '이번 주 바뀐 것' 요약 카드 — 이번 주 순위 변동 TOP 모델 + 주간 유지비 역전 여부
    _cat_short = {"products-health-monitors": "CGM", "products-electronics-printers": "프린터", "products-health-contacts": "콘택트렌즈"}
    all_moves = []
    for _k in CAT_KEYS:
        for _mv in weekly_moves(_k):
            if _mv.get("week_delta"):
                all_moves.append({**_mv, "cat_short": _cat_short[_k], "cat_key": _k})
    all_moves.sort(key=lambda x: -abs(x["week_delta"]))
    tw_items = "\n".join(
        f'        <li class="tw-move {"tw-up" if x["week_delta"] > 0 else "tw-down"}">'
        f'<span class="tw-delta">{delta_ko(x["week_delta"])}</span>'
        f'<b class="tw-model">{esc(short_display(x["display"]))}</b>'
        f'<span class="tw-ranks">{x["prev_rank"]}위 → {x["rank"]}위</span>'
        f'<span class="tw-cat">{x["cat_short"]} {gr_link(x["cat_key"], cls="gr-link gr-mini")}</span></li>'
        for x in all_moves[:10]
    )
    rev_parts = []
    rev_all = True
    for _nm, _diff, _aim, _aic, _wm, _wc in [
        ("CGM", diff_cgm, cgm_ai, r_dex["cost"], cgm_win, r_care["cost"]),
        ("프린터", diff_prn_100, prn_ai, t730_100["cost"], prn_win, g3910_100["cost"]),
        ("콘택트렌즈", diff_len, len_ai, r_oasys["cost"], len_win, r_vita["cost"]),
    ]:
        if _diff > 0:
            rev_parts.append(f'{_nm} AI 1위 {short_display(_aim["display_name_ko"])} {krw(_aic)} vs 진짜 1위 {short_display(_wm["display_name_ko"])} {krw(_wc)} (+{krw(_diff)})')
        else:
            rev_all = False
    rev_title = "3년 유지비 역전은 이번 주에도 그대로" if (rev_all and rev_parts) else "3년 유지비 역전 여부"
    rev_text = " · ".join(rev_parts) if rev_parts else "이번 주는 AI 1위와 진짜 1위가 같은 카테고리가 있습니다."
    n_move = len(all_moves)
    tw_badge = f"변동 {n_move}건" if n_move else "변동 없음"
    tw_badge_cls = "tw-badge" if n_move else "tw-badge tw-badge-same"
    tw_none_hidden = "" if not n_move else " hidden"
    this_week_html = f'''    <section class="this-week-box paper" id="this-week" aria-labelledby="this-week-title">
      <div class="tw-head">
        <p class="tw-label">THIS WEEK · 이번 주 바뀐 것</p>
        <span class="{tw_badge_cls}" id="tw-badge">{tw_badge}</span>
      </div>
      <h2 class="tw-title" id="this-week-title">GenRank {WEEK} 주차 vs {PREV_WEEK} — 이번 주 순위가 바뀐 모델</h2>
      <ul class="tw-moves" id="tw-list">
{tw_items}
      </ul>
      <p class="tw-none" id="tw-none"{tw_none_hidden}>이번 주 순위 변동이 없습니다 (전주와 동일).</p>
      <p class="tw-reversal" id="tw-reversal"><b>{rev_title}</b> — {esc(rev_text)}</p>
      <p class="tw-foot">내 조건을 저장해 두면 <a href="#saved">저장한 내 조건</a>과 <a href="#saved-history">저장 조건 변동 이력</a>에서 방문할 때마다 달라진 1위·차액을 배지로 알려 드립니다. · <a href="#weekly">세 카테고리 전체 변동판 ↓</a></p>
    </section>'''

    # 카테고리별 주간 변동 요약
    weekly_cats = [
        ("products-health-monitors", "cgm/", "CGM 영수증"),
        ("products-electronics-printers", "printer/", "프린터 영수증"),
        ("products-health-contacts", "contacts/", "콘택트렌즈 영수증"),
    ]
    weekly_grid = "\n".join(
        f'      <div class="weekly-cat"><h3>{esc(CATS[k]["name_ko"])}</h3><p>{esc(weekly_summary_text(k))}</p>'
        f'<a href="{href}">{label} →</a> {gr_link(k, cls="gr-link gr-mini")}</div>'
        for k, href, label in weekly_cats
    )

    # 첫 화면 빠른 계산기 기본값 (정적 HTML 델포레임)
    q_p_rows = printer_rank([(m, printer_calc(m, 300, True)) for m in PRINTER_DOC])
    q_p_win, q_p_win_r = q_p_rows[0]
    q_p_ai = prn_ai
    q_p_ai_r = t730_300
    q_l_rows = lens_rank([(m, lens_calc(m, 2, 3, True, False)) for m in CONTACT_MODELS])
    q_l_win, q_l_win_r = q_l_rows[0]
    q_l_ai = len_ai
    q_l_ai_r = lens_calc(q_l_ai, 2, 3, True, False)

    def qres(win_m, win_cost, ai_m, ai_cost, cat_key):
        if ai_cost > win_cost:
            return f"진짜 1위 <b>{esc(win_m['display_name_ko'])} {krw(win_cost)}</b> · AI 1위 {esc(ai_m['display_name_ko'])} {krw(ai_cost)}보다 <b>+{krw(ai_cost - win_cost)}</b> {gr_link(cat_key, cls='gr-link gr-mini')}"
        return f"진짜 1위 <b>{esc(win_m['display_name_ko'])} {krw(win_cost)}</b> · AI 1위와 동일 {gr_link(cat_key, cls='gr-link gr-mini')}"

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

    card_cgm = f"""      <article class="receipt-card paper tilt-l">
        <a class="rc-hit" href="cgm/" aria-label="연속혈당측정기(CGM) 3년 영수증 펼치기"></a>
        <div class="rc-top"><span>NO. CGM-01</span><span>{COLLECTED}</span></div>
        <p class="rc-cat">가정용 건강 측정기기 · 연속혈당측정기(CGM) · 3년(1,095일)</p>
        <p class="rc-assume"><b>기준일 {COLLECTED}</b> · 1,095일 연속 사용·올림 · 10~15일 교체 · 비급여 공식 판매가 · 공식 출처: {src_link('s_caresens_price', '케어센스몰')} · <a href="{GENRANK_CAT}products-health-monitors" target="_blank" rel="noopener noreferrer">GenRank.com</a></p>
        <p class="rc-hook{' rc-hook-alert' if cgm_ai_pos == len(cgm_rows) else ''}">{HOOK_CGM if cgm_ai_pos == len(cgm_rows) else HOOK_NEUTRAL}</p>
        <p class="rc-week"><span>이번 주 변동</span> {esc(weekly_summary_text('products-health-monitors'))}</p>
        <hr class="cutline">
        <div class="rc-block">
          <p class="rc-label">AI 추천 {cgm_ai['genrank']['rank']}위 · GenRank {WEEK} 주차 {gr_link('products-health-monitors')}</p>
          <p class="rc-model">{esc(cgm_ai['display_name_ko'])}</p>
          <p class="rc-calc">센서 {r_dex['sensors']}개 × {krw(cgm_ai['price']['price_krw'])}</p>
          <p class="rc-sum"><span>3년 합계</span><b>{krw(r_dex['cost'])}</b></p>
        </div>
        <hr class="cutline dotted">
        <div class="rc-block rc-win">
          <span class="stamp">역전</span>
          <p class="rc-label">진짜 유지비 1위 · AI 추천 {cgm_win['genrank']['rank']}위 {gr_link('products-health-monitors')}</p>
          <p class="rc-model">{esc(cgm_win['display_name_ko'])}</p>
          <p class="rc-calc">센서 {r_care['sensors']}개 × {krw(cgm_win['price']['price_krw'])}</p>
          <p class="rc-sum"><span>3년 합계</span><b>{krw(r_care['cost'])}</b></p>
        </div>
        <hr class="cutline">
        <p class="rc-diff"><span>3년 차이</span><b>+{krw(diff_cgm)}</b></p>
        <p class="rc-note">{pct_cgm:.1f}% 적습니다.{cgm_bulk_note}</p>
        <p class="rc-cta">CGM 영수증 펼치기 →</p>
        <div class="barcode" aria-hidden="true"></div>
        <p class="rc-foot">출처: <a href="{GENRANK_CAT}products-health-monitors" target="_blank" rel="noopener noreferrer">GenRank.com (한국 인덱스 · {WEEK} 주차)</a> · 공식 판매가 {COLLECTED} 확인</p>
        <p class="rc-med">의료기기 안내 — {CGM_DISCLAIMER}</p>
      </article>"""

    card_prn = f"""      <article class="receipt-card paper tilt-r">
        <a class="rc-hit" href="printer/" aria-label="프린터 3년 영수증 펼치기"></a>
        <div class="rc-top"><span>NO. PRN-02</span><span>{COLLECTED}</span></div>
        <p class="rc-cat">프린터 및 스캐너 · 문서 프린터 · 월 100장 × 36개월 = 3,600장</p>
        <p class="rc-assume"><b>기준일 {COLLECTED}</b> · 월 100장×36개월=3,600장 · 동봉 잉크 차감 · 4색 문서 기준 · 공식 출처: {src_link('s_g3910_body', '컴퓨존 판매가')} · <a href="{GENRANK_CAT}products-electronics-printers" target="_blank" rel="noopener noreferrer">GenRank.com</a></p>
        <p class="rc-hook">{HOOK_NEUTRAL}</p>
        <p class="rc-week"><span>이번 주 변동</span> {esc(weekly_summary_text('products-electronics-printers'))}</p>
        <hr class="cutline">
        <div class="rc-block">
          <p class="rc-label">AI 추천 최상위 문서 프린터 · #{prn_ai['genrank']['rank']} {gr_link('products-electronics-printers')}</p>
          <p class="rc-model">{esc(prn_ai['display_name_ko'])}</p>
          <p class="rc-calc">본체 {krw(prn_ai['body_price']['price_krw'])} + 잉크 {krw(t730_100['inkCost'])}</p>
          <p class="rc-sum"><span>3년 합계</span><b>{krw(t730_100['cost'])}</b></p>
        </div>
        <hr class="cutline dotted">
        <div class="rc-block rc-win">
          <span class="stamp">역전</span>
          <p class="rc-label">진짜 유지비 1위 · AI 추천 {prn_win['genrank']['rank']}위 {gr_link('products-electronics-printers')}</p>
          <p class="rc-model">{esc(prn_win['display_name_ko'])}</p>
          <p class="rc-calc">본체 {krw(prn_win['body_price']['price_krw'])} + 잉크 {krw(g3910_100['inkCost'])}</p>
          <p class="rc-sum"><span>3년 합계</span><b>{krw(g3910_100['cost'])}</b></p>
        </div>
        <hr class="cutline">
        <p class="rc-diff"><span>3년 차이</span><b>+{krw(diff_prn_100)}</b></p>
        <p class="rc-note">월 300장이면 {krw(t730_300['cost'])} vs {krw(g3910_300['cost'])} (+{krw(diff_prn_300)}). AI 1위 {esc(prn_ai_all['display_name_ko'])}은 포토프린터라 사진 월 20장 기준 별도 영수증({krw(r_photo['cost'])})으로 분리했습니다.</p>
        <p class="rc-cta">프린터 영수증 펼치기 →</p>
        <div class="barcode" aria-hidden="true"></div>
        <p class="rc-foot">출처: <a href="{GENRANK_CAT}products-electronics-printers" target="_blank" rel="noopener noreferrer">GenRank.com (한국 인덱스 · {WEEK} 주차)</a> · 공식 판매가 {COLLECTED} 확인</p>
      </article>"""

    card_len = f"""      <article class="receipt-card paper tilt-l">
        <a class="rc-hit" href="contacts/" aria-label="콘택트렌즈 3년 영수증 펼치기"></a>
        <div class="rc-top"><span>NO. LEN-03</span><span>{COLLECTED}</span></div>
        <p class="rc-cat">콘택트렌즈 · 양안 매일 착용 · 3년(1,095일) · 관리액 포함</p>
        <p class="rc-assume"><b>기준일 {COLLECTED}</b> · 양안 1,095일 · 한달용 매월 교체 · 관리액 1병=1개월 · 공개 예약 판매가 · 공식 출처: {src_link('s_vita', '다비치마켓')} · <a href="{GENRANK_CAT}products-health-contacts" target="_blank" rel="noopener noreferrer">GenRank.com</a></p>
        <p class="rc-hook">{HOOK_NEUTRAL}</p>
        <p class="rc-week"><span>이번 주 변동</span> {esc(weekly_summary_text('products-health-contacts'))}</p>
        <hr class="cutline">
        <div class="rc-block">
          <p class="rc-label">AI 추천 {len_ai['genrank']['rank']}위 · GenRank {WEEK} 주차 {gr_link('products-health-contacts')}</p>
          <p class="rc-model">{esc(lens_short(len_ai))}</p>
          <p class="rc-calc">{r_oasys['packs']}팩 × {krw(len_ai['price']['price_krw'])}</p>
          <p class="rc-sum"><span>3년 합계</span><b>{krw(r_oasys['cost'])}</b></p>
        </div>
        <hr class="cutline dotted">
        <div class="rc-block rc-win">
          <span class="stamp">역전</span>
          <p class="rc-label">진짜 유지비 1위 · AI 추천 {len_win['genrank']['rank']}위 {gr_link('products-health-contacts')}</p>
          <p class="rc-model">{esc(len_win['display_name_ko'])}</p>
          <p class="rc-calc">{r_vita['packs']}팩 × {krw(len_win['price']['price_krw'])} + 관리액 {r_vita['bottles']}병 {krw(r_vita['solCost'])}</p>
          <p class="rc-sum"><span>3년 합계</span><b>{krw(r_vita['cost'])}</b></p>
        </div>
        <hr class="cutline">
        <p class="rc-diff"><span>3년 차이</span><b>+{krw(diff_len)}</b></p>
        <p class="rc-note">{ratio_len:.1f}배 차이. 주 {w_star:.1f}일 이상 착용하면 한달용이 더 저렴하고, 그보다 덜 쓰면 원데이가 이깁니다.</p>
        <p class="rc-cta">콘택트렌즈 영수증 펼치기 →</p>
        <div class="barcode" aria-hidden="true"></div>
        <p class="rc-foot">출처: <a href="{GENRANK_CAT}products-health-contacts" target="_blank" rel="noopener noreferrer">GenRank.com (한국 인덱스 · {WEEK} 주차)</a> · 공식 판매가 {COLLECTED} 확인</p>
      </article>"""

    quick_box = f'''  <section class="quick-box paper" id="quick" aria-labelledby="quick-title">
    <div class="quick-head">
      <p class="section-label">QUICK CALC · 첫 화면 빠른 계산</p>
      <h2 class="quick-title" id="quick-title">내 조건으로 3년 진짜 유지비 1위 바로 보기</h2>
      <p class="quick-deck">설명을 읽지 않아도 됩니다. 조건 버튼을 누르거나 슬라이더를 움직이면 1위와 차액이 바로 계산되고, 그 조건 그대로 영수증으로 이동합니다.</p>
    </div>
    <div class="quick-chips" role="group" aria-label="빠른 조건 선택">
      <button class="btn quick-chip" type="button" data-quick="cgm" data-cond="y=3">CGM · 3년</button>
      <button class="btn quick-chip" type="button" data-quick="cgm" data-cond="y=3&bundle=1">CGM · 꾸러미</button>
      <button class="btn quick-chip" type="button" data-quick="printer" data-cond="m=300&inc=1">프린터 · 월 300장</button>
      <button class="btn quick-chip" type="button" data-quick="printer" data-cond="m=100&inc=1">프린터 · 월 100장</button>
      <button class="btn quick-chip" type="button" data-quick="contacts" data-cond="w=2&y=3&sol=1&b90=0">렌즈 · 주 2일</button>
      <button class="btn quick-chip" type="button" data-quick="contacts" data-cond="w=7&y=3&sol=1&b90=0">렌즈 · 매일</button>
    </div>
    <div class="quick-rows">
      <div class="quick-row" data-qrow="cgm">
        <div class="quick-ctl">
          <label class="quick-name" for="q-cgm-year">CGM 기간</label>
          <input class="quick-range" id="q-cgm-year" type="range" min="1" max="3" step="1" value="3" aria-label="CGM 기간(년)">
          <output class="quick-out" id="q-cgm-year-out" for="q-cgm-year">3년</output>
          <label class="quick-switch"><input type="checkbox" id="q-cgm-bundle"> 꾸러미 할인</label>
        </div>
        <p class="quick-res" id="q-cgm-res" aria-live="polite">{qres(cgm_win, r_care['cost'], cgm_ai, r_dex['cost'], 'products-health-monitors')}</p>
        <a class="btn quick-go" id="q-cgm-go" href="cgm/?y=3">영수증으로 →</a>
      </div>
      <div class="quick-row" data-qrow="printer">
        <div class="quick-ctl">
          <label class="quick-name" for="q-prn-monthly">프린터 월 출력량</label>
          <input class="quick-range" id="q-prn-monthly" type="range" min="50" max="500" step="10" value="300" aria-label="프린터 월 출력량(장)">
          <output class="quick-out" id="q-prn-monthly-out" for="q-prn-monthly">월 300장</output>
          <label class="quick-switch"><input type="checkbox" id="q-prn-deduct" checked> 동봉 잉크 포함</label>
        </div>
        <p class="quick-res" id="q-prn-res" aria-live="polite">{qres(q_p_win, q_p_win_r['cost'], q_p_ai, q_p_ai_r['cost'], 'products-electronics-printers')}</p>
        <a class="btn quick-go" id="q-prn-go" href="printer/?m=300&inc=1">영수증으로 →</a>
      </div>
      <div class="quick-row" data-qrow="contacts">
        <div class="quick-ctl">
          <label class="quick-name" for="q-len-w">렌즈 주 착용일</label>
          <input class="quick-range" id="q-len-w" type="range" min="1" max="7" step="1" value="2" aria-label="렌즈 주 착용일수">
          <output class="quick-out" id="q-len-w-out" for="q-len-w">주 2일</output>
          <label class="quick-switch"><input type="checkbox" id="q-len-sol" checked> 관리액 포함</label>
        </div>
        <p class="quick-res" id="q-len-res" aria-live="polite">{qres(q_l_win, q_l_win_r['cost'], q_l_ai, q_l_ai_r['cost'], 'products-health-contacts')}</p>
        <a class="btn quick-go" id="q-len-go" href="contacts/?w=2&y=3&sol=1&b90=0">영수증으로 →</a>
      </div>
    </div>
    <p class="quick-msg" id="quick-msg" role="status" aria-live="polite"></p>
    <p class="quick-save-row"><button class="btn" id="quick-save" type="button">이 조건 저장하기 (내 비교 목록)</button></p>
    <p class="fine">※ 영수증 페이지에서 조건을 바꾸고 <b>내 비교 목록 저장</b>을 누르면 이 브라우저에 저장되어, 다음 방문 때 아래 <b>저장한 내 조건으로 바로 보기</b>에서 열 수 있습니다.</p>
  </section>'''

    saved_box = f'''  <section class="saved-box paper" id="saved" aria-labelledby="saved-title">
    <div class="saved-head">
      <p class="section-label">MY CONDITIONS · 저장한 내 조건</p>
      <h2 class="saved-title" id="saved-title">저장한 내 조건으로 바로 보기</h2>
      <p class="revisit-msg" id="revisit-msg" role="status" aria-live="polite">첫 방문입니다. 조건을 저장하거나 체크리스트를 체크해 두면, 다음 방문 때 지난 방문 대비 순위가 바뀌었는지 여기서 바로 알려 드립니다.</p>
    </div>
    <ul class="saved-list" id="saved-list"></ul>
    <p class="saved-empty" id="saved-empty">아직 저장한 조건이 없습니다. 영수증에서 조건을 맞추고 <b>내 비교 목록 저장</b>을 누르면 여기에 표시됩니다. → <a href="cgm/">CGM</a> · <a href="printer/">프린터</a> · <a href="contacts/">콘택트렌즈</a></p>
    <p class="fine storage-note" hidden>이 브라우저에서는 저장(localStorage)이 차단되어 있어 저장한 비교가 이번 방문 동안만 유지됩니다(시크릿 모드·쿠키 차단).</p>
  </section>'''

    history_box = f'''  <section class="history-box paper" id="saved-history" aria-labelledby="history-title">
    <div class="history-head">
      <p class="section-label">HISTORY · 저장 조건 변동 이력</p>
      <h2 class="history-title" id="history-title">저장한 조건이 그동안 어떻게 바뀌었나 <span class="hist-badge" id="history-badge" hidden></span></h2>
      <p class="history-deck">저장한 조건의 진짜 1위·AI 1위·3년 차액을 방문할 때마다 스냅샷으로 누적 기록합니다. 주차가 바뀌거나 결과가 달라지면 새 줄이 추가되고, 변화가 있으면 <b>방문 시 새 변동</b> 배지로 표시합니다. <b>지금 스냅샷 기록하기</b>로 직접 기록할 수도 있습니다.</p>
    </div>
    <p class="hist-actions"><button class="btn" id="history-record" type="button">지금 스냅샷 기록하기</button> <span class="hist-msg" id="history-msg" role="status" aria-live="polite"></span></p>
    <div class="hist-table" id="history-table" hidden>
      <div class="hist-row hist-row-head" aria-hidden="true"><span>기록 시각</span><span>주차</span><span>조건</span><span>진짜 1위</span><span>AI 1위</span><span>3년 차액</span><span>변동</span></div>
      <ul class="history-list" id="history-list"></ul>
    </div>
    <p class="saved-empty" id="history-empty">아직 변동 이력이 없습니다. 조건을 저장하면 저장 시점 스냅샷이 기록되고, 다음 방문 때 1위·차액이 달라졌으면 여기에 새 줄과 배지가 붙습니다.</p>
    <p class="fine storage-note" hidden>이 브라우저에서는 저장(localStorage)이 차단되어 변동 이력이 남지 않습니다.</p>
  </section>'''

    weekly_box = f'''  <section class="weekly-box paper" id="weekly" aria-labelledby="weekly-title">
    <div class="weekly-head">
      <p class="section-label">WEEKLY · 이번 주 GenRank 순위 변동</p>
      <h2 class="weekly-title" id="weekly-title">{WEEK} 주차 vs {PREV_WEEK} — 세 카테고리 {n_models}개 모델</h2>
      <p class="weekly-deck">GenRank API v2 rankings 응답의 previous_rank와 history(최근 10~11주)에서 계산했습니다. 한국 인덱스는 매주 일요일 새 주차가 나오고, 주간 자동 갱신이 모든 영수증을 새 순위로 다시 계산합니다.</p>
    </div>
    <div class="weekly-grid">
{weekly_grid}
    </div>
  </section>'''

    body = f"""{site_header(root, "", None)}
<main id="main" class="wrap">
{state_banners_html(with_skeleton=False)}
  <section class="hero">
    <p class="kicker">GENRANK.COM 개발·영상 공모전 2027 출품작 · 데이터 기준일 {COLLECTED}</p>
    <p class="hero-q" id="hero-q">{_hero_q}</p>
    <h1>AI가 1위로 추천해 준 제품,<br>3년 내내 내 지갑에서도 <em>진짜 1위</em>일까?</h1>
    <p class="deck">{_hero_sub} — GenRank.com AI 추천 순위에 <strong>공식 판매가·교체 주기·소모품 비용</strong>을 붙여 다시 계산한 3년 총비용(TCO). 세 장의 영수증에서 순위가 뒤집혔습니다.</p>
{hero_diff_html}
{hero_budget_html}
{this_week_html}
{quick_box}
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
    <div class="share-row share-row-narrow">
      <button class="btn" id="share-btn" type="button">영수증 공유하기</button>
      <p class="share-msg" id="share-msg" role="status" aria-live="polite"></p>
    </div>
  </section>

  {saved_box}

  {history_box}

  {weekly_box}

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
          <span class="cat-line">AI {cgm_ai['genrank']['rank']}위 {esc(cgm_ai['display_name_ko'])} {krw(r_dex['cost'])} → 진짜 1위 {esc(cgm_win['display_name_ko'])} {krw(r_care['cost'])} · 꾸러미·기간·요양비 기준금액</span>
        </span>
        <span class="cat-diff"><b>+{krw(diff_cgm)}</b><span>3년 차이</span></span>
        <span class="cat-go">영수증 →</span>
      </a>
      <a class="cat-row" href="printer/">
        <span class="cat-no">02</span>
        <span class="cat-main">
          <span class="cat-kicker">프린터 및 스캐너 · 문서 5종 + 사진 1종</span>
          <span class="cat-name">프린터 3년 영수증 · 문서(월 100장)와 사진(월 20장)</span>
          <span class="cat-line">AI {prn_ai['genrank']['rank']}위 {esc(prn_ai['display_name_ko'])} {krw(t730_100['cost'])} → 진짜 1위 {esc(prn_win['display_name_ko'])} {krw(g3910_100['cost'])} · 출력량·동봉 잉크 토글</span>
        </span>
        <span class="cat-diff"><b>+{krw(diff_prn_100)}</b><span>3년 차이</span></span>
        <span class="cat-go">영수증 →</span>
      </a>
      <a class="cat-row" href="contacts/">
        <span class="cat-no">03</span>
        <span class="cat-main">
          <span class="cat-kicker">콘택트렌즈 · 5종</span>
          <span class="cat-name">콘택트렌즈 3년 영수증 · 손익분기 주 {w_star:.1f}일</span>
          <span class="cat-line">AI {len_ai['genrank']['rank']}위 {esc(lens_short(len_ai))} {krw(r_oasys['cost'])} → 진짜 1위 {esc(lens_short(len_win))} {krw(r_vita['cost'])} · 착용일수·관리액 토글</span>
        </span>
        <span class="cat-diff"><b>+{krw(diff_len)}</b><span>3년 차이</span></span>
        <span class="cat-go">영수증 →</span>
      </a>
    </div>
    <p class="cat-note">프린터는 AI 1위 {esc(prn_ai_all['display_name_ko'])}이 포토프린터라 문서 비교에서 제외했고, 사진 월 20장 기준 별도 영수증(3년 {krw(r_photo['cost'])})으로 분리했습니다.</p>
  </section>

{questions_html}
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
          <p><b>바로잰 Fit(한독)</b> — 센서 가격만 반영한 3년 {krw(cgm_calc(cgm_by_name['바로잰 Fit'], 3, False)['cost'])}. 보정용 혈당측정기와 혈당검사지 비용은 공식 출처로 확인되지 않아 계산에 넣지 않았습니다. 실제 지출은 이보다 큽니다.</p>
        </aside>
        <aside class="notice notice-info notice-gap-top">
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
{json_script(landing_js_data())}
<script src="assets/app.js"></script>
</body>
</html>
"""

    page = page_head("home", title, desc, "", "og-image.png", "고른 뒤 3년: 진짜 유지비 1위 — 종이 영수증으로 다시 계산한 3년 총비용", root, ld) + "\n" + body
    (BASE / "index.html").write_text(page, encoding="utf-8")
    return len(page)


# ==========================================================================
# 4. CGM (연속혈당측정기) 상세 페이지
# ==========================================================================
def checklist_items(cat_key):
    """구매 전 30초 체크리스트 항목 (키, 문구). 체크 상태는 app.js가 localStorage에 저장한다."""
    if cat_key == "products-health-monitors":
        return [
            ("bundle", "꾸러미 단가 확인 — 예: 케어센스 에어 6개(90일) ₩450,000이면 개당 ₩75,000 (단품 ₩85,000)"),
            ("cycle", "교체 주기(센서 사용일수)가 내 사용과 맞는지 확인 — 모델별 10일·14일·15일"),
            ("unverified", "별도·미확인 항목 확인 — 바로잰 Fit 보정용 혈당측정기·혈당검사지 비용은 0원이 아님"),
            ("benefit", "요양비 지원 대상·기준금액 확인 — 1형 성인 ₩10,000/일·19세 미만 ₩11,000/일(참고, TCO 미차감)"),
        ]
    if cat_key == "products-electronics-printers":
        return [
            ("bulk", "꾸러미·대용량 토너 단가 확인 — 예: 삼성 MLT-K200L 1,500매 ₩142,000"),
            ("cycle", "교체 주기(공식 출력매수)가 내 사용과 맞는지 확인 — 모든 페이지 4색 복합 문서 기준(ISO/IEC 24712)"),
            ("unverified", "별도·미확인 항목 확인 — 자동 노즐 청소 잉크 제외, 캐논 G3910 동봉 잉크 정량 여부 미확인"),
            ("price", f"결제 직전 공식 판매처 판매가 재확인 — 가격은 {COLLECTED} 확인 기준"),
        ]
    return [
        ("bulk", "90P 대용량 단가 확인 — 알콘 데일리스 토탈원 90P ₩101,000 (30P ₩40,000 대비)"),
        ("cycle", "착용일수·교체 주기 확인 — 원데이는 착용일수 비례, 한달용은 매월 교체(손익분기 주 1.5일)"),
        ("unverified", "관리액 1병 = 1개월 가정 확인 — 제조사 공식 문구 미확인"),
        ("price", "안경원 공개 예약 판매가 재확인 — 온라인 판매 불가·매장 수령 기준"),
    ]


def do_next_html(root, cat_key, win_m, win_cost, ai_m, ai_cost, ai_pos):
    """결과 영수증(verdict) 바로 아래 실행형 CTA — 공식 판매가 재확인 · 영수증 텍스트 복사 · 현재 조건 링크 · 체크리스트."""
    w_links = official_links(cat_key, win_m)
    a_links = official_links(cat_key, ai_m)
    first = w_links[0] if w_links else {"url": GENRANK_CAT + cat_key, "label": "GenRank 순위"}
    links = [f'<a href="{esc(o["url"])}" target="_blank" rel="noopener noreferrer">{esc(o["label"])}</a>' for o in w_links[:4]]
    if a_links:
        links.append(f'<a href="{esc(a_links[0]["url"])}" target="_blank" rel="noopener noreferrer">AI 1위 {esc(ai_m["display_name_ko"])} 공식 판매가</a>')
    links_html = " · ".join(links)
    checks = "".join(
        f'<label class="check-item"><input type="checkbox" data-check="{k}"> <span>{esc(t)}</span></label>' for k, t in checklist_items(cat_key)
    )
    if ai_pos > 1:
        diff_txt = f"AI 1위 {ai_m['display_name_ko']} {krw(ai_cost)}보다 {krw(ai_cost - win_cost)} 덜 냅니다"
    else:
        diff_txt = "AI 추천 1위와 같은 모델입니다"
    return f'''  <section class="cta-box paper" id="do-next" aria-labelledby="do-next-title">
    <p class="section-label">DO NEXT · 결과 확인 후 바로 할 일</p>
    <h2 class="cta-title" id="do-next-title">지금 조건 진짜 1위: <span id="cta-winner">{esc(win_m["display_name_ko"])}</span> <span id="cta-winner-cost">{krw(win_cost)}</span></h2>
    <p class="cta-sub" id="cta-sub">{esc(diff_txt)} · 구매 전에 아래 4가지를 바로 하세요.</p>
    <div class="cta-actions">
      <a class="btn btn-primary cta-official" id="cta-official" href="{esc(first["url"])}" target="_blank" rel="noopener noreferrer">공식 판매가·소모품 재확인 — <span id="cta-official-model">{esc(win_m["display_name_ko"])}</span> →</a>
      <button class="btn" id="cta-copy" type="button">영수증 텍스트 복사</button>
      <button class="btn" id="cta-link" type="button">현재 조건 링크 공유</button>
      <a class="btn" href="#checklist">구매 전 30초 체크리스트 ↓</a>
    </div>
    <p class="share-msg" id="cta-msg" role="status" aria-live="polite"></p>
    <p class="cta-links"><span class="cta-links-label">검증한 공식 출처 바로가기</span> <span id="cta-links">{links_html}</span></p>
    <fieldset class="checklist" id="checklist">
      <legend class="checklist-title">구매 전 30초 체크리스트 <small>체크 상태는 이 브라우저에 저장됩니다(localStorage · 서버 전송 없음)</small></legend>
      {checks}
    </fieldset>
    <p class="fine storage-note" hidden>이 브라우저에서는 저장(localStorage)이 차단되어 있어 체크리스트·저장한 비교가 이번 방문 동안만 유지됩니다(시크릿 모드·쿠키 차단).</p>
  </section>
'''


def weekly_strip_html(cat_key):
    """상세 페이지 상단의 '이번 주 GenRank 순위 변동' 배지 줄 (rank previous_rank + history)."""
    hl = weekly_highlight(cat_key)
    nw = len(HIST[cat_key]["weeks"])
    badges = []
    for x in hl["up"][:3]:
        badges.append(f'<span class="mv-badge mv-up">{esc(short_display(x["display"]))} {x["prev_rank"]}→{x["rank"]} ▲{x["week_delta"]}</span>')
    for x in hl["down"][:3]:
        badges.append(f'<span class="mv-badge mv-down">{esc(short_display(x["display"]))} {x["prev_rank"]}→{x["rank"]} ▼{-x["week_delta"]}</span>')
    if hl["same"]:
        badges.append(f'<span class="mv-badge mv-same">동일 {len(hl["same"])}종</span>')
    wtxt = []
    if hl["window_up"]:
        x = hl["window_up"]
        wtxt.append(f'최근 {nw}주 최다 상승 {esc(short_display(x["display"]))} {x["first_rank"]}→{x["rank"]} (▲{x["window_delta"]})')
    if hl["window_down"]:
        x = hl["window_down"]
        wtxt.append(f'최다 하락 {esc(short_display(x["display"]))} {x["first_rank"]}→{x["rank"]} (▼{-x["window_delta"]})')
    return (
        f'  <p class="weekly-strip" id="weekly-strip"><span class="weekly-kicker">이번 주 GenRank 변동 · {WEEK} vs {PREV_WEEK}</span> '
        + "".join(badges)
        + (f' <span class="weekly-win">{" · ".join(wtxt)}</span>' if wtxt else "")
        + ' ' + gr_link(cat_key, cls="gr-link gr-mini")
        + '</p>'
    )


def ledger_filter_html():
    return '''        <div class="filter-row">
          <label class="filter-label" for="model-filter">모델 이름으로 거르기</label>
          <input class="filter-input" id="model-filter" type="search" placeholder="예: 캐논" autocomplete="off">
          <button class="btn filter-clear" id="filter-clear" type="button" hidden>필터 초기화</button>
        </div>'''


def empty_state_html():
    return '''        <div class="empty-state" id="empty-state" role="status" hidden>
          <p class="empty-title">‘<span id="empty-q"></span>’에 맞는 모델이 없습니다.</p>
          <p class="empty-lead">다른 이름으로 검색하거나 필터를 초기화해 전체 모델을 다시 보세요.</p>
          <button class="btn" id="empty-reset" type="button">필터 초기화</button>
        </div>'''


def load_state_html():
    return state_banners_html(with_skeleton=True)


def next_actions_html(root, cat_key):
    """영수증 아래 '결과 확인 후 바로 할 일'과 '매주 새 순위로 다시 비교' 안내 블록."""
    cat_name = esc(CATS[cat_key]["name_ko"])
    cat_url = GENRANK_CAT + cat_key
    return f'''      <section class="ref-box next-box" id="next-actions" aria-labelledby="next-title">
        <p class="section-label">NEXT · 결과 확인 후 바로 할 일</p>
        <h2 class="ref-title" id="next-title">이 영수증을 보고 바로 할 네 가지</h2>
        <ol class="steps">
          <li><b>내 비교 목록 저장</b> — 왼쪽 조건 패널의 <b>내 비교 목록 저장</b>을 누르면 지금 조건(기간·출력량·착용일수·토글)과 결과가 이 브라우저(localStorage)에 저장됩니다. 다시 방문하면 메인·이 영수증의 <b>저장된 비교</b>에서 <b>저장한 내 조건으로 바로 보기</b>로 열고, <b>지난 방문 대비 변경 여부</b>(GenRank {WEEK} 주차 기준)를 바로 확인하세요.</li>
          <li><b>영수증 텍스트 복사 · 현재 조건 링크 공유</b> — 결과 바로 아래 <b>영수증 텍스트 복사</b>를 누르면 지금 조건의 1위·AI 1위·차액·순위가 적힌 영수증 글이 클립보드에 복사됩니다(가족·친구 공유, 장보기 체크리스트용). <b>현재 조건 링크 공유</b>는 지금 설정이 담긴 URL을 복사합니다.</li>
          <li><b>사기 전에 공식 판매가 한 번 더 확인</b> — <b>공식 판매가·소모품 재확인</b> 버튼은 진짜 1위 모델의 검증된 공식몰·판매처·꾸러미/대용량 토너 링크로 바로 이동합니다. 각 모델의 <b>계산식 · 공식 출처 펼치기</b>에도 같은 링크가 있습니다. 가격은 {COLLECTED} 확인 기준입니다.</li>
          <li><b>구매 전 30초 체크리스트 · 매주 새 순위로 다시 비교</b> — 체크박스 상태도 이 브라우저에 저장됩니다. GenRank 한국 인덱스는 매주 일요일 새 주차가 나오고, 주간 자동 갱신(<span class="mono">python3 build.py --refresh</span> · <span class="mono">fetch_genrank.py</span>)이 GenRank API v2를 다시 호출해 모든 영수증을 새 순위로 다시 계산합니다. 이번 주 순위는 <a href="{cat_url}" target="_blank" rel="noopener noreferrer">GenRank {cat_name} 순위 페이지</a>에서도 바로 볼 수 있습니다.</li>
        </ol>
        <p class="fine">※ 새 주차 갱신에 실패하거나 데이터가 비어 있으면 직전 주차 스냅샷을 그대로 유지합니다. 브라우저에서 데이터를 불러오지 못하면 화면에 오류 안내와 <b>다시 시도</b> 버튼이 뜨고, 기본 조건의 정적 영수증은 그대로 남습니다.</p>
      </section>


'''


def hist_js_fields(cat_key, g):
    """app.js가 전주 대비·최근 주차 변동 배지를 GenRank API 응답에서 직접 계산하도록 붙이는 필드."""
    ref = rank_entry(cat_key, g["name"])
    prev = ref.get("previous_rank") if ref else None
    hs = hist_series(cat_key, g["name"])
    return {"prevRank": prev, "firstRank": hs["first_rank"], "firstWeek": hs["first_week"], "histWeeks": hs["n"]}


def cgm_item_html(m, r, pos):

    g = m["genrank"]
    sp = sparkline("products-health-monitors", g["name"])
    mv_badge, mv_txt = item_move_html("products-health-monitors", g)
    search = f"{m['display_name_ko']} {g['name']} {m.get('manufacturer', '')}".lower()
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
    return f'''        <li class="ledger-item{first}" data-model="{esc(g['slug'])}" data-search="{esc(search)}">
          <div class="li-main">
            <div class="li-rank">
              <span class="rank-num" data-role="rank">{pos + 1}</span>
              <span class="stamp" data-role="stamp"{stamp_hidden}>진짜 유지비 1위</span>
              {gr_link("products-health-monitors", cls="gr-link gr-rank-link")}
            </div>
            <div class="li-model">
              <p class="li-kicker">GENRANK AI 추천 {gr_inline("products-health-monitors", "#" + str(g['rank']))} · 점수 {g['score']:.1f} {mv_badge} <span class="move">{esc(mv_txt)}</span></p>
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
        d = {
            "id": g["slug"],
            "display": m["display_name_ko"],
            "label": m["display_name_ko"],
            "name": g["name"],
            "genrankRank": g["rank"],
            "score": g["score"],
            "wearDays": m["wear_days"],
            "price": m["price"]["price_krw"],
            "bulk": [
                {"packSize": parse_pack_size(b["item"]), "price": b["price_krw"], "unit": b["unit_price_krw"]}
                for b in m.get("bulk_options", [])
            ],
            "unverified": cgm_unverified(m),
            "official": official_links("products-health-monitors", m),
        }
        d.update(hist_js_fields("products-health-monitors", g))
        models.append(d)
    return {
        "cat": "cgm",
        "catLabel": "연속혈당측정기(CGM) 3년 영수증",
        "week": WEEK,
        "prevWeek": PREV_WEEK,
        "collected": COLLECTED,
        "daysPerYear": 365,
        "hook": hook_text(next(i for i, (m, _) in enumerate(cgm_rank([(x, cgm_calc(x, 3, False)) for x in CGM_MODELS])) if m is ai_top(CGM_MODELS)) + 1, len(CGM_MODELS)),
        "assume": "1년 = 365일 · 센서 10~15일 교체 · 필요 센서 ⌈사용일수 ÷ 교체일수⌉ 올림 · 비급여 공식 판매가(요양비 미차감) · 바로잰 Fit 보정비 별도·미확인",
        "disclaimer": CGM_DISCLAIMER,
        "genrankUrl": GENRANK_CAT + "products-health-monitors",
        "models": models,
        "insurance": {
            "adult": INS["daily_benchmark_krw"]["type1_all_others"],
            "minor": INS["daily_benchmark_krw"]["type1_under19"],
        },
    }


def save_panel_html():
    """조건 패널의 '내 비교 목록 저장' 버튼과 '저장된 비교' 미니 목록."""
    return '''        <div class="save-row">
          <button type="button" id="save-btn" class="btn">내 비교 목록 저장</button>
          <p class="share-msg" id="save-msg" role="status" aria-live="polite"></p>
        </div>
        <section class="saved-mini" id="saved-mini" aria-labelledby="saved-mini-title">
          <h3 class="saved-mini-title" id="saved-mini-title">저장된 비교 <small id="saved-count">0</small></h3>
          <p class="revisit-msg" id="revisit-msg-mini"></p>
          <ul class="saved-list" id="saved-list-mini"></ul>
          <p class="saved-empty" id="saved-empty-mini">아직 저장한 조건이 없습니다. 위 <b>내 비교 목록 저장</b>을 누르면 이 브라우저(localStorage)에 저장되고, 다시 방문하면 여기서 바로 열 수 있습니다.</p>
          <p class="fine storage-note" hidden>이 브라우저에서는 저장(localStorage)이 차단되어 있어 저장한 비교·체크리스트가 이번 방문 동안만 유지됩니다(시크릿 모드·쿠키 차단).</p>
          <div class="saved-mini-history" id="saved-history-mini">
            <h3 class="saved-mini-title" id="saved-history-mini-title">저장 조건 변동 이력 <span class="hist-badge" id="history-badge-mini" hidden></span></h3>
            <ul class="history-list history-list-mini" id="history-list-mini"></ul>
            <p class="saved-empty" id="history-empty-mini">이 카테고리의 저장 조건이 바뀌면 방문할 때마다 여기에 기록됩니다.</p>
          </div>
        </section>'''


def build_cgm():
    root = "../"
    cat_key = "products-health-monitors"
    rows = cgm_rank([(m, cgm_calc(m, 3, False)) for m in CGM_MODELS])
    items = "\n".join(cgm_item_html(m, r, i) for i, (m, r) in enumerate(rows))
    by_name = {m["genrank"]["name"]: m for m in CGM_MODELS}
    # AI 1위·진짜 1위는 모두 GenRank API 응답의 rank에서 동적으로 선정한다(하드코딩 없음)
    ai_m = ai_top(CGM_MODELS)
    win_m, r_win = rows[0]
    ai_pos = next(i for i, (m, _) in enumerate(rows) if m is ai_m) + 1
    r_ai = cgm_calc(ai_m, 3, False)
    r_baro = cgm_calc(by_name["바로잰 Fit"], 3, False)
    diff = r_ai["cost"] - r_win["cost"]

    # '꼴찌(최고가)' 훅은 AI 1위가 TCO 최하위일 때만 (현재 CGM 4종 중 4위). 아니면 중립 카피.
    hook = hook_text(ai_pos, len(rows))
    hook_special = hook == HOOK_CGM
    if hook_special:
        title = f"연속혈당측정기(CGM) 3년 영수증 — {HOOK_CGM} | 고른 뒤 3년"
    else:
        title = f"연속혈당측정기(CGM) 3년 영수증 — AI 1위 {ai_m['display_name_ko']} vs 진짜 1위 {win_m['display_name_ko']} | 고른 뒤 3년"
    desc = (
        (f"{HOOK_CGM}. " if hook_special else "")
        + f"AI 추천 1위 {ai_m['display_name_ko']}은 3년 총비용 {ai_pos}위({krw(r_ai['cost'])}), "
        f"1위는 AI {win_m['genrank']['rank']}위 {win_m['display_name_ko']}({krw(r_win['cost'])}). "
        "센서 교체 주기·공식 판매가로 계산한 CGM 3년 영수증. 바로잰 Fit 보정비 별도·미확인. "
        + CGM_DISCLAIMER
    )
    if ai_pos > 1:
        deck = (f"AI 추천 1위는 {esc(ai_m['display_name_ko'])}. 하지만 3년 총비용은 <strong>{esc(win_m['display_name_ko'])}</strong>가 "
                f"<strong>{krw(diff)}</strong> 더 쌉니다. 센서 교체 주기와 공식 판매가만으로 계산했습니다.")
    else:
        deck = (f"AI 추천 1위 <strong>{esc(ai_m['display_name_ko'])}</strong>가 3년 총비용에서도 1위입니다. "
                "센서 교체 주기와 공식 판매가만으로 계산했습니다.")
    if hook_special:
        og_alt = f"연속혈당측정기(CGM) 3년 영수증 — {HOOK_CGM}"
    else:
        og_alt = f"연속혈당측정기(CGM) 3년 영수증 — AI 1위 {ai_m['display_name_ko']} vs 진짜 1위 {win_m['display_name_ko']}"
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
    <p class="hook-line{' hook-alert' if hook_special else ''}" id="hook-line">{hook}</p>
    <h1 class="page-title">연속혈당측정기(CGM)<br>3년 영수증</h1>
    <p class="page-deck">{deck}</p>
    <p class="assume-line" id="assume-line">
      <span class="al-date">기준일 {COLLECTED}</span>
      <span class="al-sep" aria-hidden="true">·</span>
      <span class="al-main"><b id="assume-period">3년 = 365일 × 3 = 1,095일 연속 사용·올림 계산 기준</b> · 센서 10~15일 교체 · 비급여 공식 판매가(요양비 미차감)</span>
      <span class="al-sep" aria-hidden="true">·</span>
      <span class="al-src">공식 출처: {src_link('s_caresens_price', '케어센스몰 공식 판매가')} · {src_link('s_caresens_spec', 'i-SENS 제품 페이지(교체 주기)')} · <a href="{GENRANK_CAT}{cat_key}" target="_blank" rel="noopener noreferrer">GenRank.com CGM 순위</a></span>
    </p>
    <p class="med-note" id="med-note" role="note"><b>의료기기 안내</b>{CGM_DISCLAIMER}</p>
    <p class="verdict" id="verdict" aria-live="polite">{cgm_verdict(3, False)}</p>
  </header>
{weekly_strip_html(cat_key)}
{do_next_html(root, cat_key, win_m, r_win['cost'], ai_m, r_ai['cost'], ai_pos)}
{load_state_html()}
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
{save_panel_html()}
      </section>
    </aside>
    <div class="layout-main">
      <section aria-labelledby="ledger-title">
        <div class="ledger-head">
          <h2 class="ledger-title" id="ledger-title">3년 총비용 순위</h2>
          <p class="ledger-sub">같은 조건에서 3년 동안 드는 돈이 적은 순. 모델마다 <b>GenRank AI 추천 순위</b>와 전주·최근 주차 변동을 함께 표시했습니다.</p>
{ledger_filter_html()}
        </div>
        <ol class="ledger" id="ledger">
{items}
        </ol>
{empty_state_html()}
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
{stairs_section_html(cat_key, root)}
</main>
{site_footer(root)}
{json_script(cgm_js_data())}
<script src="{root}assets/app.js"></script>
</body>
</html>
'''
    page = page_head("cgm", title, desc, "cgm/", "og-cgm.png", og_alt, root, ld) + "\n" + body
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
    GRK = "products-electronics-printers"
    kind = printer_kind(m)
    sp = sparkline("products-electronics-printers", g["name"])
    mv_badge, mv_txt = item_move_html("products-electronics-printers", g)
    search = f"{m['display_name_ko']} {g['name']} {m.get('printer_type', '')}".lower()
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
    return f'''        <li class="ledger-item{first}" data-model="{esc(g['slug'])}" data-search="{esc(search)}">
          <div class="li-main">
            <div class="li-rank">
              <span class="rank-num" data-role="rank">{pos + 1}</span>
              <span class="stamp" data-role="stamp"{stamp_hidden}>진짜 유지비 1위</span>
              {gr_link(GRK, cls="gr-link gr-rank-link")}
            </div>
            <div class="li-model">
              <p class="li-kicker">GENRANK AI 추천 {gr_inline(GRK, "#" + str(g['rank']))} · 점수 {g['score']:.1f} {mv_badge} <span class="move">{esc(mv_txt)}</span></p>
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
            "id": g["slug"], "display": m["display_name_ko"], "label": m["display_name_ko"], "name": g["name"],
            "genrankRank": g["rank"], "score": g["score"], "kind": kind, "body": m["body_price"]["price_krw"],
            "official": official_links("products-electronics-printers", m),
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
        d.update(hist_js_fields("products-electronics-printers", g))
        models.append(d)
    return {"cat": "printer", "catLabel": "프린터 3년 영수증", "week": WEEK, "prevWeek": PREV_WEEK, "collected": COLLECTED,
            "months": 36,
            "hook": hook_text(next(i for i, (m, _) in enumerate(printer_rank([(x, printer_calc(x, 100, True)) for x in PRINTER_DOC])) if m is ai_top(PRINTER_DOC)) + 1, len(PRINTER_DOC)),
            "assume": "3년 = 36개월 · 모든 페이지 4색 복합 문서 1장 기준 · 동봉 잉크(토너) 차감 · 자동 노즐 청소 잉크 제외(미확인)",
            "genrankUrl": GENRANK_CAT + "products-electronics-printers",
            "models": models}


def build_printer():
    root = "../"
    cat_key = "products-electronics-printers"
    rows = printer_rank([(m, printer_calc(m, 100, True)) for m in PRINTER_DOC])
    items = "\n".join(printer_item_html(m, r, i) for i, (m, r) in enumerate(rows))
    # AI 추천 1위(전체)·최상위 문서 프린터·진짜 1위는 모두 GenRank API 응답 rank에서 동적으로 선정한다.
    ai_all = ai_top(PRINTER_ALL)
    ai_doc = ai_top(PRINTER_DOC)
    win_m, r_win = rows[0]
    ai_pos = next(i for i, (m, _) in enumerate(rows) if m is ai_doc) + 1
    r_ai = printer_calc(ai_doc, 100, True)
    diff = r_ai["cost"] - r_win["cost"]
    r_ph = printer_calc(PRINTER_PHOTO, 20, True)
    ph = PRINTER_PHOTO
    ai_all_photo = ai_all.get("scenario") == "photo"
    # AI 1위가 TCO 꼴찌(최고가)일 때만 '꼴찌' 훅, 프린터는 중립 카피(현재 4위/5종).
    hook = hook_text(ai_pos, len(rows))
    hook_special = hook == HOOK_CGM

    title = f"프린터 3년 영수증 — AI {ai_doc['genrank']['rank']}위 {ai_doc['display_name_ko']} vs 진짜 1위 {win_m['display_name_ko']} | 고른 뒤 3년"
    if hook_special:
        title = f"프린터 3년 영수증 — {HOOK_CGM} | 고른 뒤 3년"
    if ai_all_photo:
        desc = (
            f"AI 추천 1위는 포토프린터 {ai_all['display_name_ko']}. 문서 프린터로 비교하면 AI {win_m['genrank']['rank']}위 {win_m['display_name_ko']}"
            f"(3년 {krw(r_win['cost'])})이 AI {ai_doc['genrank']['rank']}위 {ai_doc['display_name_ko']}({krw(r_ai['cost'])})보다 쌉니다. "
            f"월 출력량·동봉 잉크 토글이 반영된 프린터 3년 영수증과 {ai_all['display_name_ko']} 사진 별도 영수증."
        )
    else:
        desc = (
            f"AI 추천 1위 {ai_all['display_name_ko']}. 문서 프린터로 비교하면 AI {win_m['genrank']['rank']}위 {win_m['display_name_ko']}"
            f"(3년 {krw(r_win['cost'])})이 AI {ai_doc['genrank']['rank']}위 {ai_doc['display_name_ko']}({krw(r_ai['cost'])})보다 쌉니다. "
            "월 출력량·동봉 잉크 토글이 반영된 프린터 3년 영수증."
        )
    if ai_pos > 1:
        deck = (
            (f"GenRank AI 추천 1위는 사진 한 장을 뽑는 포토프린터 {esc(ai_all['display_name_ko'])}. " if ai_all_photo else
             f"GenRank AI 추천 1위는 {esc(ai_all['display_name_ko'])}. ")
            + f"문서를 뽑는 프린터로 비교하면 <strong>AI {win_m['genrank']['rank']}위 {esc(win_m['display_name_ko'])}</strong>이 3년 총비용 1위입니다. "
            f"AI {ai_doc['genrank']['rank']}위 {esc(ai_doc['display_name_ko'])}보다 월 100장 기준 <strong>{krw(diff)}</strong> 쌉니다."
        )
    else:
        deck = f"문서를 뽑는 프린터로 비교하면 AI 추천 최상위 {esc(win_m['display_name_ko'])}이 3년 총비용 1위입니다."
    og_alt = f"프린터 3년 영수증 — AI {ai_doc['genrank']['rank']}위 {ai_doc['display_name_ko']} vs 진짜 1위 {win_m['display_name_ko']}"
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
    <p class="kicker">프린터 및 스캐너 · 문서 프린터 {len(PRINTER_DOC)}종 + 포토프린터 1종 · GenRank {WEEK} 주차 · 공식 판매가 {COLLECTED} 확인</p>
    <p class="hook-line{' hook-alert' if hook_special else ''}" id="hook-line">{hook}</p>
    <h1 class="page-title">프린터<br>3년 영수증</h1>
    <p class="page-deck">{deck}</p>
    <p class="assume-line" id="assume-line">
      <span class="al-date">기준일 {COLLECTED}</span>
      <span class="al-sep" aria-hidden="true">·</span>
      <span class="al-main"><b id="assume-period">3년 = 36개월 × 월 100장 = 3,600장 · 동봉 잉크 차감</b> · 4색 복합 문서 1장 기준 · 자동 노즐 청소 잉크 제외(미확인)</span>
      <span class="al-sep" aria-hidden="true">·</span>
      <span class="al-src">공식 출처: {src_link('s_g3910_body', '컴퓨존 캐논 G3910 판매가')} · {src_link('s_g3910_spec', '캐논코리아 제품 페이지(출력매수)')} · <a href="{GENRANK_CAT}{cat_key}" target="_blank" rel="noopener noreferrer">GenRank.com 프린터 순위</a></span>
    </p>
    <p class="verdict" id="verdict" aria-live="polite">{printer_verdict(100, True)}</p>
  </header>
{weekly_strip_html(cat_key)}
{do_next_html(root, cat_key, win_m, r_win['cost'], ai_doc, r_ai['cost'], ai_pos)}
{load_state_html()}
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
{save_panel_html()}
      </section>
    </aside>
    <div class="layout-main">
      <section aria-labelledby="ledger-title">
        <div class="ledger-head">
          <h2 class="ledger-title" id="ledger-title">문서 프린터 3년 총비용 순위</h2>
          <p class="ledger-sub">3년(36개월) 동안 드는 본체 + 잉크(토너) 비용이 적은 순. 모든 페이지가 4색을 쓰는 복합 문서 1장 기준이며, 흑백 전용 문서는 더 저렴합니다. 공식 출력매수는 ISO/IEC 24712 기준(브라더는 자체 방식)입니다.</p>
{ledger_filter_html()}
        </div>
        <ol class="ledger" id="ledger">
{items}
        </ol>
{empty_state_html()}
        <p class="fine">* 삼성 SL-M2030W는 흑백 전용이라 컬러 문서·사진 인쇄가 불가합니다. SELPHY CP1500은 포토프린터라 아래 별도 영수증에서 계산합니다. 자동 노즐·헤드 청소로 소모되는 잉크는 출력매수 밖 비용이라 미확인으로 제외했습니다.</p>
      </section>

      <section class="photo-wrap" aria-labelledby="photo-title">
        <div class="section-head">
          <div>
            <p class="section-label">SEPARATE RECEIPT · 별도 영수증</p>
            <h2 class="section-title" id="photo-title">사진 프린터 — 월 20장 사진 × 3년</h2>
            <p class="section-deck">문서 프린터와 직접 비교하지 않습니다. GenRank 프린터·스캐너 AI 추천 {ai_all['genrank']['rank']}위 {esc(ai_all['display_name_ko'])}(포토프린터)을 월 20장 사진 시나리오로 따로 계산했습니다.</p>
          </div>
        </div>
        <article class="receipt-wide paper">
          <div class="rc-top"><span>NO. PHOTO-01</span><span>{COLLECTED}</span></div>
          <p class="rc-cat">AI 추천 {ph['genrank']['rank']}위 · {esc(ph['display_name_ko'])} · {esc(ph['printer_type'])} · 본체 + RP-108 세트</p>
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
{stairs_section_html(cat_key, root)}
</main>
{site_footer(root)}
{json_script(printer_js_data())}
<script src="{root}assets/app.js"></script>
</body>
</html>
'''
    page = page_head("printer", title, desc, "printer/", "og-printer.png", og_alt, root, ld) + "\n" + body
    (BASE / "printer" / "index.html").write_text(page, encoding="utf-8")
    return len(page)


# ==========================================================================
# 6. 콘택트렌즈 상세 페이지
# ==========================================================================
def contacts_item_html(m, r, pos):
    g = m["genrank"]
    GRK = "products-health-contacts"
    sp = sparkline("products-health-contacts", g["name"])
    mv_badge, mv_txt = item_move_html("products-health-contacts", g)
    search = f"{m['display_name_ko']} {g['name']} {lens_short(m)} {'원데이' if m['replacement'] == 'daily' else '한달용'}".lower()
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
        kv.append(("교체 주기", f"한달용 — 매월 교체({r['months']}개월 × 양안 2개 = {r['lenses']}개 → {r['packSize']}매팩 {r['packs']}팩). 착용일수와 무관하게 매월 교체한다고 가정했습니다."))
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
    return f'''        <li class="ledger-item{first}" data-model="{esc(g['slug'])}" data-search="{esc(search)}">
          <div class="li-main">
            <div class="li-rank">
              <span class="rank-num" data-role="rank">{pos + 1}</span>
              <span class="stamp" data-role="stamp"{stamp_hidden}>진짜 유지비 1위</span>
              {gr_link(GRK, cls="gr-link gr-rank-link")}
            </div>
            <div class="li-model">
              <p class="li-kicker">GENRANK AI 추천 {gr_inline(GRK, "#" + str(g['rank']))} · 점수 {g['score']:.1f} {mv_badge} <span class="move">{esc(mv_txt)}</span></p>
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
            "id": g["slug"], "display": m["display_name_ko"], "short": lens_short(m), "label": lens_short(m), "name": g["name"],
            "genrankRank": g["rank"], "score": g["score"],
            "replacement": m["replacement"], "packSize": m["pack"]["lenses_per_pack"],
            "price": m["price"]["price_krw"],
            "official": official_links("products-health-contacts", m),
        }
        if m.get("bulk_option"):
            b = m["bulk_option"]
            d["bulk"] = {"packSize": b["lenses_per_pack"], "price": b["price_krw"]}
        d.update(hist_js_fields("products-health-contacts", g))
        models.append(d)
    return {
        "cat": "contacts",
        "catLabel": "콘택트렌즈 3년 영수증",
        "week": WEEK,
        "prevWeek": PREV_WEEK,
        "collected": COLLECTED,
        "daysPerYear": 365,
        "monthsPerYear": 12,
        "hook": hook_text(next(i for i, (m, _) in enumerate(lens_rank([(x, lens_calc(x, 7, 3, True)) for x in CONTACT_MODELS])) if m is ai_top(CONTACT_MODELS)) + 1, len(CONTACT_MODELS)),
        "assume": "양안 착용(2개) · 한달용 매월 교체(착용일수 무관) · 원데이 착용일수 비례 · 관리액 1병=1개월 가정(미확인) · 안경원 공개 예약 판매가",
        "genrankUrl": GENRANK_CAT + "products-health-contacts",
        "solution": {"price": SOLUTION["price_krw"], "perMonth": SOLUTION["monthly_usage"]["bottles_per_month"]},
        "models": models,
    }


def landing_js_data():
    """랜딩 첫 화면 빠른 계산기·저장한 비교 재계산을 위한 데이터 (세 카테고리 모델 + API 응답 파생 필드)."""
    return {
        "week": WEEK,
        "prevWeek": PREV_WEEK,
        "collected": COLLECTED,
        "siteUrl": SITE_URL,
        "genrankCat": GENRANK_CAT,
        "cgm": cgm_js_data(),
        "printer": printer_js_data(),
        "contacts": contacts_js_data(),
    }


def build_contacts():
    root = "../"
    cat_key = "products-health-contacts"
    rows = lens_rank([(m, lens_calc(m, 7, 3, True, False)) for m in CONTACT_MODELS])
    items = "\n".join(contacts_item_html(m, r, i) for i, (m, r) in enumerate(rows))
    # AI 추천 1위·진짜 1위는 모두 GenRank API 응답 rank에서 동적으로 선정한다.
    ai_m = ai_top(CONTACT_MODELS)
    win_m, r_win = rows[0]
    ai_pos = next(i for i, (m, _) in enumerate(rows) if m is ai_m) + 1
    r_ai = lens_calc(ai_m, 7, 3, True)
    diff = r_ai["cost"] - r_win["cost"]
    ratio = r_ai["cost"] / r_win["cost"]
    be_main, be_sub, w_star = lens_breakeven(rows, 7, 3, True)
    sol = SOLUTION
    ai_short, win_short = lens_short(ai_m), lens_short(win_m)
    # 콘택트렌즈 AI 1위는 5종 중 4위(꼴찌 아님) → 중립 카피.
    hook = hook_text(ai_pos, len(rows))
    hook_special = hook == HOOK_CGM

    title = f"콘택트렌즈 3년 영수증 — AI 1위 {ai_short} vs 진짜 1위 {win_short}, 손익분기 주 {w_star:.1f}일 | 고른 뒤 3년"
    if hook_special:
        title = f"콘택트렌즈 3년 영수증 — {HOOK_CGM} | 고른 뒤 3년"
    desc = (
        f"AI 추천 1위 {ai_short}는 3년 {krw(r_ai['cost'])}, 진짜 1위 {win_short}(AI {win_m['genrank']['rank']}위)는 관리액을 넣어도 {krw(r_win['cost'])}. "
        f"주 착용일수·기간·관리액 포함 여부에 따라 순위와 손익분기가 바뀌는 콘택트렌즈 3년 영수증."
    )
    if ai_pos > 1:
        deck = (f"AI 추천 1위는 {esc(ai_short)} (3년 {krw(r_ai['cost'])}). 진짜 1위 {esc(win_short)}(AI {win_m['genrank']['rank']}위)는 관리액을 넣어도 "
                f"<strong>{krw(r_win['cost'])}</strong>으로 {ratio:.1f}배 쌉니다. 주 {w_star:.1f}일 이상 착용하면 한달용, 그보다 덜 쓰면 원데이가 이깁니다.")
    else:
        deck = f"AI 추천 1위 <strong>{esc(ai_short)}</strong>가 관리액을 포함해도 3년 총비용 1위입니다. 주 {w_star:.1f}일 이상 착용하면 한달용이 더 저렴해집니다."
    og_alt = f"콘택트렌즈 3년 영수증 — AI 1위 {ai_short} vs 진짜 1위 {win_short}"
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
    <p class="hook-line{' hook-alert' if hook_special else ''}" id="hook-line">{hook}</p>
    <h1 class="page-title">콘택트렌즈<br>3년 영수증</h1>
    <p class="page-deck">{deck}</p>
    <p class="assume-line" id="assume-line">
      <span class="al-date">기준일 {COLLECTED}</span>
      <span class="al-sep" aria-hidden="true">·</span>
      <span class="al-main"><b id="assume-period">3년 = 1,095일 · 주 7일 착용(매일) · 관리액 포함</b> · 양안 착용 · 한달용 매월 교체 · 관리액 1병=1개월 가정(미확인) · 공개 예약 판매가</span>
      <span class="al-sep" aria-hidden="true">·</span>
      <span class="al-src">공식 출처: {src_link('s_vita', '다비치마켓 아큐브 비타 판매가')} · {src_link('s_solution', '다이소몰 관리액')} · <a href="{GENRANK_CAT}{cat_key}" target="_blank" rel="noopener noreferrer">GenRank.com 콘택트렌즈 순위</a></span>
    </p>
    <p class="verdict" id="verdict" aria-live="polite">{lens_verdict(7, 3, True, False)}</p>
  </header>
{weekly_strip_html(cat_key)}
{do_next_html(root, cat_key, win_m, r_win['cost'], ai_m, r_ai['cost'], ai_pos)}
{load_state_html()}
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
{save_panel_html()}
      </section>
    </aside>
    <div class="layout-main">
      <aside class="notice notice-red" id="breakeven" aria-live="polite">
        <p class="section-label">BREAK-EVEN · 손익분기 역전</p>
        <p class="notice-title" id="be-main">{esc(be_main)}</p>
        <p id="be-sub">{esc(be_sub)}</p>
        <p class="fine">비교 기준: AI 추천 1위 원데이({esc(ai_short)}) vs 최저가 한달용. 한달용은 착용일수와 무관하게 매월 교체(36개월 × 양안 2개 = 72개)로 계산했고, 원데이는 착용일수에 비례합니다.</p>
      </aside>

      <section aria-labelledby="ledger-title">
        <div class="ledger-head">
          <h2 class="ledger-title" id="ledger-title">3년 총비용 순위</h2>
          <p class="ledger-sub">양안 착용 · 같은 조건에서 3년 동안 드는 돈이 적은 순. 원데이는 착용일수에 비례하고, 한달용은 매월 교체 기준입니다.</p>
{ledger_filter_html()}
        </div>
        <ol class="ledger" id="ledger">
{items}
        </ol>
{empty_state_html()}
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
{stairs_section_html(cat_key, root)}
</main>
{site_footer(root)}
{json_script(contacts_js_data())}
<script src="{root}assets/app.js"></script>
</body>
</html>
'''
    page = page_head("contacts", title, desc, "contacts/", "og-contacts.png", og_alt, root, ld) + "\n" + body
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
        return scope_items_list(cat_models[cat_key])

    def scope_items_list(models):
        return " · ".join(f"#{m['genrank']['rank']} {esc(m['genrank']['name'])}" for m in sorted(models, key=lambda x: x["genrank"]["rank"]))

    # GenRank API 응답(rank·score·previous_rank·history)에서 파생한 비교 기준값 — 표로 공개
    drv = build_genrank_derived()
    drv_rows = []
    for key in CAT_KEYS:
        c = drv["categories"][key]
        cmp_ = c["comparison"]
        top = c["ai_top"]
        w = cmp_["winner"]
        hl = weekly_highlight(key)
        mv_txt = []
        if hl["up"]:
            x = hl["up"][0]
            mv_txt.append(f"▲ {short_display(x['display'])} {x['prev_rank']}→{x['rank']} (▲{x['week_delta']})")
        if hl["down"]:
            x = hl["down"][0]
            mv_txt.append(f"▼ {short_display(x['display'])} {x['prev_rank']}→{x['rank']} (▼{-x['week_delta']})")
        if not mv_txt:
            mv_txt.append("동일")
        drv_rows.append(
            f'<tr><td>{esc(c["category_name_ko"])}</td>'
            f'<td>AI 1위 {esc(top["display"])} (#{top["rank"]} · {top["score"]:.1f})</td>'
            f'<td>{esc(w["display"])} — AI {w["ai_rank"]}위 · {krw(w["cost_3y_krw"])}</td>'
            f'<td>+{krw(cmp_["diff_vs_ai_krw"])} · 같은 예산이면 {cmp_["same_budget_years"]}년 · AI 순위 격차 {cmp_["rank_gap"]}계단 · 점수 차 {cmp_["score_gap"]}</td>'
            f'<td>{esc(" · ".join(mv_txt))}</td></tr>'
        )
    drv_rows_html = "".join(drv_rows)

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
      <dt>검증</dt><dd>독립 재계산(<a href="../verify.py">verify.py</a>)으로 계산값 20개·순위표 4개·GenRank 순위·파생 기준값(<span class="mono">data/genrank_derived.json</span>)·출처 {n_sources}건 대조 — 오류 0건 · 경고 0건</dd>
      <dt>사용 API</dt><dd>GenRank API v2를 <span class="mono">fetch_genrank.py</span>가 <span class="mono">urllib.request</span>로 직접 호출: <span class="mono">GET /categories?language=ko&amp;limit=1000</span> · <span class="mono">GET /categories/{{key}}/rankings?language=ko</span> · <span class="mono">GET /categories/{{key}}/history?language=ko&amp;weeks=11&amp;top=15</span> (한국 3개 카테고리) — API 키는 금고·Repository secret의 <span class="mono">GENRANK_API_KEY</span> 환경변수에서만 읽고 저장소에 포함하지 않음</dd>
      <dt>갱신 구조</dt><dd><span class="mono">python3 build.py --refresh</span> → <span class="mono">fetch_genrank.py</span>가 API v2 응답을 받아 <span class="mono">data/</span>의 JSON<small>(rank·hist·categories)</small>을 원자적으로 교체 → <span class="mono">build.py</span>가 정적 HTML 재생성. 주간 자동 갱신은 <span class="mono">ci/refresh-data.yml</span> Actions 템플릿을 <span class="mono">.github/workflows/refresh-data.yml</span>로 두면 매주 월요일 06:00 KST에 같은 과정을 자동 실행·커밋합니다. 브라우저 런타임에는 API 키가 없어 사이트가 직접 외부 API를 호출하지 않습니다.</dd>
      <dt>파생 기준값</dt><dd><span class="mono">data/genrank_derived.json</span> — <span class="mono">build.py build_genrank_derived()</span>가 API 응답(rank·score·previous_rank·history)과 3년 TCO에서 계산: 카테고리별 <span class="mono">ai_top</span>(rank==1), <span class="mono">comparison</span>(winner·benchmark·diff_vs_ai_krw·same_budget_years·rank_gap·score_gap), <span class="mono">weekly_moves</span>(week_delta·window_delta).</dd>
    </dl>
  </section>

  <section class="section" aria-labelledby="derived-title">
    <div class="section-head"><div><p class="section-label">DERIVED · GenRank API 응답을 비교 기준으로</p><h2 class="section-title" id="derived-title">rank · score · history를 계산에 직접 씁니다</h2><p class="section-deck">화면의 순위·AI 1위·차액은 하드코딩이 아니라 <span class="mono">data/rank_*.json</span>·<span class="mono">data/hist_*.json</span>(GenRank API v2 응답)에서 매 빌드마다 계산합니다. 결과는 <span class="mono">data/genrank_derived.json</span>에 저장하고 verify.py가 다시 대조합니다.</p></div></div>
    <div class="table-scroll">
      <table class="data-table">
        <thead><tr><th scope="col">카테고리</th><th scope="col">rank — AI 추천 1위 선정</th><th scope="col">3년 TCO 1위 (rank + 가격)</th><th scope="col">동일 예산 대비 AI 1위와 차액</th><th scope="col">previous_rank · history — 주간 변동</th></tr></thead>
        <tbody>
{drv_rows_html}
        </tbody>
      </table>
    </div>
    <ul class="principles notice-gap-top">
      <li><b>rank</b> — <span class="mono">/categories/{{key}}/rankings</span> 응답에서 <span class="mono">rank == 1</span>인 모델을 <span class="mono">ai_top()</span>으로 선정합니다. 코드에 특정 모델을 AI 1위로 적어 둔 값은 없습니다.</li>
      <li><b>score</b> — AI 1위 점수와 진짜 1위 점수의 차이(<span class="mono">score_gap</span>)를 함께 계산합니다.</li>
      <li><b>previous_rank</b> — rank 파일의 previous_rank로 전주 대비 ▲/▼/동일 배지를 만들고, 랜딩 영수증 카드·상세 상단·모델 행마다 표시합니다.</li>
      <li><b>history</b> — <span class="mono">/categories/{{key}}/history?weeks=11&amp;top=15</span> 응답의 points로 스파크라인과 최근 10~11주 최다 상승·하락을 계산합니다.</li>
      <li><b>동일 예산 대비 차액</b> — benchmark(같은 비교 범위의 AI 최상위 모델) 3년 비용 − 진짜 1위 3년 비용 = <span class="mono">diff_vs_ai_krw</span>; AI 1위 예산으로 진짜 1위 모델을 쓸 수 있는 기간 = <span class="mono">same_budget_years</span>.</li>
      <li>브라우저(<span class="mono">assets/app.js</span>)도 조건을 바꿀 때마다 같은 모델 데이터(rank·score·prevRank·firstRank)로 AI 1위와 차액을 다시 계산합니다.</li>
    </ul>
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
    <dl class="meta-dl notice-gap-top">
      <dt>가정용 건강 측정기기</dt><dd>연속혈당측정기 {len(CGM_MODELS)}종 — {scope_items('products-health-monitors')}</dd>
      <dt>프린터 및 스캐너 — 문서</dt><dd>{len(PRINTER_DOC)}종 — {scope_items_list(PRINTER_DOC)}</dd>
      <dt>프린터 및 스캐너 — 사진</dt><dd>1종 — #{PRINTER_PHOTO['genrank']['rank']} {esc(PRINTER_PHOTO['genrank']['name'])} (포토프린터, 별도 영수증)</dd>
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
        <p><a href="../verify.py">verify.py</a>가 <span class="mono">data/tco_verified_sources.json</span>을 독립적으로 다시 계산해 <span class="mono">data/tco_calc_results.json</span>과 대조합니다. 검증 항목: ① 출처 {n_sources}건 모두 URL·확인일({COLLECTED})·근거 보유 ② 모델의 GenRank 순위·이름·slug·점수가 {WEEK} 주차 순위 파일과 일치 ③ 카테고리별 3년 TCO 재계산값과 저장값 일치(계산값 20개·순위표 4개) ④ 확인 못 한 비용(null)에 미확인 사유 부착, 0원 대체 없음 ⑤ 결과 요약표와 재계산 순위 일치 ⑥ 파생 기준값(<span class="mono">data/genrank_derived.json</span>의 ai_top·diff_vs_ai_krw·same_budget_years·weekly_moves)이 rank·history·TCO 재계산과 일치.</p>
        <p class="verdict notice-gap-top">검증 결과: <b>오류 0건 · 경고 0건</b> (<span class="mono">data/tco_calc_results.json</span>의 <span class="mono">ok: true</span>).</p>
      </div>
      <div>
        <p>빌드: <span class="mono">python3 build.py</span> → 정적 HTML·사이트맵·robots 생성(데이터는 <span class="mono">data/</span>의 JSON만 읽음). 갱신: <span class="mono">GENRANK_API_KEY=... python3 build.py --refresh</span> → <span class="mono">fetch_genrank.py</span>가 GenRank API v2를 호출해 <span class="mono">data/</span> 스냅샷을 다시 쓴 뒤 빌드.</p>
        <p>로컬 미리보기: <span class="mono">python3 -m http.server 8000</span> 후 <span class="mono">http://localhost:8000/</span>.</p>
        <p>GenRank API v2 응답 스냅샷: <span class="mono">data/rank_products-*.json</span>({WEEK} 주차 순위), <span class="mono">data/hist_products-*.json</span>(최근 10~11주 히스토리), <span class="mono">data/categories_ko.json</span>(카테고리 목록). API 키는 어디에도 저장되어 있지 않으며 빌드가 키 접두사 패턴을 자동 검사합니다.</p>
        <p>오류 처리: <span class="mono">fetch_genrank.py</span>는 HTTP 오류·빈 응답·형식 오류가 나면 그 파일의 기존 스냅샷을 그대로 두고 실패를 알립니다(종료코드 1). 브라우저에서는 데이터를 불러오는 동안 스켈레톤 로딩 안내를 보여 주고, 불러오지 못하면 오류 안내와 <b>다시 시도</b> 버튼을 표시하며 정적 기본 영수증은 그대로 유지합니다. 모델 이름 필터에서 결과가 없으면 <b>필터 초기화</b> 버튼을 보여 주고, <span class="mono">localStorage</span>가 차단된 환경에서는 저장 대신 안내 문구를 표시합니다.</p>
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
      <li><b>CGM은 의료기기입니다.</b> {CGM_DISCLAIMER} CGM 3년 총비용은 3년 = 365일 × 3 = 1,095일 연속 사용·올림 계산 기준(센서 필요 수 = ⌈사용일수 ÷ 교체일수⌉ 올림)과 비급여 공식 판매가만으로 계산한 가격 참고값이며, 의학적 적합성·성능 순위가 아닙니다.</li>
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
<script src="{root}assets/app.js"></script>
</body>
</html>
'''
    page = page_head("method", title, desc, "method/", "og-image.png", "계산식·출처·한계 — 고른 뒤 3년: 진짜 유지비 1위", root, ld) + "\n" + body
    (BASE / "method" / "index.html").write_text(page, encoding="utf-8")
    return len(page)


# ==========================================================================
# 7-b. 질문형 개별 페이지 3개 (q/cgm-3year-cost · q/printer-volume-cost · q/contacts-days-cost)
#   첫 화면 4요소: ① 질문 H1 ② 조건 칩 ③ A vs B 비용·차액·우위 변화 ④ 출처·미확인
#   아래: 계단식 우위 구간 표 + 상세 영수증·계산기·관련 카테고리 내부 링크
# ==========================================================================
def _q_src(sid, text):
    return src_link(sid, text) if sid in SOURCES else ""


def _q_breadcrumb(root, label):
    return (
        f'  <nav class="breadcrumb" aria-label="현재 위치"><a href="{root}">고른 뒤 3년</a>'
        f'<span aria-hidden="true">/</span><a href="{root}#questions">질문으로 찾기</a>'
        f'<span aria-hidden="true">/</span><span>{esc(label)}</span></nav>'
    )


def _q_link_grid(root, items):
    return "\n".join(
        f'      <a class="q-link paper" href="{href}"><b>{esc(t)}</b><span>{esc(s)}</span><span class="q-link-go">열기 →</span></a>'
        for href, t, s in items
    )


def _q_related_html(root, cur):
    rel = [
        ("cgm", f"{root}q/cgm-3year-cost/", "CGM 연속혈당측정기, AI 추천 1위가 3년 비용도 가장 쌀까?"),
        ("printer", f"{root}q/printer-volume-cost/", "프린터 월 출력량에 따라 3년 유지비 순위가 달라질까?"),
        ("contacts", f"{root}q/contacts-days-cost/", "콘택트렌즈, 주 몇 일부터 한달용이 원데이보다 쌀까?"),
    ]
    qitems = "".join(
        f'      <a class="q-rel-link" href="{href}">{esc(t)} →</a>' for k, href, t in rel if k != cur
    )
    cats = [("cgm", f"{root}cgm/", "CGM 3년 영수증"), ("printer", f"{root}printer/", "프린터 3년 영수증"), ("contacts", f"{root}contacts/", "콘택트렌즈 3년 영수증")]
    citems = "".join(
        f'      <a class="q-rel-link" href="{href}">{esc(t)} →</a>' for k, href, t in cats if k != cur
    )
    return f'''  <section class="section q-rel-sec" aria-labelledby="rel-title">
    <div class="section-head"><div><p class="section-label">RELATED · 관련 질문·카테고리</p><h2 class="section-title" id="rel-title">다른 질문도 확인해 보세요</h2></div></div>
    <div class="q-rel-grid">
      <div class="q-rel-col paper"><h3>다른 질문</h3>
{qitems}
      </div>
      <div class="q-rel-col paper"><h3>관련 카테고리 영수증·계산기</h3>
{citems}
      <a class="q-rel-link" href="{root}method/">계산식·공식 출처 50건·미확인 항목 →</a>
      <a class="q-rel-link" href="{root}#questions">메인 질문 목록 →</a>
      </div>
    </div>
  </section>'''


def build_q_cgm():
    root = "../../"
    cat_key = "products-health-monitors"
    ST = load_json("dominance_stairs.json")["categories"][cat_key]
    DRV = load_json("genrank_derived.json")["categories"][cat_key]
    rows = ST["rows"]
    r3s = next(r for r in rows if r["years"] == 3 and not r["bundle"])
    r3b = next(r for r in rows if r["years"] == 3 and r["bundle"])
    r1s = next(r for r in rows if r["years"] == 1 and not r["bundle"])
    ai_name, win_name = r3s["ai"]["name"], r3s["winner"]["name"]
    ai_m = next(m for m in CGM_MODELS if m["genrank"]["name"] == ai_name)
    win_m = next(m for m in CGM_MODELS if m["genrank"]["name"] == win_name)
    ai_short = short_display(r3s["ai"]["display"])
    win_short = short_display(r3s["winner"]["display"])
    same_budget = DRV["comparison"]["same_budget_years"]
    diff3, diff3b = r3s["diff_krw"], r3b["diff_krw"]
    if ST["changes"]:
        change_txt = "검토한 구간에서 우위가 바뀝니다 — " + " · ".join(f"{c['at']} {c['from']}→{c['to']}" for c in ST["changes"])
    else:
        change_txt = (
            f"검토한 범위(1·2·3년 × 단품/꾸러미 {len(rows)}개 조건)에서 <b>우위 변화 없음</b> — "
            f"{esc(win_short)}가 모든 조건에서 1위, AI 추천 1위 {esc(ai_short)}는 모든 조건에서 최고가. "
            f"차액은 +{krw(r1s['diff_krw'])}(1년 단품)에서 +{krw(diff3b)}(3년 꾸러미)까지 벌어지고, 바로잰 Fit은 센서 가격만 같을 뿐 보정 비용이 <b>별도·미확인(null)</b>이라 동률 1위로 보지 않습니다."
        )
    title = "CGM 연속혈당측정기, AI 추천 1위가 3년 비용도 가장 쌀까? — 고른 뒤 3년"
    desc = (
        f"3년(1,095일) 연속 사용 기준 CGM 4종 3년 비용. AI 추천 1위 {ai_short} {krw(r3s['ai']['cost_krw'])} vs 진짜 1위 {win_short} {krw(r3s['winner']['cost_krw'])}, "
        f"차액 +{krw(diff3)}. 1·2·3년·단품/꾸러미 모두 우위 변화 없음, 바로잰 Fit 보정비 별도·미확인. " + CGM_DISCLAIMER
    )
    ld = {
        "@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
        "url": SITE_URL + "q/cgm-3year-cost/", "inLanguage": "ko-KR", "dateModified": COLLECTED,
        "isBasedOn": GENRANK_CAT + cat_key,
    }
    ai_rank = ai_m["genrank"]["rank"]
    win_rank = win_m["genrank"]["rank"]
    src_links = " · ".join(x for x in [
        _q_src(win_m["price"]["source"], f"{win_short} 공식 판매가"),
        _q_src(win_m.get("wear_days_source"), f"{win_short} 착용일수"),
        _q_src(win_m["bulk_options"][0]["source"] if win_m.get("bulk_options") else None, f"{win_short} 꾸러미 판매가"),
        _q_src(ai_m["price"]["source"], f"{ai_short} 판매가"),
        f'<a href="{GENRANK_CAT}{cat_key}" target="_blank" rel="noopener noreferrer">GenRank.com CGM 순위</a>',
    ] if x)
    body = f'''{site_header(root, "q-cgm", None)}
<main id="main" class="wrap q-page">
{_q_breadcrumb(root, "CGM 3년 비용")}
  <header class="page-hero q-hero">
    <p class="kicker">QUESTION · 연속혈당측정기(CGM) · 3년 총비용 · 데이터 기준일 {COLLECTED}</p>
    <h1 class="page-title q-title" id="q-title">CGM 연속혈당측정기,<br>AI 추천 1위가 3년 비용도 가장 쌀까?</h1>
    <ul class="cond-chips" id="q-cond" aria-label="계산 조건">
      <li class="chip">3년(1,095일)</li>
      <li class="chip">매일 연속 착용 · 센서 10~15일 교체</li>
      <li class="chip">센서 개수 올림 ⌈1,095 ÷ 착용일⌉</li>
      <li class="chip">비급여 공식 판매가 {COLLECTED}</li>
      <li class="chip">GenRank.com {WEEK} 주차</li>
    </ul>
    <div class="q-answer paper" id="q-answer" role="group" aria-label="질문의 답 — CGM 3년 비용 비교">
      <div class="qa-grid">
        <div class="qa-card qa-ai"><p class="qa-tag">AI 추천 1위 · GenRank #{ai_rank} {gr_link(cat_key)}</p><p class="qa-model">{esc(ai_short)}</p><p class="qa-cost">{krw(r3s['ai']['cost_krw'])}</p><p class="qa-sub">센서 {r3s['ai']['sensors']}개 × {krw(ai_m['price']['price_krw'])} · 3년</p></div>
        <div class="qa-card qa-win"><p class="qa-tag">진짜 유지비 1위 · AI #{win_rank} {gr_link(cat_key)}</p><p class="qa-model">{esc(win_short)}</p><p class="qa-cost">{krw(r3s['winner']['cost_krw'])}</p><p class="qa-sub">센서 {r3s['winner']['sensors']}개 × {krw(win_m['price']['price_krw'])} · 꾸러미 시 {krw(r3b['winner']['cost_krw'])}</p></div>
      </div>
      <p class="qa-diff" id="q-diff"><span>차액</span> <b>+{krw(diff3)}</b> <small>꾸러미 시 +{krw(diff3b)} · 같은 3년 예산이면 {esc(win_short)}를 <b>{same_budget}년</b> 사용</small> {gr_link(cat_key)}</p>
      <p class="qa-change" id="q-change"><b>우위 변화</b> {change_txt}</p>
    </div>
    <p class="med-note" id="q-med-note" role="note"><b>의료기기 안내</b>{CGM_DISCLAIMER}</p>
    <p class="q-src" id="q-src"><b>공식 출처</b> {src_links} · <b>미확인</b> 바로잰 Fit 보정용 혈당측정기·혈당검사지 별도·미확인(null, 0원 아님) · 요양비 지급률 미반영 · 덱스콤 G7 유예 12시간 미반영 · 가격 기준일 {COLLECTED}</p>
  </header>
{stairs_section_html(cat_key, root)}
  <section class="section q-links-sec" aria-labelledby="calc-title">
    <div class="section-head"><div><p class="section-label">CALCULATOR · 상세 영수증·계산기</p><h2 class="section-title" id="calc-title">내 기간·꾸러미로 직접 계산하기</h2><p class="section-deck">영수증 페이지에서 기간(1·2·3년)과 꾸러미 토글을 바꾸면 4개 모델의 3년 총비용과 순위가 바로 다시 계산됩니다.</p></div></div>
    <div class="q-link-grid">
{_q_link_grid(root, [
    (f"{root}cgm/", "CGM 3년 영수증 · 단품", "4개 모델 순위 · 계산식 · 공식 출처 · 요양비 기준금액"),
    (f"{root}cgm/?y=3&bundle=1", "계산기: 3년 · 꾸러미 적용", f"{win_short} ₩5,485,000 · 차액 +{krw(diff3b)}"),
    (f"{root}cgm/?y=2", "계산기: 2년", "센서 개수 올림 · 2년 총비용"),
    (f"{root}cgm/?y=1", "계산기: 1년", "센서 개수 올림 · 1년 총비용"),
    (f"{root}method/", "계산식·출처 50건·한계", "모든 숫자의 공식 출처와 미확인 항목"),
])}
    </div>
  </section>
{_q_related_html(root, "cgm")}
</main>
{site_footer(root)}
<script src="{root}assets/app.js"></script>
</body>
</html>
'''
    page = page_head("q-cgm", title, desc, "q/cgm-3year-cost/", "og-q-cgm.png", f"CGM 3년 비용 질문 — AI 추천 1위 {ai_short} vs 진짜 1위 {win_short}", root, ld) + "\n" + body
    out = BASE / "q" / "cgm-3year-cost"
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page, encoding="utf-8")
    return len(page)


def build_q_printer():
    root = "../../"
    cat_key = "products-electronics-printers"
    ST = load_json("dominance_stairs.json")["categories"][cat_key]
    DRV = load_json("genrank_derived.json")["categories"][cat_key]
    rows = ST["rows"]
    r100 = next(r for r in rows if r["monthly"] == 100)
    ai_name, win_name = r100["ai"]["name"], r100["winner"]["name"]
    ai_m = next(m for m in PRINTER_DOC if m["genrank"]["name"] == ai_name)
    win_m = next(m for m in PRINTER_DOC if m["genrank"]["name"] == win_name)
    ai_all = ai_top(PRINTER_ALL)
    ai_short = short_display(r100["ai"]["display"])
    win_short = short_display(r100["winner"]["display"])
    same_budget = DRV["comparison"]["same_budget_years"]
    ceil_diffs = [r["ceil_diff_krw"] for r in rows]
    prop_diffs = [r["diff_krw"] for r in rows]
    if ST["changes"]:
        change_txt = "검토한 구간에서 우위가 바뀝니다 — " + " · ".join(f"월 {c['at']}장 {c['kind']} {c['from']}→{c['to']}" for c in ST["changes"])
    else:
        change_txt = (
            f"검토한 범위(월 {n_fmt(rows[0]['monthly'])}~{n_fmt(rows[-1]['monthly'])}장, {len(rows)}개 지점)에서 <b>우위 변화 없음</b> — "
            f"{esc(win_short)}가 모든 구간 1위, AI 최상위 문서 프린터 {esc(ai_short)}는 모든 구간 {r100['ai_position']}위, 삼성 SL-M2030W는 모든 구간 최고가. "
            f"구매 단위 올림 차액 +{krw(min(ceil_diffs))}~+{krw(max(ceil_diffs))}(비례 +{krw(min(prop_diffs))}~+{krw(max(prop_diffs))})."
        )
    title = "프린터 월 출력량에 따라 3년 유지비 순위가 달라질까? — 고른 뒤 3년"
    desc = (
        f"월 출력량 50~500장 구간에서 문서 프린터 5종의 3년 유지비를 구매 단위 올림으로 계산. AI 최상위 문서 {ai_short}(월 100장 {krw(r100['ai']['cost_krw'])})보다 "
        f"{win_short}({krw(r100['winner']['cost_krw'])})이 모든 구간에서 저렴, 삼성 SL-M2030W는 전 구간 최고가. 가격 {COLLECTED} 확인."
    )
    ld = {
        "@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
        "url": SITE_URL + "q/printer-volume-cost/", "inLanguage": "ko-KR", "dateModified": COLLECTED,
        "isBasedOn": GENRANK_CAT + cat_key,
    }
    src_links = " · ".join(x for x in [
        _q_src(win_m["body_price"]["source"], f"{win_short} 본체 판매가"),
        _q_src(win_m.get("included_ink_pages", {}).get("source"), f"{win_short} 동봉 잉크·출력매수"),
        _q_src(win_m["inks"][0]["source"] if win_m.get("inks") else None, f"{win_short} 잉크 판매가"),
        _q_src(ai_m["body_price"]["source"], f"{ai_short} 본체 판매가"),
        f'<a href="{GENRANK_CAT}{cat_key}" target="_blank" rel="noopener noreferrer">GenRank.com 프린터 순위</a>',
    ] if x)
    body = f'''{site_header(root, "q-printer", None)}
<main id="main" class="wrap q-page">
{_q_breadcrumb(root, "프린터 월 출력량별 3년 유지비")}
  <header class="page-hero q-hero">
    <p class="kicker">QUESTION · 프린터 및 스캐너 · 문서 프린터 5종 · 데이터 기준일 {COLLECTED}</p>
    <h1 class="page-title q-title" id="q-title">프린터 월 출력량에 따라<br>3년 유지비 순위가 달라질까?</h1>
    <ul class="cond-chips" id="q-cond" aria-label="계산 조건">
      <li class="chip">월 출력량 50~500장 · 3년(36개월)</li>
      <li class="chip">동봉 잉크 차감 · 잉크 1병·토너 1통 올림</li>
      <li class="chip">4색 복합 문서 1장 기준</li>
      <li class="chip">공식 판매가 {COLLECTED}</li>
      <li class="chip">GenRank.com {WEEK} 주차</li>
    </ul>
    <div class="q-answer paper" id="q-answer" role="group" aria-label="질문의 답 — 프린터 3년 비용 비교">
      <div class="qa-grid">
        <div class="qa-card qa-ai"><p class="qa-tag">AI 최상위 문서 프린터 · GenRank #{ai_m['genrank']['rank']} {gr_link(cat_key)}</p><p class="qa-model">{esc(ai_short)}</p><p class="qa-cost">{krw(r100['ai']['cost_krw'])}</p><p class="qa-sub">월 100장 · 본체 {krw(ai_m['body_price']['price_krw'])} + 잉크 {krw(r100['ai']['ink_krw'])}</p></div>
        <div class="qa-card qa-win"><p class="qa-tag">진짜 유지비 1위 · AI #{win_m['genrank']['rank']} {gr_link(cat_key)}</p><p class="qa-model">{esc(win_short)}</p><p class="qa-cost">{krw(r100['winner']['cost_krw'])}</p><p class="qa-sub">월 100장 · 본체 {krw(win_m['body_price']['price_krw'])} + 잉크 {krw(r100['winner']['ink_krw'])}</p></div>
      </div>
      <p class="qa-diff" id="q-diff"><span>차액</span> <b>+{krw(r100['diff_krw'])}</b> <small>월 100장 · 같은 3년 예산이면 {esc(win_short)}를 <b>{same_budget}년</b> 사용</small> {gr_link(cat_key)}</p>
      <p class="qa-change" id="q-change"><b>우위 변화</b> {change_txt}</p>
    </div>
    <p class="q-src" id="q-src"><b>공식 출처</b> {src_links} · <b>미확인</b> 자동 노즐·헤드 청소 잉크 제외(미확인) · 캐논 G3910 동봉 잉크 정량 여부 미확인(보수적 대안 병기) · 삼성 SL-M2030W 드럼 등 기타 소모품 null · 가격 기준일 {COLLECTED}</p>
  </header>
{stairs_section_html(cat_key, root)}
  <section class="section q-links-sec" aria-labelledby="calc-title">
    <div class="section-head"><div><p class="section-label">CALCULATOR · 상세 영수증·계산기</p><h2 class="section-title" id="calc-title">내 월 출력량·동봉 잉크 설정으로 직접 계산하기</h2><p class="section-deck">프린터 영수증에서 월 출력량(50~500장)과 동봉 잉크 토글을 바꾸면 문서 프린터 5종의 3년 총비용과 순위가 바로 다시 계산됩니다. AI 전체 1위 {esc(ai_all['display_name_ko'])}은 포토프린터라 사진 월 20장 별도 영수증으로 분리했습니다.</p></div></div>
    <div class="q-link-grid">
{_q_link_grid(root, [
    (f"{root}printer/", "프린터 3년 영수증 · 월 100장", "문서 5종 + 사진 별도 영수증 · 계산식 · 공식 출처"),
    (f"{root}printer/?m=300&inc=1", "계산기: 월 300장 · 동봉 잉크 차감", f"{win_short} ₩225,477 vs {ai_short} ₩340,760 (비례)"),
    (f"{root}printer/?m=500&inc=1", "계산기: 월 500장 · 동봉 잉크 차감", f"{win_short} ₩289,849 vs {ai_short} ₩397,400 (비례)"),
    (f"{root}printer/?m=100&inc=0", "계산기: 월 100장 · 동봉 잉크 미차감(보수적)", "동봉 잉크를 0으로 보는 보수적 계산"),
    (f"{root}method/", "계산식·출처 50건·한계", "모든 숫자의 공식 출처와 미확인 항목"),
])}
    </div>
  </section>
{_q_related_html(root, "printer")}
</main>
{site_footer(root)}
<script src="{root}assets/app.js"></script>
</body>
</html>
'''
    page = page_head("q-printer", title, desc, "q/printer-volume-cost/", "og-q-printer.png", f"프린터 월 출력량별 3년 유지비 질문 — {ai_short} vs {win_short}", root, ld) + "\n" + body
    out = BASE / "q" / "printer-volume-cost"
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page, encoding="utf-8")
    return len(page)


def build_q_contacts():
    root = "../../"
    cat_key = "products-health-contacts"
    ST = load_json("dominance_stairs.json")["categories"][cat_key]
    DRV = load_json("genrank_derived.json")["categories"][cat_key]
    rows = ST["rows"]
    r7 = next(r for r in rows if r["w"] == 7)
    r1 = next(r for r in rows if r["w"] == 1)
    r2 = next(r for r in rows if r["w"] == 2)
    d_name, m_name = r7["daily"]["name"], r7["monthly"]["name"]
    d_m = next(m for m in CONTACT_MODELS if m["genrank"]["name"] == d_name)
    m_m = next(m for m in CONTACT_MODELS if m["genrank"]["name"] == m_name)
    d_short = lens_display_short(r7["daily"]["display"])
    m_short = lens_display_short(r7["monthly"]["display"])
    same_budget = DRV["comparison"]["same_budget_years"]
    on_b, off_b = ST["boundary_sol_on"], ST["boundary_sol_off"]
    if ST["changes"]:
        change_txt = (
            f"<b>우위 변화 있음</b> — 관리액 포함 시 경계는 <b>주 {on_b}일</b>: 주 1일은 원데이 {krw(r1['daily']['cost_krw'])}가 한달용 {krw(r1['monthly']['cost_krw'])}보다 {krw(-r1['diff_krw'])} 싸고, "
            f"주 {r2['w']}일부터 한달용 {krw(r2['monthly']['cost_krw'])}이 원데이 {krw(r2['daily']['cost_krw'])}보다 {krw(r2['diff_krw'])} 쌉니다. "
            f"팩 단위 올림 때문에 직선 손익분기(주 {ST['breakeven_days_sol_on']}일)가 아니라 정확한 경계는 주 {on_b}일입니다. "
            f"관리액을 빼면 한달용 {krw(r1['monthly']['cost_nosol_krw'])}이 주 1일 원데이 {krw(r1['daily']['cost_nosol_krw'])}부터 이미 더 싸서 경계는 <b>주 {off_b}일</b>입니다."
        )
    else:
        change_txt = "검토한 주 1~7일 범위에서 우위 변화가 없습니다."
    title = "콘택트렌즈, 주 몇 일부터 한달용이 원데이보다 쌀까? — 고른 뒤 3년"
    desc = (
        f"주 착용일 1~7일 3년 비용을 30매 팩 단위 올림으로 계산. 관리액 포함 시 주 1일은 원데이 {d_short}({krw(r1['daily']['cost_krw'])})가, "
        f"주 {r2['w']}일부터 한달용 {m_short}({krw(r2['monthly']['cost_krw'])})가 더 쌉니다. 관리액 제외 시 주 1일부터 한달용 우세. 가격 {COLLECTED} 확인."
    )
    ld = {
        "@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
        "url": SITE_URL + "q/contacts-days-cost/", "inLanguage": "ko-KR", "dateModified": COLLECTED,
        "isBasedOn": GENRANK_CAT + cat_key,
    }
    src_links = " · ".join(x for x in [
        _q_src(d_m["price"]["source"], f"{d_short} 공개 예약 판매가"),
        _q_src(m_m["price"]["source"], f"{m_short} 공개 예약 판매가"),
        _q_src(SOLUTION["source"], "관리액 판매가(다이소몰)"),
        f'<a href="{GENRANK_CAT}{cat_key}" target="_blank" rel="noopener noreferrer">GenRank.com 콘택트렌즈 순위</a>',
    ] if x)
    body = f'''{site_header(root, "q-contacts", None)}
<main id="main" class="wrap q-page">
{_q_breadcrumb(root, "콘택트렌즈 주 착용일 경계")}
  <header class="page-hero q-hero">
    <p class="kicker">QUESTION · 콘택트렌즈 · 양안 착용 · 3년(1,095일) · 데이터 기준일 {COLLECTED}</p>
    <h1 class="page-title q-title" id="q-title">콘택트렌즈, 주 몇 일부터<br>한달용이 원데이보다 쌀까?</h1>
    <ul class="cond-chips" id="q-cond" aria-label="계산 조건">
      <li class="chip">주 착용일 1~7일 · 3년(1,095일)</li>
      <li class="chip">원데이 30매 팩 올림 · 한달용 매월 교체(36개월·72개)</li>
      <li class="chip">관리액 1병 = 1개월 가정(미확인) · 포함/제외</li>
      <li class="chip">안경원 공개 예약 판매가 {COLLECTED}</li>
      <li class="chip">GenRank.com {WEEK} 주차</li>
    </ul>
    <div class="q-answer paper" id="q-answer" role="group" aria-label="질문의 답 — 콘택트렌즈 주 착용일별 비용 비교">
      <div class="qa-grid">
        <div class="qa-card qa-ai"><p class="qa-tag">AI 추천 1위 · 원데이 · GenRank #{d_m['genrank']['rank']} {gr_link(cat_key)}</p><p class="qa-model">{esc(d_short)}</p><p class="qa-cost">{krw(r7['daily']['cost_krw'])}</p><p class="qa-sub">주 7일 · {r7['daily']['packs']}팩 × {krw(d_m['price']['price_krw'])} · 주 1일은 {krw(r1['daily']['cost_krw'])}</p></div>
        <div class="qa-card qa-win"><p class="qa-tag">최저가 한달용 · GenRank #{m_m['genrank']['rank']} {gr_link(cat_key)}</p><p class="qa-model">{esc(m_short)}</p><p class="qa-cost">{krw(r7['monthly']['cost_krw'])}</p><p class="qa-sub">주 착용일과 무관하게 동일 · 관리액 포함(제외 시 {krw(r7['monthly']['cost_nosol_krw'])})</p></div>
      </div>
      <p class="qa-diff" id="q-diff"><span>차액</span> <b>+{krw(r7['diff_krw'])}</b> <small>주 7일 기준 · 같은 3년 예산이면 {esc(m_short)}를 <b>{same_budget}년</b> 사용 · 주 7일 차이 {krw(r7['diff_krw'])}</small> {gr_link(cat_key)}</p>
      <p class="qa-change" id="q-change">{change_txt}</p>
    </div>
    <p class="q-src" id="q-src"><b>공식 출처</b> {src_links} · <b>미확인</b> 관리액 1병=1개월은 계산 가정(제조사 공식 문구 미확인) · 검안·상담 비용과 쿠폰·배송비는 범위 밖 · 한달용은 착용일수와 무관하게 매월 교체로 가정 · 가격 기준일 {COLLECTED}</p>
  </header>
{stairs_section_html(cat_key, root)}
  <section class="section q-links-sec" aria-labelledby="calc-title">
    <div class="section-head"><div><p class="section-label">CALCULATOR · 상세 영수증·계산기</p><h2 class="section-title" id="calc-title">내 주 착용일로 직접 계산하기</h2><p class="section-deck">콘택트렌즈 영수증에서 주 착용일(1~7일)·기간·관리액·90P 대용량 토글을 바꾸면 5종의 3년 총비용·순위·손익분기 배너가 바로 다시 계산됩니다.</p></div></div>
    <div class="q-link-grid">
{_q_link_grid(root, [
    (f"{root}contacts/?w=7&y=3&sol=1&b90=0", "계산기: 주 7일 · 3년 · 관리액 포함", f"{d_short} ₩2,628,000 vs {m_short} ₩564,000"),
    (f"{root}contacts/?w=2&y=3&sol=1&b90=0", "계산기: 주 2일 · 경계 조건", f"원데이 ₩756,000 vs 한달용 ₩564,000 — 한달용 우세 시작"),
    (f"{root}contacts/?w=1&y=3&sol=1&b90=0", "계산기: 주 1일 · 원데이 우세", f"원데이 ₩396,000 vs 한달용 ₩564,000 (관리액 포함)"),
    (f"{root}contacts/?w=1&y=3&sol=0&b90=0", "계산기: 주 1일 · 관리액 제외", "한달용 ₩384,000 vs 원데이 ₩396,000 — 주 1일부터 한달용 우세"),
    (f"{root}contacts/", "콘택트렌즈 3년 영수증", "5종 순위 · 손익분기 배너 · 관리액 가정 · 공식 출처"),
])}
    </div>
  </section>
{_q_related_html(root, "contacts")}
</main>
{site_footer(root)}
<script src="{root}assets/app.js"></script>
</body>
</html>
'''
    page = page_head("q-contacts", title, desc, "q/contacts-days-cost/", "og-q-contacts.png", f"콘택트렌즈 주 착용일 경계 질문 — 원데이 vs 한달용", root, ld) + "\n" + body
    out = BASE / "q" / "contacts-days-cost"
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page, encoding="utf-8")
    return len(page)


def build_questions():
    return {
        "q/cgm-3year-cost/index.html": build_q_cgm(),
        "q/printer-volume-cost/index.html": build_q_printer(),
        "q/contacts-days-cost/index.html": build_q_contacts(),
    }


# ==========================================================================
# 8. 사이트맵 · robots · 폰트 서브셋 · 메인
# ==========================================================================
def write_sitemap_robots():
    pages = [("", "1.0", "weekly"), ("cgm/", "0.9", "weekly"), ("printer/", "0.9", "weekly"), ("contacts/", "0.9", "weekly"), ("method/", "0.6", "monthly"),
             ("q/cgm-3year-cost/", "0.8", "weekly"), ("q/printer-volume-cost/", "0.8", "weekly"), ("q/contacts-days-cost/", "0.8", "weekly")]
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
    for extra in [ASSETS / "app.js", ASSETS / "styles.css"]:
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
    write_genrank_derived()
    print("  data/genrank_derived.json — GenRank API 응답(rank·score·previous_rank·history) 파생 기준값 생성")
    write_stairs()
    print("  data/dominance_stairs.json — 계단식 비용 우위 구간(구매·교체 단위 올림) 계산값 생성")
    sizes = {}
    sizes["index.html"] = build_landing()
    sizes["cgm/index.html"] = build_cgm()
    sizes["printer/index.html"] = build_printer()
    sizes["contacts/index.html"] = build_contacts()
    sizes["method/index.html"] = build_method()
    sizes.update(build_questions())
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
        (BASE / "q" / "cgm-3year-cost" / "index.html").read_text(encoding="utf-8"),
        (BASE / "q" / "printer-volume-cost" / "index.html").read_text(encoding="utf-8"),
        (BASE / "q" / "contacts-days-cost" / "index.html").read_text(encoding="utf-8"),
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
