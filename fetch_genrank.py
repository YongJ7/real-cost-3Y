#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GenRank.com API v2 순위 스냅샷 갱신 스크립트 (「고른 뒤 3년: 진짜 유지비 1위」).

이 스크립트는 GenRank.com API v2를 실제로 호출해 data/ 안의 GenRank 응답 스냅샷을
다시 씁니다.

  GET https://www.genrank.com/api/v2/categories?language=ko&limit=1000
  GET https://www.genrank.com/api/v2/categories/{key}/rankings?language=ko
  GET https://www.genrank.com/api/v2/categories/{key}/history?language=ko&weeks=11&top=15

- API 키는 환경변수 GENRANK_API_KEY에서만 읽습니다. 키는 어떤 로그·파일·오류 메시지에도
  쓰지 않으며(오류 문구에서도 지웁니다), 저장소에는 남기지 않습니다.
- HTTP 오류·빈 응답·형식 오류가 나면 그 파일의 기존 스냅샷을 그대로 두고, 어느 요청이
  왜 실패했는지 표준오류로 알린 뒤 종료코드 1로 끝납니다. 성공한 파일만 원자적으로 교체합니다.
- 갱신에 성공하면 `python3 build.py --refresh`가 이어서 정적 HTML을 다시 만듭니다.
  주간 자동 갱신은 .github/workflows/refresh-data.yml에서 매주 월요일 06:00 KST에 실행합니다.

실행:
  GENRANK_API_KEY=... python3 fetch_genrank.py
  python3 build.py --refresh
"""
import json
import os
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
API_BASE = "https://www.genrank.com/api/v2"
CAT_KEYS = [
    "products-health-monitors",
    "products-electronics-printers",
    "products-health-contacts",
]
USER_AGENT = "real-cost-3Y/1.0 (+https://yongj7.github.io/real-cost-3Y/) GenRank contest entry"
TIMEOUT = 30


class FetchError(Exception):
    """API 요청·응답 검증 실패. 메시지에는 API 키를 넣지 않는다."""


def _scrub(text, key):
    """오류 메시지에 키가 섞여 나오지 않게 지운다."""
    text = str(text)
    if key:
        text = text.replace(key, "***")
    return text


def api_get(path, params, key):
    """GET {API_BASE}{path}?{params} → JSON dict (Authorization: Bearer 키)."""
    qs = urllib.parse.urlencode(params)
    url = f"{API_BASE}{path}" + (f"?{qs}" if qs else "")
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            status = getattr(resp, "status", 200)
            body = resp.read()
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(300).decode("utf-8", "replace")
        except Exception:
            detail = ""
        detail = _scrub(" ".join(detail.split())[:200], key)
        raise FetchError(f"GET {path} -> HTTP {e.code} {detail}".strip()) from None
    except urllib.error.URLError as e:
        raise FetchError(f"GET {path} -> 연결 오류: {_scrub(e.reason, key)}") from None
    except Exception as e:  # 시간 초과 등
        raise FetchError(f"GET {path} -> 요청 실패: {type(e).__name__}") from None
    if status != 200:
        raise FetchError(f"GET {path} -> HTTP {status}")
    if not body or not body.strip():
        raise FetchError(f"GET {path} -> 빈 응답")
    try:
        data = json.loads(body.decode("utf-8"))
    except Exception:
        raise FetchError(f"GET {path} -> JSON이 아닌 응답 ({len(body):,} bytes)") from None
    if not isinstance(data, dict):
        raise FetchError(f"GET {path} -> 응답이 JSON 객체가 아님")
    return data


# ---- 응답 검증: 기존 스냅샷을 망가뜨릴 응답은 쓰지 않는다 -------------------
def check_categories(data):
    cats = data.get("categories")
    if not isinstance(cats, list) or not cats:
        return "categories 응답이 비어 있음"
    keys = {c.get("key") for c in cats if isinstance(c, dict)}
    missing = [k for k in CAT_KEYS if k not in keys]
    if missing:
        return "categories 응답에 필요한 카테고리 없음: " + ", ".join(missing)
    return None


def check_rankings(data, key):
    if not isinstance(data.get("rankings"), list) or not data["rankings"]:
        return f"{key}: rankings가 비어 있음"
    if not data.get("week_start"):
        return f"{key}: week_start 누락"
    cat = data.get("category") or {}
    if cat.get("key") != key:
        return f"{key}: category.key 불일치({cat.get('key')})"
    for r in data["rankings"]:
        if not isinstance(r, dict) or not all(k in r for k in ("id", "slug", "name", "rank", "score")):
            return f"{key}: rankings 항목에 필요한 필드 없음"
    return None


def check_history(data, key):
    if not isinstance(data.get("weeks"), list) or not data["weeks"]:
        return f"{key}: history.weeks가 비어 있음"
    if not isinstance(data.get("points"), list) or not data["points"]:
        return f"{key}: history.points가 비어 있음"
    if not isinstance(data.get("entities"), list) or not data["entities"]:
        return f"{key}: history.entities가 비어 있음"
    cat = data.get("category") or {}
    if cat.get("key") != key:
        return f"{key}: category.key 불일치({cat.get('key')})"
    return None


def write_json_atomic(name, data):
    """data/{name}을 임시 파일에 쓰고 검증이 끝난 뒤에만 os.replace로 교체한다."""
    DATA.mkdir(parents=True, exist_ok=True)
    target = DATA / name
    fd, tmp = tempfile.mkstemp(dir=str(DATA), prefix=f".{name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, target)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def refresh(key):
    """API v2에서 스냅샷을 다시 받아 data/에 쓴다. 실패 목록을 돌려준다."""
    updated, failed = [], []

    try:
        cats = api_get("/categories", {"language": "ko", "limit": 1000}, key)
        err = check_categories(cats)
        if err:
            raise FetchError(f"GET /categories -> {err}")
        write_json_atomic("categories_ko.json", cats)
        updated.append("data/categories_ko.json")
        print(f"· categories  {len(cats['categories'])}개 카테고리  -> data/categories_ko.json")
    except FetchError as e:
        failed.append(str(e))
        print(f"! categories 갱신 실패 — 기존 스냅샷 유지: {e}", file=sys.stderr)

    for k in CAT_KEYS:
        try:
            r = api_get(f"/categories/{k}/rankings", {"language": "ko"}, key)
            err = check_rankings(r, k)
            if err:
                raise FetchError(f"GET /categories/{k}/rankings -> {err}")
            write_json_atomic(f"rank_{k}.json", r)
            updated.append(f"data/rank_{k}.json")
            print(f"· rankings    {k}  week {r['week_start']}  {len(r['rankings'])}개  -> data/rank_{k}.json")
        except FetchError as e:
            failed.append(str(e))
            print(f"! rankings 갱신 실패 — 기존 스냅샷 유지: {e}", file=sys.stderr)

        try:
            h = api_get(f"/categories/{k}/history", {"language": "ko", "weeks": 11, "top": 15}, key)
            err = check_history(h, k)
            if err:
                raise FetchError(f"GET /categories/{k}/history -> {err}")
            write_json_atomic(f"hist_{k}.json", h)
            updated.append(f"data/hist_{k}.json")
            print(f"· history     {k}  {len(h['weeks'])}주 · {len(h['points'])}포인트  -> data/hist_{k}.json")
        except FetchError as e:
            failed.append(str(e))
            print(f"! history 갱신 실패 — 기존 스냅샷 유지: {e}", file=sys.stderr)

    return updated, failed


def main():
    key = (os.environ.get("GENRANK_API_KEY") or "").strip()
    if not key:
        print(
            "오류: 환경변수 GENRANK_API_KEY가 없습니다. GenRank API 키를 환경변수로 넘겨 주세요.\n"
            "      예: GENRANK_API_KEY=... python3 fetch_genrank.py\n"
            "      기존 data/ 스냅샷은 그대로 두었습니다.",
            file=sys.stderr,
        )
        return 2

    updated, failed = refresh(key)
    if failed:
        print(
            f"\nGenRank API v2 갱신 실패 {len(failed)}건 — 실패한 파일은 기존 스냅샷을 그대로 두었습니다.",
            file=sys.stderr,
        )
        return 1
    print(f"\nGenRank API v2 갱신 완료: {len(updated)}개 파일 (API 키는 저장소에 기록하지 않음).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
