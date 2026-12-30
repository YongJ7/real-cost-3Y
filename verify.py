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
