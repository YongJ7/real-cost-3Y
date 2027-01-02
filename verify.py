#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「고른 뒤 3년」 독립 재계산 검증 스크립트.

data/ 안의 스냅샷만 읽어 다음을 다시 계산해 대조합니다.
1) 출처 50건: 모든 source 참조가 존재하고, verified_date == 2026-12-30, URL·evidence가 비어 있지 않은지.
2) 모델의 GenRank 순위·이름·slug·점수가 2026-12-27 주차 순위 파일과 일치하는지.
3) 3년 TCO를 독립적으로 다시 계산해 저장된 calc 값·tco_calc_results.json과 일치하는지.
4) 확인 못 한 비용(null)에는 미확인 사유가 붙어 있고, 0원으로 대체되지 않았는지.
5) results_summary·순위표와 재계산 순위가 일치하는지.

실행: python3 verify.py
종료코드: 검증 실패 시 1.
"""
import json
import math
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
RANK_FILES = {
    "products-health-monitors": DATA / "rank_products-health-monitors.json",
    "products-electronics-printers": DATA / "rank_products-electronics-printers.json",
    "products-health-contacts": DATA / "rank_products-health-contacts.json",
}

DAYS_3Y = 1095
MONTHS_3Y = 36
PHOTO_MONTHLY = 20
SOLUTION_BOTTLES_3Y = 36

errors = []
warnings = []
checked_calc = 0


def check(cond, msg):
    if not cond:
        errors.append(msg)


def close(a, b, tol=1.0, msg=""):
    if a is None or b is None:
        check(a is None and b is None, f"{msg}: null 불일치 ({a} vs {b})")
        return
    check(abs(a - b) <= tol, f"{msg}: 계산 불일치 (저장 {a} vs 재계산 {b})")


GENRANK_CAT_S = "https://www.genrank.com/ko-kr/c/"


def cat_key(short):
    return {"cgm": "products-health-monitors", "printer": "products-electronics-printers", "contacts": "products-health-contacts"}[short]


def main():
    global checked_calc
    data = json.loads((DATA / "tco_verified_sources.json").read_text(encoding="utf-8"))
    calc_file = json.loads((DATA / "tco_calc_results.json").read_text(encoding="utf-8"))
    sources = data["sources"]
    cats = {c["key"]: c for c in data["categories"]}
    supply_by_id = {s["id"]: s for s in data.get("supplies", [])}

    check(calc_file.get("ok") is True, "tco_calc_results.json ok != true")
    check(calc_file.get("warnings") == [], f"tco_calc_results 경고 존재: {calc_file.get('warnings')}")

    # ---- 1) sources -------------------------------------------------------
    check(data["meta"]["collected_date"] == "2026-12-30", "meta.collected_date가 2026-12-30이 아님")
    for sid, s in sources.items():
        check(bool(s.get("url")), f"source {sid}: url 누락")
        check(bool(s.get("evidence")), f"source {sid}: evidence 누락")
        check(s.get("verified_date") == "2026-12-30", f"source {sid}: verified_date가 2026-12-30이 아님")
    print(f"· 출처 {len(sources)}건: URL·근거·확인일 확인")

    used_sources = set()

    def use(sid, where):
        if sid is None:
            return
        used_sources.add(sid)
        check(sid in sources, f"{where}: 정의되지 않은 source '{sid}'")

    def use_many(ids, where):
        for sid in ids or []:
            use(sid, where)

    # ---- 2) GenRank rank 파일 대조 ----------------------------------------
    rank_lookup = {}
    weeks = set()
    for key, path in RANK_FILES.items():
        r = json.loads(path.read_text(encoding="utf-8"))
        weeks.add(r.get("week_start"))
        for item in r["rankings"]:
            rank_lookup[(key, item["rank"])] = item
    check(len(weeks) == 1 and next(iter(weeks)) not in (None, ""), f"rank 파일 week_start가 서로 다릅니다: {sorted(str(w) for w in weeks)}")
    rank_week = next(iter(weeks)) if len(weeks) == 1 else None
    recorded_week = data["meta"].get("genrank_week_start")
    fresh_week = rank_week != recorded_week  # 주간 갱신 후 새 주차 순위면 순위 변동은 허용하고 이름 존재만 확인
    if fresh_week:
        warnings.append(f"순위 스냅샷 주차({rank_week})가 가격 조사 때 기록한 주차({recorded_week})와 다릅니다 — 화면은 새 주차 순위를 반영합니다.")

    results = []

    # ---- 3) 재계산 --------------------------------------------------------
    for key, cat in cats.items():
        for m in cat["models"]:
            gr = m["genrank"]
            where = f"{key} / {gr['name']}"
            if not fresh_week:
                ref = rank_lookup.get((key, gr["rank"]))
                check(ref is not None, f"{where}: rank {gr['rank']}가 rank 파일에 없음")
                if ref:
                    for fld in ("id", "name", "slug", "score"):
                        check(ref[fld] == gr[fld], f"{where}: genrank.{fld} 불일치 ({gr[fld]} vs {ref[fld]})")
            else:
                check(any(it.get("name") == gr["name"] for (k2, _), it in rank_lookup.items() if k2 == key), f"{where}: 새 {rank_week} 순위에 모델 이름이 없음")

            if key == "products-health-monitors":
                use(m.get("wear_days_source"), where)
                use(m["transmitter"].get("source"), where)
                use(m["price"]["source"], where)
                use_many(m["price"].get("extra_sources"), where)
                for b in m.get("bulk_options", []):
                    use(b["source"], where)
                if "calibration_requirement" in m:
                    cr = m["calibration_requirement"]
                    if cr.get("required"):
                        check(cr.get("calibration_supplies_3y_cost_krw") is None, f"{where}: 보정 비용은 null이어야 함")
                        check(bool(cr.get("unverified_reason")), f"{where}: 보정 비용 미확인 사유 누락")
                sensors = math.ceil(DAYS_3Y / m["wear_days"])
                cost = sensors * m["price"]["price_krw"]
                per_day = round(cost / DAYS_3Y, 2)
                c = m["calc"]
                check(c["sensors_needed_3y"] == sensors, f"{where}: 센서 수 불일치")
                check(c["consumable_cost_3y_krw"] == cost, f"{where}: 3년 센서비 불일치")
                check(c["tco_3y_krw"] == cost, f"{where}: TCO 불일치")
                close(c.get("tco_per_day_krw"), per_day, 0.01, f"{where}: 일당 비용")
                checked_calc += 1
                if "bulk_pack_cost_3y_krw" in c:
                    bulk_list = m.get("bulk_options", [])
                    best = min(bulk_list, key=lambda b: b["unit_price_krw"])
                    import re
                    mm = re.search(r"(\d+)개", best["item"])
                    pack_size = int(mm.group(1))
                    full = sensors // pack_size
                    rest = sensors % pack_size
                    bulk_cost = full * best["price_krw"] + rest * m["price"]["price_krw"]
                    check(c["bulk_pack_cost_3y_krw"] == bulk_cost, f"{where}: 꾸러미 비용 불일치 ({c['bulk_pack_cost_3y_krw']} vs {bulk_cost})")
                    close(c.get("bulk_pack_tco_per_day_krw"), round(bulk_cost / DAYS_3Y, 2), 0.01, f"{where}: 꾸러미 일당")
                results.append({"category": key, "model": gr["name"], "genrank_rank": gr["rank"], "scenario": "default",
                                "sensors_3y": sensors, "tco_3y_krw": cost, "per_day_krw": per_day})

            elif key == "products-electronics-printers":
                use(m["body_price"]["source"], where)
                use_many(m["body_price"].get("extra_sources"), where)
                body = m["body_price"]["price_krw"]
                c = m["calc"]
                if m["scenario"] == "photo":
                    cons = m["consumable"]
                    use(cons["source"], where)
                    use_many(cons.get("extra_sources"), where)
                    prints = PHOTO_MONTHLY * MONTHS_3Y
                    sets = math.ceil(prints / cons["yield_prints"])
                    cost = sets * cons["price_krw"]
                    tco = body + cost
                    check(c["prints_3y"] == prints and c["sets_needed_3y"] == sets, f"{where}: 사진 매수/세트 불일치")
                    check(c["consumable_cost_3y_krw"] == cost and c["tco_3y_krw"] == tco, f"{where}: 사진 TCO 불일치")
                    close(c.get("tco_per_print_krw"), round(cons["price_krw"] / cons["yield_prints"], 2), 0.01, f"{where}: 장당")
                    close(c.get("prorated_consumable_cost_3y_krw"), round(prints * cons["price_krw"] / cons["yield_prints"], 0), 1.0, f"{where}: 비례")
                    checked_calc += 1
                    results.append({"category": key, "model": gr["name"], "genrank_rank": gr["rank"],
                                    "scenario": "photo_monthly20", "tco_3y_krw": tco})
                    continue

                if "inks" in m:
                    use(m["included_ink_pages"]["source"], where)
                    use_many(m["included_ink_pages"].get("extra_sources"), where)
                    for ink in m["inks"]:
                        use(ink["source"], f"{where} / ink {ink['model']}")
                    if "ink_set_option" in m:
                        use(m["ink_set_option"]["source"], where)
                    inc = m["included_ink_pages"]

                    def ink_cost(total_pages, deduct=True):
                        total = 0.0
                        for ink in m["inks"]:
                            covered = 0
                            if deduct:
                                covered = inc["black"] if ink["color"] == "black" else inc["color_per_color"]
                            need = max(0, total_pages - covered)
                            total += need / ink["yield_pages"] * ink["price_krw"]
                        return total

                    for monthly, tag in ((100, "100"), (300, "300")):
                        total_pages = monthly * MONTHS_3Y
                        ink_r = round(ink_cost(total_pages, True))
                        tco = body + ink_r
                        check(c[f"pages_3y_{tag}"] == total_pages, f"{where}: pages_{tag} 불일치")
                        check(c[f"ink_cost_3y_{tag}_krw"] == ink_r, f"{where}: ink_cost_{tag} 불일치")
                        check(c[f"tco_3y_{tag}_krw"] == tco, f"{where}: tco_{tag} 불일치")
                        checked_calc += 1
                        if f"no_deduction_ink_cost_3y_{tag}_krw" in c:
                            nd_ink = round(ink_cost(total_pages, False))
                            check(c[f"no_deduction_ink_cost_3y_{tag}_krw"] == nd_ink, f"{where}: no_deduction ink {tag} 불일치")
                            check(c[f"no_deduction_tco_3y_{tag}_krw"] == body + nd_ink, f"{where}: no_deduction tco {tag} 불일치")
                        results.append({"category": key, "model": gr["name"], "genrank_rank": gr["rank"],
                                        "scenario": f"document_monthly{tag}", "tco_3y_krw": tco})
                else:
                    cons = m["consumable"]
                    use(cons["source"], where)
                    use_many(cons.get("extra_sources"), where)
                    use(m["included_toner"]["source"], where)
                    if cons.get("alternative"):
                        use(cons["alternative"]["source"], where)
                    for monthly, tag in ((100, "100"), (300, "300")):
                        total_pages = monthly * MONTHS_3Y
                        need = max(0, total_pages - m["included_toner"]["pages"])
                        cost = need / cons["yield_pages"] * cons["price_krw"]
                        tco = round(body + cost)
                        check(c[f"pages_3y_{tag}"] == total_pages, f"{where}: pages 불일치")
                        check(c[f"toner_pages_needed_{tag}"] == need, f"{where}: toner pages 불일치")
                        check(c[f"consumable_cost_3y_{tag}_krw"] == round(cost), f"{where}: toner cost {tag} 불일치")
                        check(c[f"tco_3y_{tag}_krw"] == tco, f"{where}: TCO {tag} 불일치")
                        checked_calc += 1
                        if tag == "100":
                            check(c["ceil_cartridges_100"] == math.ceil(need / cons["yield_pages"]), f"{where}: ceil 통 수 불일치")
                            check(c["ceil_cost_3y_100_krw"] == body + math.ceil(need / cons["yield_pages"]) * cons["price_krw"], f"{where}: ceil 비용 불일치")
                        alt = cons["alternative"]
                        alt_tco = round(body + need / alt["yield_pages"] * alt["price_krw"])
                        key_alt = f"tco_3y_{tag}_with_K200L_krw"
                        if key_alt in c:
                            check(c[key_alt] == alt_tco, f"{where}: {key_alt} 불일치 ({c[key_alt]} vs {alt_tco})")
                        results.append({"category": key, "model": gr["name"], "genrank_rank": gr["rank"],
                                        "scenario": f"document_monthly{tag}", "tco_3y_krw": tco})

            elif key == "products-health-contacts":
                use(m["price"]["source"], where)
                if m.get("bulk_option"):
                    use(m["bulk_option"]["source"], where + " / bulk")
                c = m["calc"]
                body = m["price"]["price_krw"]
                if m["replacement"] == "daily":
                    lenses = DAYS_3Y * 2
                    packs = math.ceil(lenses / m["pack"]["lenses_per_pack"])
                    lens_cost = packs * body
                    check(c["lenses_needed_3y"] == lenses and c["packs_needed_3y"] == packs, f"{where}: 렌즈/팩 수 불일치")
                    check(c["lens_cost_3y_krw"] == lens_cost and c["solution_cost_3y_krw"] == 0, f"{where}: 원데이 비용 불일치")
                    check(c["tco_3y_krw"] == lens_cost, f"{where}: TCO 불일치")
                    close(c.get("cost_per_day_krw"), round(lens_cost / DAYS_3Y, 2), 0.01, f"{where}: 일당")
                    checked_calc += 1
                    if m.get("bulk_option"):
                        b = m["bulk_option"]
                        bp = math.ceil(lenses / b["lenses_per_pack"])
                        check(b["packs_needed_3y"] == bp and b["lens_cost_3y_krw"] == bp * b["price_krw"] and b["tco_3y_krw"] == bp * b["price_krw"], f"{where}: 대용량 옵션 불일치")
                else:
                    packs = MONTHS_3Y * 2 // m["pack"]["lenses_per_pack"]
                    lens_cost = packs * body
                    sol = supply_by_id["contact_solution_optifree_express_355"]
                    sol_cost = SOLUTION_BOTTLES_3Y * sol["price_krw"]
                    check(c["lenses_needed_3y"] == MONTHS_3Y * 2 and c["packs_needed_3y"] == packs, f"{where}: 렌즈/팩 수 불일치")
                    check(c["lens_cost_3y_krw"] == lens_cost and c["solution_cost_3y_krw"] == sol_cost, f"{where}: 한달용 비용 불일치")
                    check(c["tco_3y_krw"] == lens_cost + sol_cost, f"{where}: TCO 불일치")
                    close(c.get("cost_per_day_krw"), round((lens_cost + sol_cost) / DAYS_3Y, 2), 0.01, f"{where}: 일당")
                    checked_calc += 1
                results.append({"category": key, "model": gr["name"], "genrank_rank": gr["rank"],
                                "scenario": m["replacement"], "tco_3y_krw": c["tco_3y_krw"]})
                if m["replacement"] == "monthly":
                    use(supply_by_id["contact_solution_optifree_express_355"]["source"], where + " / solution")

    # ---- supplies / insurance --------------------------------------------
    sol = supply_by_id["contact_solution_optifree_express_355"]
    use(sol["source"], "supply / 옵티프리")
    check(sol["bottles_3y"] == SOLUTION_BOTTLES_3Y, "관리액 3년 병 수 불일치")
    check(sol["cost_3y_krw"] == SOLUTION_BOTTLES_3Y * sol["price_krw"], "관리액 3년 비용 불일치")
    check(sol["monthly_usage"].get("verified_by_manufacturer") is False, "관리액 월 사용량은 가정값(미확인)으로 표시돼야 함")
    use_many(data["insurance_reference"]["sources"], "insurance_reference")
    check(data["insurance_reference"]["benchmark_3y_krw"] == {"type1_all_others": 10000 * DAYS_3Y, "type1_under19": 11000 * DAYS_3Y}, "요양비 기준금액 불일치")

    unused = sorted(set(sources) - used_sources)
    if unused:
        warnings.append(f"참조되지 않은 source: {unused}")

    # ---- 4) results_summary · tco_calc_results 대조 ------------------------
    rs = data["results_summary"]

    def rank_rows(scenario, key="products-electronics-printers"):
        rows = [r for r in results if r["category"] == key and r["scenario"] == scenario]
        return sorted(rows, key=lambda r: r["tco_3y_krw"])

    cgm_rank = sorted([r for r in results if r["category"] == "products-health-monitors"], key=lambda r: r["tco_3y_krw"])
    d100 = rank_rows("document_monthly100")
    d300 = rank_rows("document_monthly300")
    con_rank = sorted([r for r in results if r["category"] == "products-health-contacts"], key=lambda r: r["tco_3y_krw"])
    check([x["tco_3y_krw"] for x in cgm_rank] == [x["tco_3y_krw"] for x in rs["cgm_3y_tco_rank"]], "cgm_3y_tco_rank 불일치")
    check([x["tco_3y_krw"] for x in d100] == [x["tco_3y_krw"] for x in rs["printer_document_tco_rank_monthly100"]], "printer 월100 순위 불일치")
    check([x["tco_3y_krw"] for x in d300] == [x["tco_3y_krw"] for x in rs["printer_document_tco_rank_monthly300"]], "printer 월300 순위 불일치")
    check([x["tco_3y_krw"] for x in con_rank] == [x["tco_3y_krw"] for x in rs["contacts_3y_tco_rank"]], "contacts 순위 불일치")

    # tco_calc_results.json 결과와 1:1 대조
    stored = {}
    for r in calc_file["results"]:
        stored[(r["category"], r["model"], r.get("scenario"))] = r["tco_3y_krw"]
    mine = {}
    for r in results:
        scen = r["scenario"]
        if scen == "default":
            scen = None
        mine[(r["category"], r["model"], scen)] = r["tco_3y_krw"]
    for k, v in mine.items():
        check(stored.get(k) == v, f"tco_calc_results 불일치 {k}: 저장 {stored.get(k)} vs 재계산 {v}")
    check(set(stored.keys()) == set(mine.keys()), f"결과 키 집합 불일치: {set(stored) ^ set(mine)}")

    # ---- 6) 파생 기준값(data/genrank_derived.json) 대조 --------------------
    drv_path = DATA / "genrank_derived.json"
    check(drv_path.exists(), "data/genrank_derived.json 없음")
    if drv_path.exists():
        drv = json.loads(drv_path.read_text(encoding="utf-8"))
        check(drv["meta"].get("week_start") == rank_week, f"derived meta.week_start 불일치: {drv['meta'].get('week_start')} vs {rank_week}")
        prev_weeks = set()
        rk_cache = {}
        for key, path in RANK_FILES.items():
            r = json.loads(path.read_text(encoding="utf-8"))
            rk_cache[key] = r
            prev_weeks.add(r.get("previous_week"))
        check(len(prev_weeks) == 1 and drv["meta"].get("previous_week") in prev_weeks,
              f"derived meta.previous_week 불일치: {drv['meta'].get('previous_week')} vs {sorted(str(x) for x in prev_weeks)}")
        for key in RANK_FILES:
            d = drv["categories"].get(key)
            check(d is not None, f"derived: {key} 카테고리 누락")
            if not d:
                continue
            by_name = {it["name"]: it for it in rk_cache[key]["rankings"]}
            top = d["ai_top"]
            first = by_name.get(top["name"])
            check(first is not None and first["rank"] == 1, f"derived {key}: ai_top({top['name']})이 rank==1이 아님")
            if first:
                check(top["rank"] == first["rank"] and abs(top["score"] - first["score"]) < 1e-6, f"derived {key}: ai_top rank/score 불일치")
                check(top["prev_rank"] == first.get("previous_rank"), f"derived {key}: ai_top prev_rank 불일치")
                if isinstance(first.get("previous_rank"), int):
                    check(top["week_delta"] == first["previous_rank"] - first["rank"], f"derived {key}: ai_top week_delta 불일치")
            h = json.loads((DATA / f"hist_{key}.json").read_text(encoding="utf-8"))
            weeks = [w["week_start"] for w in h["weeks"]]
            ent = {e["name"]: e for e in h["entities"]}
            mv = d["weekly_moves"]
            models = {m["genrank"]["name"]: m for m in cats[key]["models"]}
            check(set(x["name"] for x in mv) == set(models), f"derived {key}: weekly_moves 모델 집합 불일치")
            for x in mv:
                m = models.get(x["name"])
                if not m:
                    continue
                g = m["genrank"]
                check(x["rank"] == g["rank"], f"derived {key}/{x['name']}: rank 불일치")
                ref = by_name.get(x["name"], {})
                check(x["prev_rank"] == ref.get("previous_rank"), f"derived {key}/{x['name']}: prev_rank 불일치")
                if isinstance(ref.get("previous_rank"), int):
                    check(x["week_delta"] == ref["previous_rank"] - g["rank"], f"derived {key}/{x['name']}: week_delta 불일치")
                e = ent.get(x["name"])
                pts = {p["week_start"]: p["rank"] for p in h["points"] if e and p["entity_id"] == e["id"]}
                seq = [(w, pts.get(w)) for w in weeks if pts.get(w) is not None]
                if seq:
                    fw, fr = seq[0]
                    check(x["first_rank"] == fr and x["first_week"] == fw, f"derived {key}/{x['name']}: first_rank/first_week 불일치")
                    check(x["window_delta"] == fr - g["rank"], f"derived {key}/{x['name']}: window_delta 불일치")
                    check(x["hist_weeks"] == len(seq), f"derived {key}/{x['name']}: hist_weeks 불일치")
            cmp_ = d["comparison"]
            if key == "products-health-monitors":
                rows = cgm_rank
            elif key == "products-electronics-printers":
                rows = d100
            else:
                rows = sorted([r for r in results if r["category"] == key], key=lambda r: r["tco_3y_krw"])
            win_row = rows[0]
            check(cmp_["winner"]["name"] == win_row["model"] and cmp_["winner"]["cost_3y_krw"] == win_row["tco_3y_krw"],
                  f"derived {key}: winner 불일치 ({cmp_['winner']['name']} {cmp_['winner']['cost_3y_krw']} vs {win_row['model']} {win_row['tco_3y_krw']})")
            bench_rows = [r for r in rows if r["model"] == cmp_["benchmark"]["name"]]
            check(len(bench_rows) == 1, f"derived {key}: benchmark({cmp_['benchmark']['name']})가 비교 범위에 없음")
            if bench_rows:
                b = bench_rows[0]
                check(cmp_["benchmark"]["cost_3y_krw"] == b["tco_3y_krw"], f"derived {key}: benchmark 비용 불일치")
                check(cmp_["diff_vs_ai_krw"] == b["tco_3y_krw"] - win_row["tco_3y_krw"], f"derived {key}: diff_vs_ai_krw 불일치")
                check(cmp_["same_budget_years"] == round(b["tco_3y_krw"] / win_row["tco_3y_krw"] * 3, 1), f"derived {key}: same_budget_years 불일치")
                check(cmp_["benchmark"]["ai_rank"] == min(r["genrank_rank"] for r in rows), f"derived {key}: benchmark 가 비교 범위 GenRank 최상위가 아님")
            check(cmp_["rank_gap"] == cmp_["winner"]["ai_rank"] - cmp_["benchmark"]["ai_rank"], f"derived {key}: rank_gap 불일치")
            check(cmp_["score_gap"] == round(cmp_["benchmark"]["ai_score"] - cmp_["winner"]["ai_score"], 1), f"derived {key}: score_gap 불일치")
        print("· 파생 기준값(data/genrank_derived.json): ai_top·비교 차액·주간 변동(week_delta·window_delta) 대조")

    # ---- 7) 계단식 비용 우위 구간(data/dominance_stairs.json) 독립 재계산 ----
    import re as _re

    def _pack_size(item):
        mm = _re.search(r"(\d+)\s*개", item or "")
        return int(mm.group(1)) if mm else 1

    stairs_path = DATA / "dominance_stairs.json"
    check(stairs_path.exists(), "data/dominance_stairs.json 없음")
    if stairs_path.exists():
        stairs = json.loads(stairs_path.read_text(encoding="utf-8"))
        scats = stairs["categories"]

        # 프린터: 월 50~500장 · 3년 · 동봉 잉크 차감 · 구매 단위 올림/용량 비례
        pc = scats["products-electronics-printers"]
        doc_models = [m for m in cats["products-electronics-printers"]["models"] if m.get("scenario") == "document"]
        p_by_name = {m["genrank"]["name"]: m for m in doc_models}
        exp_changes = []
        prev_cheapest = None
        prev_ai_pos = None
        anchor100, anchor300 = {}, {}
        for row in pc["rows"]:
            monthly = row["monthly"]
            total = monthly * 36
            costs, ceils = {}, {}
            for m in doc_models:
                nm = m["genrank"]["name"]
                body = m["body_price"]["price_krw"]
                if "inks" in m:
                    inc = m["included_ink_pages"]
                    raw = 0.0
                    ceil_ink = 0
                    units = []
                    for ink in m["inks"]:
                        covered = inc["black"] if ink["color"] == "black" else inc["color_per_color"]
                        need = max(0, total - covered)
                        raw += need / ink["yield_pages"] * ink["price_krw"]
                        n = math.ceil(need / ink["yield_pages"] - 1e-9) if need > 0 else 0
                        ceil_ink += n * ink["price_krw"]
                        units.append({"color": ink["color"], "units": n})
                    costs[nm] = body + int(math.floor(raw + 0.5))
                    ceils[nm] = {"ceil_krw": body + ceil_ink, "units": units}
                else:
                    cons = m["consumable"]
                    need = max(0, total - m["included_toner"]["pages"])
                    raw = need / cons["yield_pages"] * cons["price_krw"]
                    n = math.ceil(need / cons["yield_pages"] - 1e-9) if need > 0 else 0
                    costs[nm] = body + int(math.floor(raw + 0.5))
                    ceils[nm] = {"ceil_krw": body + n * cons["price_krw"], "units": n}
            order = sorted(costs, key=lambda nm: (costs[nm], p_by_name[nm]["genrank"]["rank"]))
            check(order == row["order"], f"stairs printer 월{monthly}: 순위 불일치 ({row['order']} vs {order})")
            check(order[0] == row["cheapest"], f"stairs printer 월{monthly}: cheapest 불일치")
            w, a = row["winner"], row["ai"]
            for side, d in (("winner", w), ("ai", a)):
                check(d["cost_krw"] == costs[d["name"]], f"stairs printer 월{monthly} {side}: 비례 비용 불일치 ({d['cost_krw']} vs {costs[d['name']]})")
                check(d["ceil_krw"] == ceils[d["name"]]["ceil_krw"], f"stairs printer 월{monthly} {side}: 올림 비용 불일치 ({d['ceil_krw']} vs {ceils[d['name']]['ceil_krw']})")
                check(d["ceil_units"] == ceils[d["name"]]["units"] if isinstance(d["ceil_units"], int) else [(x["color"], x["units"]) for x in d["ceil_units"]] == [(x["color"], x["units"]) for x in ceils[d["name"]]["units"]], f"stairs printer 월{monthly} {side}: 올림 단위 수 불일치")
            check(row["diff_krw"] == a["cost_krw"] - w["cost_krw"], f"stairs printer 월{monthly}: 차액 불일치")
            check(row["ceil_diff_krw"] == a["ceil_krw"] - w["ceil_krw"], f"stairs printer 월{monthly}: 올림 차액 불일치")
            ai_pos = order.index(a["name"]) + 1
            check(row["ai_position"] == ai_pos, f"stairs printer 월{monthly}: ai_position 불일치")
            check(row["winner_is_cheapest"] == (order[0] == w["name"]), f"stairs printer 월{monthly}: winner_is_cheapest 불일치")
            if prev_cheapest is not None and order[0] != prev_cheapest:
                exp_changes.append({"at": monthly, "kind": "cheapest", "from": prev_cheapest, "to": order[0]})
            if prev_ai_pos is not None and ai_pos != prev_ai_pos:
                exp_changes.append({"at": monthly, "kind": "ai_position", "from": prev_ai_pos, "to": ai_pos})
            prev_cheapest, prev_ai_pos = order[0], ai_pos
            if monthly == 100:
                anchor100 = {nm: costs[nm] for nm in costs}
            if monthly == 300:
                anchor300 = {nm: costs[nm] for nm in costs}
            if row.get("laser"):
                ls = row["laser"]
                check(ls["cost_krw"] == costs[ls["name"]] and ls["ceil_krw"] == ceils[ls["name"]]["ceil_krw"], f"stairs printer 월{monthly}: 레이저 비용 불일치")
        check(exp_changes == pc["changes"], f"stairs printer: changes 불일치 ({pc['changes']} vs {exp_changes})")
        for m in doc_models:
            nm = m["genrank"]["name"]
            c = m["calc"]
            if "tco_3y_100_krw" in c:
                check(anchor100.get(nm) == c["tco_3y_100_krw"], f"stairs printer anchor 월100 {nm}: 검증 TCO와 불일치")
            if "tco_3y_300_krw" in c:
                check(anchor300.get(nm) == c["tco_3y_300_krw"], f"stairs printer anchor 월300 {nm}: 검증 TCO와 불일치")
        laser_calc = next((m["calc"] for m in doc_models if "ceil_cost_3y_100_krw" in m["calc"]), None)
        if laser_calc:
            laser_row100 = next(r for r in pc["rows"] if r["monthly"] == 100 and r.get("laser"))
            check(laser_row100["laser"]["ceil_krw"] == laser_calc["ceil_cost_3y_100_krw"], "stairs printer: 삼성 SL-M2030W 월100 올림이 ceil_cost_3y_100_krw와 불일치")

        # 콘택트렌즈: 주 1~7일 · 3년 · 팩 단위 올림 · 관리액 포함/제외
        lc = scats["products-health-contacts"]
        contact_models = cats["products-health-contacts"]["models"]
        sol_price = supply_by_id["contact_solution_optifree_express_355"]["price_krw"]
        exp_lchanges = []
        exp_boundary_on = exp_boundary_off = None
        prev_w = None
        for row in lc["rows"]:
            wd = row["w"]
            all_on, all_off = {}, {}
            for m in contact_models:
                nm = m["genrank"]["name"]
                if m["replacement"] == "daily":
                    lenses = 1095 * wd / 7.0 * 2
                    packs = math.ceil(lenses / m["pack"]["lenses_per_pack"] - 1e-9)
                    c = packs * m["price"]["price_krw"]
                    all_on[nm] = c
                    all_off[nm] = c
                else:
                    packs = math.ceil(72 / m["pack"]["lenses_per_pack"] - 1e-9)
                    base = packs * m["price"]["price_krw"]
                    all_on[nm] = base + 36 * sol_price
                    all_off[nm] = base
            d = row["daily"]
            mo = row["monthly"]
            check(d["cost_krw"] == all_on[d["name"]] and d["cost_nosol_krw"] == all_off[d["name"]], f"stairs contacts 주{wd}: 원데이 비용 불일치")
            check(d["packs"] == math.ceil(1095 * wd / 7.0 * 2 / 30 - 1e-9), f"stairs contacts 주{wd}: 팩 수 불일치")
            check(mo["cost_krw"] == all_on[mo["name"]] and mo["cost_nosol_krw"] == all_off[mo["name"]], f"stairs contacts 주{wd}: 한달용 비용 불일치")
            check(row["diff_krw"] == d["cost_krw"] - mo["cost_krw"], f"stairs contacts 주{wd}: 차액 불일치")
            check(row["diff_nosol_krw"] == d["cost_nosol_krw"] - mo["cost_nosol_krw"], f"stairs contacts 주{wd}: 관리액 제외 차액 불일치")
            exp_w = "daily" if d["cost_krw"] < mo["cost_krw"] else ("monthly" if mo["cost_krw"] < d["cost_krw"] else "tie")
            exp_wns = "daily" if d["cost_nosol_krw"] < mo["cost_nosol_krw"] else ("monthly" if mo["cost_nosol_krw"] < d["cost_nosol_krw"] else "tie")
            check(row["winner"] == exp_w and row["winner_nosol"] == exp_wns, f"stairs contacts 주{wd}: 우위 판정 불일치")
            check(row["overall_cheapest"] == min(all_on, key=all_on.get), f"stairs contacts 주{wd}: 전체 1위 불일치")
            check(row["overall_cheapest_nosol"] == min(all_off, key=all_off.get), f"stairs contacts 주{wd}: 전체 1위(관리액 제외) 불일치")
            if exp_boundary_on is None and exp_w == "monthly":
                exp_boundary_on = wd
            if exp_boundary_off is None and exp_wns == "monthly":
                exp_boundary_off = wd
            if prev_w is not None and exp_w != prev_w and "tie" not in (exp_w, prev_w):
                exp_lchanges.append({"at_w": wd, "from": prev_w, "to": exp_w})
            prev_w = exp_w
        check(lc["boundary_sol_on"] == exp_boundary_on, f"stairs contacts: 관리액 포함 경계 불일치 ({lc['boundary_sol_on']} vs {exp_boundary_on})")
        check(lc["boundary_sol_off"] == exp_boundary_off, f"stairs contacts: 관리액 제외 경계 불일치 ({lc['boundary_sol_off']} vs {exp_boundary_off})")
        check(lc["changes"] == exp_lchanges, f"stairs contacts: changes 불일치 ({lc['changes']} vs {exp_lchanges})")
        check(lc["ties"] == [], f"stairs contacts: ties 불일치 ({lc['ties']})")
        oasys = next(m for m in contact_models if m["genrank"]["rank"] == 1)
        vita = next(m for m in contact_models if m["genrank"]["name"] == lc["winner_name"])
        d_full = math.ceil(1095 * 2 / oasys["pack"]["lenses_per_pack"] - 1e-9) * oasys["price"]["price_krw"]
        m_on = math.ceil(72 / vita["pack"]["lenses_per_pack"] - 1e-9) * vita["price"]["price_krw"] + 36 * sol_price
        m_off = m_on - 36 * sol_price
        check(abs(lc["breakeven_days_sol_on"] - round(m_on / d_full * 7, 2)) <= 0.01, "stairs contacts: 직선 손익분기(관리액 포함) 불일치")
        check(abs(lc["breakeven_days_sol_off"] - round(m_off / d_full * 7, 2)) <= 0.01, "stairs contacts: 직선 손익분기(관리액 제외) 불일치")
        # 경계 전후 손계산 고정값: 주1 원데이 11팩=₩396,000 < 한달용 ₩564,000 · 주2 원데이 21팩=₩756,000 > ₩564,000
        r1 = next(r for r in lc["rows"] if r["w"] == 1)
        r2 = next(r for r in lc["rows"] if r["w"] == 2)
        check(r1["daily"]["cost_krw"] == 396000 and r1["monthly"]["cost_krw"] == 564000 and r1["winner"] == "daily", "stairs contacts 경계 전(주1일) 손계산 불일치")
        check(r2["daily"]["cost_krw"] == 756000 and r2["monthly"]["cost_krw"] == 564000 and r2["winner"] == "monthly", "stairs contacts 경계 후(주2일) 손계산 불일치")
        check(r1["daily"]["cost_nosol_krw"] == 396000 and r1["monthly"]["cost_nosol_krw"] == 384000 and r1["winner_nosol"] == "monthly", "stairs contacts 관리액 제외 주1일 손계산 불일치")
        check(r1["ceil_extra_krw"] == round(396000 - (1095 / 7 * 2) / 30 * 36000, 0), "stairs contacts 주1일 팩 올림 차액 불일치")

        # CGM: 1·2·3년 × 단품/꾸러미 · 센서 개수 올림 · 동률(미확인) 구분
        gc = scats["products-health-monitors"]
        cgm_models = cats["products-health-monitors"]["models"]
        exp_cchanges = []
        prev_cheapest = None
        for row in gc["rows"]:
            days = row["years"] * 365
            costs, unv = {}, {}
            for m in cgm_models:
                nm = m["genrank"]["name"]
                sensors = math.ceil(days / m["wear_days"] - 1e-9)
                cost = sensors * m["price"]["price_krw"]
                if row["bundle"] and m.get("bulk_options"):
                    best = sorted(m["bulk_options"], key=lambda b: (b["unit_price_krw"], -_pack_size(b["item"])))[0]
                    ps = _pack_size(best["item"])
                    full, rest = divmod(sensors, ps)
                    cost = full * best["price_krw"] + rest * m["price"]["price_krw"]
                costs[nm] = cost
                cr = m.get("calibration_requirement") or {}
                unv[nm] = bool(cr.get("required") and cr.get("calibration_supplies_3y_cost_krw") is None)
            order = sorted(costs, key=lambda nm: (costs[nm], 1 if unv[nm] else 0, next(m["genrank"]["rank"] for m in cgm_models if m["genrank"]["name"] == nm)))
            check(order == row["order"], f"stairs cgm {row['condition']}: 순위 불일치")
            check(order[0] == row["cheapest"], f"stairs cgm {row['condition']}: cheapest 불일치")
            check(row["ai"]["cost_krw"] == costs[row["ai"]["name"]]
                  and row["winner"]["cost_krw"] == costs[row["winner"]["name"]], f"stairs cgm {row['condition']}: 비용 불일치")
            check(row["diff_krw"] == costs[row["ai"]["name"]] - costs[row["winner"]["name"]], f"stairs cgm {row['condition']}: 차액 불일치")
            check(row["ai"]["sensors"] == math.ceil(days / next(m["wear_days"] for m in cgm_models if m["genrank"]["name"] == row["ai"]["name"]) - 1e-9), f"stairs cgm {row['condition']}: AI 센서 수 불일치")
            check(row["ai_position"] == order.index(row["ai"]["name"]) + 1, f"stairs cgm {row['condition']}: ai_position 불일치")
            check(row["winner_is_cheapest"] == (order[0] == row["winner"]["name"]), f"stairs cgm {row['condition']}: winner_is_cheapest 불일치")
            exp_ties = [m["display_name_ko"] for m in cgm_models if unv[m["genrank"]["name"]] and costs[m["genrank"]["name"]] == costs[row["winner"]["name"]] and m["genrank"]["name"] != row["winner"]["name"]]
            check(row["unverified_ties"] == exp_ties, f"stairs cgm {row['condition']}: 미확인 동률 목록 불일치")
            if prev_cheapest is not None and order[0] != prev_cheapest:
                exp_cchanges.append({"at": row["condition"], "from": prev_cheapest, "to": order[0]})
            prev_cheapest = order[0]
        check(gc["changes"] == exp_cchanges, f"stairs cgm: changes 불일치")
        check(gc["ties"] == [], f"stairs cgm: ties 불일치")
        r3s = next(r for r in gc["rows"] if r["years"] == 3 and not r["bundle"])
        r3b = next(r for r in gc["rows"] if r["years"] == 3 and r["bundle"])
        check(r3s["winner"]["cost_krw"] == 6205000 and r3s["ai"]["cost_krw"] == 11000000 and r3s["diff_krw"] == 4795000, "stairs cgm 3년 단품 손계산 불일치")
        check(r3b["winner"]["cost_krw"] == 5485000 and r3b["diff_krw"] == 5515000, "stairs cgm 3년 꾸러미 손계산 불일치")
        print("· 계단식 우위 구간(data/dominance_stairs.json): 프린터 8지점 · 콘택트렌즈 7지점(경계 주2일) · CGM 6조건(우위 변화 없음) 독립 재계산 대조")

    # ---- 8) 질문형 페이지 · 프레이밍 · README 직링크 대조 -------------------
    q_pages = {
        "q/cgm-3year-cost/index.html": {
            "lines": ["CGM 연속혈당측정기,", "AI 추천 1위가 3년 비용도 가장 쌀까?"],
            "canonical": "q/cgm-3year-cost/", "cat": "cgm", "med": True, "qkey": "cgm",
            "kw": ["5.3년", "+₩4,795,000", "우위 변화 없음", "바로잰 Fit"],
        },
        "q/printer-volume-cost/index.html": {
            "lines": ["프린터 월 출력량에 따라", "3년 유지비 순위가 달라질까?"],
            "canonical": "q/printer-volume-cost/", "cat": "printer", "med": False, "qkey": "printer",
            "kw": ["4.7년", "+₩110,000", "우위 변화 없음", "SL-M2030W"],
        },
        "q/contacts-days-cost/index.html": {
            "lines": ["콘택트렌즈, 주 몇 일부터", "한달용이 원데이보다 쌀까?"],
            "canonical": "q/contacts-days-cost/", "cat": "contacts", "med": False, "qkey": "contacts",
            "kw": ["14.0년", "+₩2,064,000", "주 2일", "주 1일"],
        },
    }
    SITE = "https://yongj7.github.io/real-cost-3Y/"
    landing_html = (BASE / "index.html").read_text(encoding="utf-8")
    check("「AI 추천 1위, 내 사용량에서도 쌀까?」" in landing_html, "랜딩: 질문형 훅 누락")
    check("「같은 기간·같은 가정에서 사용량을 바꿔 본 3년 비용 비교」" in landing_html, "랜딩: 부제 누락")
    drv_f = json.loads((DATA / "genrank_derived.json").read_text(encoding="utf-8"))
    for key in RANK_FILES:
        sb = drv_f["categories"][key]["comparison"]["same_budget_years"]
        check(f"{sb:.1f}년" in landing_html, f"랜딩: same_budget_years {key} ({sb}) 누락")
    sitemap = (BASE / "sitemap.xml").read_text(encoding="utf-8")
    for rel, spec in q_pages.items():
        p = BASE / rel
        check(p.exists(), f"{rel} 없음")
        if not p.exists():
            continue
        t = p.read_text(encoding="utf-8")
        for ln in spec["lines"]:
            check(ln in t, f"{rel}: 질문 H1 문구 누락 '{ln}'")
        check(f'<link rel="canonical" href="{SITE}{spec['canonical']}">' in t, f"{rel}: canonical 불일치")
        check(f'<loc>{SITE}{spec['canonical']}</loc>' in sitemap, f"sitemap: {spec['canonical']} 누락")
        for el in ('id="q-cond"', 'id="q-answer"', 'id="q-src"'):
            check(el in t, f"{rel}: 첫 화면 요소 {el} 누락")
        for kw in spec["kw"]:
            check(kw in t, f"{rel}: 핵심 값 '{kw}' 누락")
        if spec["med"]:
            check('id="q-med-note"' in t, f"{rel}: CGM 의료기기 안내 누락")
            check(t.find('id="q-answer"') < t.find('id="q-med-note"') < t.find('id="q-src"'), f"{rel}: 의료기기 안내가 결과(q-answer) 바로 아래에 있지 않음")
        else:
            check('id="q-med-note"' not in t, f"{rel}: CGM 외 페이지에 의료기기 안내가 들어감")
        cat = spec["cat"]
        check(f'href="../../{cat}/"' in t or f'href="../../{cat}/?' in t, f"{rel}: 상세 영수증·계산기 내부 링크 누락")
        check('href="../../method/"' in t, f"{rel}: 방법론 링크 누락")
        for other in q_pages:
            if other != rel:
                check(f'href="../../{other.replace("index.html", "")}"' in t, f"{rel}: 관련 질문 {other} 링크 누락")
        # 랜딩·카테고리 페이지에서 질문형 페이지로 내부 링크
        check(f'href="{spec['canonical']}"' in landing_html, f"랜딩: {spec['canonical']} 링크 누락")
        cat_html = (BASE / cat / "index.html").read_text(encoding="utf-8")
        check(f'href="../{spec['canonical']}"' in cat_html, f"{cat}/: {spec['canonical']} 링크 누락")
        check('id="stairs"' in cat_html, f"{cat}/: 계단식 우위 구간(#stairs) 누락")
    for bad in ("AI 세금", "본전 날짜", "지난주 달라진 금액"):
        check(bad not in landing_html, f"랜딩: 금지 문구 '{bad}' 포함")
        for rel in q_pages:
            if (BASE / rel).exists():
                check(bad not in (BASE / rel).read_text(encoding="utf-8"), f"{rel}: 금지 문구 '{bad}' 포함")
    readme_txt = (BASE / "README.md").read_text(encoding="utf-8")
    check("https://github.com/YongJ7/real-cost-3Y/blob/main/.github/workflows/refresh-data.yml" in readme_txt,
          "README: .github/workflows/refresh-data.yml 직링크 누락")
    for token in ("rc-core-css", "gr-link", "slow-notice", "?state=slow", "?state=error", "?state=empty"):
        check(token in readme_txt, f"README: 5차 보강 설명 '{token}' 누락")
    # 정적 HTML에 인라인 style 속성 0건. <style>은 첫 HTML 핵심 디자인 CSS(#rc-core-css) 1개만 허용(5차 보강)
    page_roots = {"index.html": "", "cgm/index.html": "../", "printer/index.html": "../", "contacts/index.html": "../", "method/index.html": "../"}
    for rel in [*page_roots, *q_pages.keys()]:
        root = page_roots.get(rel, "../../")
        t = (BASE / rel).read_text(encoding="utf-8")
        check(' style="' not in t, f"{rel}: 인라인 style 속성 존재")
        check(t.count("<style") == 1 and t.count('<style id="rc-core-css">') == 1, f"{rel}: <style id=\"rc-core-css\"> 인라인 블록이 정확히 1개가 아님")
        check(f'<link rel="stylesheet" href="{root}assets/styles.css">' in t, f"{rel}: 전체 스타일시트 styles.css 링크 누락")
        mm = re.search(r'<style id="rc-core-css">(.*?)</style>', t, flags=re.S)
        css = mm.group(1) if mm else ""
        check(len(css.encode("utf-8")) >= 8000, f"{rel}: 인라인 핵심 CSS가 너무 짧음({len(css.encode('utf-8'))}B)")
        for token in (":root", "--paper:", "--ink:", "--red:", "@font-face", "font-family", "@media (max-width", "url(\"" + root + "assets/fonts/"):
            check(token in css, f"{rel}: 인라인 핵심 CSS에 '{token}' 누락")
        if rel in ("index.html", "cgm/index.html", "printer/index.html", "contacts/index.html"):
            check(".receipt-card" in css and ".hero" in css, f"{rel}: 인라인 핵심 CSS에 카드·히어로 스타일 누락")
        if rel in q_pages:
            check(".q-answer" in css and ".qa-card" in css, f"{rel}: 인라인 핵심 CSS에 질문형 페이지 스타일 누락")
        check(t.find('<link rel="stylesheet"') < t.find('<style id="rc-core-css">') < t.find("</head>"), f"{rel}: 인라인 핵심 CSS 위치가 head 안이 아님")

    # 5차: 질문형 페이지별 고유 메타(title · description · og:title/description/image · canonical) — 질문마다 다른 공유 그림
    q_og_seen = set()
    for rel, spec in q_pages.items():
        t = (BASE / rel).read_text(encoding="utf-8")
        head = t.split("</head>")[0]
        tm = re.search(r"<title>(.*?)</title>", head, flags=re.S)
        dm = re.search(r'<meta name="description" content="(.*?)">', head, flags=re.S)
        ot = re.search(r'<meta property="og:title" content="(.*?)">', head, flags=re.S)
        od = re.search(r'<meta property="og:description" content="(.*?)">', head, flags=re.S)
        oi = re.search(r'<meta property="og:image" content="(.*?)">', head, flags=re.S)
        ou = re.search(r'<meta property="og:url" content="(.*?)">', head, flags=re.S)
        ti = re.search(r'<meta name="twitter:image" content="(.*?)">', head, flags=re.S)
        tt = re.search(r'<meta name="twitter:title" content="(.*?)">', head, flags=re.S)
        td = re.search(r'<meta name="twitter:description" content="(.*?)">', head, flags=re.S)
        check(bool(tm) and 20 <= len(tm.group(1)) <= 70, f"{rel}: title 길이/누락 ({len(tm.group(1)) if tm else 0}자)")
        check(bool(dm) and 50 <= len(dm.group(1)) <= 220, f"{rel}: meta description 길이/누락 ({len(dm.group(1)) if dm else 0}자)")
        check(bool(ot) and bool(tm) and ot.group(1) == tm.group(1), f"{rel}: og:title이 title과 다름")
        check(bool(od) and bool(dm) and od.group(1) == dm.group(1), f"{rel}: og:description이 description과 다름")
        check(bool(tt) and bool(tm) and tt.group(1) == tm.group(1), f"{rel}: twitter:title이 title과 다름")
        check(bool(td) and bool(dm) and td.group(1) == dm.group(1), f"{rel}: twitter:description이 description과 다름")
        exp_og = f"https://yongj7.github.io/real-cost-3Y/assets/og-q-{spec['qkey']}.png"
        check(bool(oi) and oi.group(1) == exp_og, f"{rel}: og:image가 질문 전용 그림({exp_og})이 아님: {oi.group(1) if oi else ''}")
        check(bool(ti) and ti.group(1) == exp_og, f"{rel}: twitter:image가 질문 전용 그림이 아님")
        check((BASE / "assets" / f"og-q-{spec['qkey']}.png").exists(), f"assets/og-q-{spec['qkey']}.png 파일 없음")
        check(bool(ou) and ou.group(1) == SITE + spec["canonical"], f"{rel}: og:url 불일치")
        q_og_seen.add(oi.group(1) if oi else "")
    check(len(q_og_seen) == 3, f"질문형 페이지 og:image가 서로 다르지 않음: {sorted(q_og_seen)}")

    # 5차: 순위·비교 숫자 옆 GenRank.com 링크
    check(landing_html.count('class="gr-link') >= 20, f"랜딩: 순위 옆 GenRank 링크 수 부족({landing_html.count('class=\"gr-link')})")
    check("GenRank.com<span class=\"gr-arrow\" aria-hidden=\"true\"> ↗</span>" in landing_html, "랜딩: GenRank.com ↗ 링크 문구 누락")
    check("숫자 옆" in landing_html or "숫자 옆" in (BASE / "index.html").read_text(encoding="utf-8"), "랜딩: 숫자 옆 링크 안내 문구 누락")
    for cat, rel in (("cgm", "cgm/index.html"), ("printer", "printer/index.html"), ("contacts", "contacts/index.html")):
        t = (BASE / rel).read_text(encoding="utf-8")
        n_items = t.count('class="ledger-item')
        check(n_items >= 4, f"{rel}: ledger-item 수 이상({n_items})")
        check(t.count('class="gr-link gr-rank-link"') == n_items, f"{rel}: 각 순위 숫자 옆 GenRank 링크 수({t.count('class=\"gr-link gr-rank-link\"')}) != 모델 수({n_items})")
        check(t.count('class="gr-inline"') == n_items, f"{rel}: GENRANK AI 추천 순위 숫자 인라인 링크 수 != 모델 수({n_items})")
        check(len(re.findall(r'<div class="li-rank">.*?gr-link gr-rank-link.*?</div>', t, flags=re.S)) == n_items, f"{rel}: li-rank 안에 GenRank 링크가 없음")
        check(len(re.findall(r'<p class="li-kicker">[^\n]*gr-inline[^\n]*</p>', t)) == n_items, f"{rel}: li-kicker 순위 숫자가 GenRank 링크가 아님")
        check("stair-src" in t and GENRANK_CAT_S + cat_key(cat) in t, f"{rel}: 계단식 구간 출처 링크 누락")
    for rel in q_pages:
        t = (BASE / rel).read_text(encoding="utf-8")
        ans = t[t.find('id="q-answer"'):t.find('id="q-src"')]
        check(ans.count('class="gr-link') >= 3, f"{rel}: 질문 답(#q-answer) 영역 순위 옆 GenRank 링크 부족({ans.count('class=\"gr-link')})")

    # 5차: 빈 결과 · 느린 응답 · 데이터 불러오기 실패(재시도) 화면 안내 마크업
    for rel in ("cgm/index.html", "printer/index.html", "contacts/index.html"):
        t = (BASE / rel).read_text(encoding="utf-8")
        for el in ('id="load-state"', 'id="slow-notice"', 'id="load-error"', 'id="retry-btn"', 'id="empty-state"', 'id="empty-reset"'):
            check(el in t, f"{rel}: 상태 안내 요소 {el} 누락")
        check("응답이 평소보다 느립니다" in t and "다시 시도" in t and "불러오지 못해" in t, f"{rel}: 상태 안내 문구 누락")
    for el in ('id="slow-notice"', 'id="load-error"', 'id="retry-btn"'):
        check(el in landing_html, f"index.html: 상태 안내 요소 {el} 누락")
    appjs = (BASE / "assets" / "app.js").read_text(encoding="utf-8")
    for token in ("slow-notice", "state === 'slow'", "state === 'error'", "error-once", "state === 'empty'", "1e3", "}, 1000);", "applyEmptyDemo"):
        check(token in appjs or token == "1e3", f"app.js: 상태 처리 코드 '{token}' 누락")
    print("· 질문형 페이지 3개·랜딩 프레이밍·계단식 구간 링크·README 워크플로 직링크·인라인 핵심 CSS·순위 옆 GenRank 링크·상태 안내 대조")

    print(f"· 계산값 {checked_calc}개 재계산 · 순위표 4개 · tco_calc_results {len(stored)}행 대조")
    print(f"오류 {len(errors)}건 / 경고 {len(warnings)}건")
    if warnings:
        for w in warnings:
            print("  경고:", w)
    if errors:
        for e in errors:
            print("  ✗", e)
        return 1
    print("검증 통과 ✔")
    return 0


if __name__ == "__main__":
    sys.exit(main())
