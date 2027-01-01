# 고른 뒤 3년: 진짜 유지비 1위

> **AI가 1위로 추천해 준 제품, 3년 내내 내 지갑에서도 진짜 1위일까?**

GenRank.com 개발·영상 공모전 2027(개발 트랙) 출품작입니다. GenRank.com의 **AI 추천 순위(한국 인덱스 · 2026-12-27 주차)** 에 공식 판매처·제조사 페이지에서 직접 확인한 **판매가·교체 주기·소모품 비용(2026-12-30 확인)** 을 결합해, 3년 총비용(TCO)이 뒤집히는 순간을 **종이 영수증** 스타일로 보여 주는 정적 웹앱입니다.

### 주간 자동 갱신 — 바로가기

**워크플로 파일(실제 GitHub)**: https://github.com/YongJ7/real-cost-3Y/blob/main/.github/workflows/refresh-data.yml

**실행·오류 확인 위치**: https://github.com/YongJ7/real-cost-3Y/actions/workflows/refresh-data.yml (최근 성공 실행: https://github.com/YongJ7/real-cost-3Y/actions/runs/52680644949) · 시크릿: Repository secret `GENRANK_API_KEY` (Settings → Secrets and variables → Actions) · 주기: 매주 일요일 21:00 UTC = **월요일 06:00 KST** + 수동 실행(`workflow_dispatch`).

| 단계 | 하는 일 | 실행·오류 확인 위치 |
| --- | --- | --- |
| 1 | `python3 build.py --refresh` — GenRank API v2 호출 → `data/` 갱신 → 정적 HTML·`dominance_stairs.json` 재생성 | Actions 실행 로그의 “GenRank API v2 갱신 + 정적 빌드 (build.py --refresh)” 단계 |
| 2 | `python3 verify.py` — 독립 재계산 대조(출처 50건 · TCO 20개 · 파생 기준값 · 계단식 구간 · 질문형 페이지, 오류 0·경고 0) | 같은 실행 로그의 “독립 재계산 검증 (verify.py)” 단계 |
| 3 | 비밀값 누출 검사 — API 키가 파일에 남으면 실패(종료) | “비밀값 누출 검사” 단계 |
| 4 | 변경이 있으면 `main`·`gh-pages`에 봇 커밋·푸시 | “변경 사항 커밋·푸시 (main + gh-pages)” 단계 · 저장소 커밋 기록 |

- 배포 주소: `https://yongj7.github.io/real-cost-3Y/`
- 데이터 기준일: **2026-12-30** (GenRank 한국 인덱스 2026-12-27 주차, 방법론 v7.3)
- 공식 출처: **50건** (모두 URL·확인일·근거 문구 기록)
- 계산 범위: **3개 카테고리 · 15개 모델** — 연속혈당측정기(CGM) 4 · 프린터 6(문서 5 + 사진 1) · 콘택트렌즈 5
- **GenRank API v2를 직접 호출하는 코드가 이 저장소에 있습니다** — `fetch_genrank.py`가 `urllib.request`로 GenRank API v2(`/categories`, `/categories/{key}/rankings`, `/categories/{key}/history`)를 호출해 `data/` 스냅샷을 갱신하고, `python3 build.py --refresh`가 갱신 후 정적 HTML을 다시 만듭니다. **API 키는 저장소 어디에도 없으며** 환경변수 `GENRANK_API_KEY`(로컬 금고·GitHub Repository secret)에서만 읽습니다.
- **3차 보강(2026-12-30)** — 첫 화면 빠른 계산기, 내 조건 저장·다시 보기(localStorage), 이번 주 GenRank 순위 변동 배지(API `previous_rank`·`history`에서 계산), 결과 바로 아래 실행 CTA(공식 판매가·소모품 재확인 · 영수증 텍스트 복사 · 현재 조건 링크 · 구매 전 30초 체크리스트), 로딩 스켈레톤·오류 재시도·빈 필터 결과·localStorage 차단 안내, API 응답에서 파생한 비교 기준값(`data/genrank_derived.json`: AI 1위 선정 · 동일 예산 대비 차액 · 주간 변동). 자세한 내용은 아래 “3차 보강” 절 참고.
- **4차 마이크로 다듬기(2026-12-30)** — ① 카테고리마다 **가정 한 줄 상시 노출**(영수증 카드·상세 페이지 상단: `기준일 2026-12-30 · 핵심 가정 · 공식 출처 링크`) ② 첫 화면 **AI 1위 vs 진짜 1위 최대 차액 `+₩4,795,000`을 대표 숫자로 크게 강조**(꾸러미 시 `+₩5,515,000`) ③ **‘꼴찌(최고가)’ 훅은 AI 1위가 TCO 꼴찌일 때만**(현재 CGM 4종 중 4위만, 프린터·콘택트렌즈는 중립 카피) ④ **영수증 텍스트 복사에 비교 제품명·비교 기간·핵심 가정·기준일·출처 링크(GenRank.com + 라이브 URL)** 포함 ⑤ CGM 페이지 상단에 `3년 = 365일 × 3 = 1,095일 연속 사용·올림 계산 기준`과 **의료기기 안내**(CGM은 의료기기이므로 가격 순위는 의학적 적합성·성능 순위가 아니며, 의료진 판단을 대신하지 않습니다) 한 줄.
- **4차 보강(2027-01-01)** — 3차 재심사 57.4/80 심사평(구체적 사용자·여는 순간, 다시 찾아올 이유, 화면 코드에서 확인 어려운 스타일·오류 처리)에 대응해 ① 첫 화면 상단 **‘이번 주 바뀐 것’ 요약 카드**(`#this-week`: 이번 주 순위 변동 모델 7건 + 주간 유지비 역전 여부 한 줄) ② **‘저장 조건 변동 이력’**(`#saved-history`·`#saved-history-mini`: 방문할 때마다 날짜·주차·진짜 1위·AI 1위·차액 스냅샷 누적, 변화 시 배지) ③ **`assets/styles.css`·`assets/app.js` 분리**(인라인 `<style>`/`<script>` 코드 0건, `style` 속성 0건)와 README 실행법·코드 위치 표를 넣었습니다. 자세한 내용은 아래 “4차 보강” 절·아래 코드 위치 표 참고.
- **4차+ 보강 3종(2027-01-01)** — ① 첫 화면 **질문형 프레이밍** `「AI 추천 1위, 내 사용량에서도 쌀까?」` · 부제 `「같은 기간·같은 가정에서 사용량을 바꿔 본 3년 비용 비교」` · 대표 차액 바로 아래 **`same_budget_years` 스트립**(CGM **5.3년** · 프린터 **4.7년** · 콘택트렌즈 **14.0년**, 계산식·기준일 한 줄) ② 상세 3개 페이지의 **계단식 비용 우위 구간**(`#stairs`, 구매·교체 단위 올림 기준 표 + 차액 막대 + 우위 구간 맵, `data/dominance_stairs.json`) ③ **질문형 개별 페이지 3개**(`q/cgm-3year-cost/` · `q/printer-volume-cost/` · `q/contacts-days-cost/` — 첫 화면 4요소: 질문 H1·조건 칩·A vs B 비용·차액·우위 변화·출처와 미확인 항목)와 랜딩·카테고리 페이지의 내부 링크. 자세한 내용은 아래 “4차+ 보강” 절 참고.
- **빠른 시작(로컬 실행)** — 빌드된 저장소 폴더에서 `python3 build.py` → `python3 verify.py` → `python3 -m http.server 8000`, 브라우저에서 **`http://localhost:8000/`** 접속. GenRank API v2까지 갱신하려면 `GENRANK_API_KEY=... python3 build.py --refresh`.
- **주간 자동 갱신 활성화 완료** — `.github/workflows/refresh-data.yml`이 `main`에 올라가 있고 Repository secret `GENRANK_API_KEY`가 등록되어, 2026-12-30 수동 실행(`run #52680644949`)이 **전 단계 success**(API v2 갱신 → `verify.py` 오류 0 → 비밀값 누출 0건 → `main`·`gh-pages` 커밋 `ffa20da`)로 끝났습니다. 이후 매주 월요일 06:00 KST에 자동 실행됩니다.

---

## 1. 페이지 구조

| URL | 파일 | 내용 |
| --- | --- | --- |
| `/` | `index.html` | 메인 랜딩 — 히어로 **질문형 훅** `「AI 추천 1위, 내 사용량에서도 쌀까?」`·대표 차액·**`same_budget_years` 스트립 `#same-budget`** · **첫 화면 상단 ‘이번 주 바뀐 것’ 요약 카드**(`#this-week`) · **첫 화면 빠른 계산기**(조건 버튼·슬라이더로 즉시 1위·차액 계산, 영수증으로 이동), **저장한 내 조건으로 바로 보기**(`#saved`), **저장 조건 변동 이력**(`#saved-history`), **이번 주 GenRank 순위 변동판**(`#weekly`), 순위가 뒤집힌 **하이라이트 영수증 3장**(카드마다 주간 변동 줄), 3개 카테고리 진입, **질문으로 찾기 `#questions`**(질문형 페이지 3개 링크), 계산 방법·원칙 요약 |
| `/cgm/` | `cgm/index.html` | **연속혈당측정기(CGM) 3년 영수증** — 꾸러미 할인 토글, 기간 1/2/3년 슬라이더, 1형 당뇨 요양비 기준금액(10,000원/일·11,000원/일) 참고 표, **바로잰 Fit 보정비 별도·미포함 경고**, 모델별 공식 출처·교체 주기·계산식 펼침, 최근 11주 순위 스파크라인, **결과 바로 아래 실행 CTA·구매 전 30초 체크리스트**, 내 비교 목록 저장·모델 이름 필터, **계단식 비용 우위 구간 `#stairs`**(1·2·3년 × 단품/꾸러미, 센서 개수 올림, 의료기기 안내 포함) |
| `/printer/` | `printer/index.html` | **프린터 3년 영수증** — 월 출력량 슬라이더(50~500장) + 프리셋(100/300장), 동봉 잉크(토너) 포함/제외 보수적 계산 토글, **캐논 SELPHY CP1500 사진 월 20장 별도 영수증**, 본체·소모품 공식 출처·ISO 출력매수·계산식 펼침, 실행 CTA·체크리스트, **계단식 비용 우위 구간 `#stairs`**(월 50~500장 8지점, 잉크 1병·토너 1통 올림 + 용량 비례 병기) |
| `/contacts/` | `contacts/index.html` | **콘택트렌즈 3년 영수증** — 주 착용일수(1~7일) 슬라이더 + 기간(1/2/3년), **손익분기 역전 배너**, 한달용 관리액 포함/제외 토글(1병=1개월 가정 명시), 알콘 토탈원 90P 대용량 옵션, 공식 출처·가격 기준, 실행 CTA·체크리스트, **계단식 비용 우위 구간 `#stairs`**(주 1~7일, 30매 팩 올림 → 경계 주 2일) |
| `/method/` | `method/index.html` | 계산식 4종, **GenRank API 응답(rank·score·history)을 비교 기준으로 쓰는 방법(파생 기준값 표)**, **출처 50건 전체 목록**, 미확인·제외 항목, 검증·재현 방법, 한계·면책, AI 도구 사용 범위 |
| `/q/cgm-3year-cost/` | `q/cgm-3year-cost/index.html` | **질문형 페이지** — “CGM 연속혈당측정기, AI 추천 1위가 3년 비용도 가장 쌀까?” 첫 화면 4요소(질문 H1 · 조건 칩 · 덱스콤 G7 vs 케어센스 에어 비용·차액·우위 변화 + 의료기기 안내 · 출처/미확인), 아래 계단식 표·계산기 링크·관련 질문 |
| `/q/printer-volume-cost/` | `q/printer-volume-cost/index.html` | **질문형 페이지** — “프린터 월 출력량에 따라 3년 유지비 순위가 달라질까?” 첫 화면 4요소(질문 H1 · 조건 칩 · 브라더 DCP-T730DW vs 캐논 PIXMA G3910 비용·차액·구간별 우위 변화 · 출처/미확인), 아래 계단식 표·계산기 링크·관련 질문 |
| `/q/contacts-days-cost/` | `q/contacts-days-cost/index.html` | **질문형 페이지** — “콘택트렌즈, 주 몇 일부터 한달용이 원데이보다 쌀까?” 첫 화면 4요소(질문 H1 · 조건 칩 · 아큐브 오아시스 1-Day vs 아큐브 비타 비용·차액·경계 주 2일 · 출처/미확인), 아래 계단식 표·계산기 링크·관련 질문 |

모든 페이지(8개)는 **JavaScript 실행 전 첫 HTML 안에 본문·핵심 표·숫자·출처 링크**가 들어 있는 정적 HTML입니다(`build.py`가 생성). JS가 하는 일은 조건(기간·출력량·착용일수·토글)이 바뀔 때 숫자와 순위를 다시 계산하고, 첫 화면 빠른 계산·이번 주 바뀐 것 카드·내 조건 저장·저장 조건 변동 이력·체크리스트·필터·오류 안내를 처리하며 현재 조건을 URL 쿼리로 복사하는 것입니다. 스타일은 `assets/styles.css`, 스크립트는 `assets/app.js` 하나씩만 불러옵니다(인라인 `<style>`·`<script>` 코드 없음).

### 3차 보강 기능 (2026-12-30)

| 요구 항목 | 구현 |
| --- | --- |
| **첫 화면 즉시 사용** | 랜딩 히어로 바로 아래 `#quick` 빠른 계산기: 조건 칩 `[CGM · 3년] [CGM · 꾸러미] [프린터 · 월 300장] [프린터 · 월 100장] [렌즈 · 주 2일] [렌즈 · 매일]` + 기간·월 출력량·주 착용일 슬라이더 + 꾸러미/동봉 잉크/관리액 토글. 누르는 즉시 1위·AI 1위·차액을 계산하고 `[영수증으로 →]`가 같은 조건의 URL(`cgm/?y=3&bundle=1` 등)로 이동합니다. JS 없이도 기본값(3년·월 300장·주 2일) 결과가 정적 HTML에 있습니다. |
| **내 조건 저장 · 다시 찾아올 이유** | 조건 패널의 **내 비교 목록 저장**(상세 3개 페이지)·랜딩의 **이 조건 저장하기** → `localStorage`(`rc3.saved.v1`)에 조건·결과·주차·시각 저장. 랜딩 `#saved` “저장한 내 조건으로 바로 보기”와 상세 사이드의 “저장된 비교”에 링크·미리보기·**지난 방문 대비 변동 여부**(같은 주차면 “변동 없음”, 새 주차면 1위·AI 1위 변동, 삭제 버튼)를 표시. 지난 방문(`rc3.lastVisit.v1`)과 주차가 다르면 이번 주 변동 목록을 안내합니다. |
| **주간 변동 하이라이트** | `data/rank_*.json`의 `previous_rank`(전주 대비 ▲/▼/동일)와 `data/hist_*.json`(최근 10~11주, `window_delta`)로 계산: 랜딩 영수증 카드 3장의 `.rc-week`, 랜딩 `#weekly` 변동판(3개 카테고리), 상세 상단 `#weekly-strip`(예: 바로잰 Fit 14→7 ▲7 · 최근 11주 36→7 ▲29), 모델 행마다 `이번 주 ▲7/▼4/동일` 배지와 스파크라인 캡션(변동 포함). |
| **결과 후 실행 CTA** | 상세 3개 페이지의 verdict 바로 아래 `#do-next`: **공식 판매가·소모품 재확인**(현재 진짜 1위 모델의 검증된 공식몰·판매처·꾸러미/대용량 토너 URL로 직결, 조건을 바꾸면 1위가 바뀔 때 즉시 갱신 — 예: 콘택트렌즈 주 1일이면 AI 1위 아큐브 오아시스), **영수증 텍스트 복사**(클립보드 + “복사됨!” 피드백), **현재 조건 링크 공유**(URL 쿼리 반영), **구매 전 30초 체크리스트**(체크 상태 `localStorage` `rc3.checklist.v1` 저장). |
| **빈 결과·느린 응답·오류 안내** | 데이터 초기화 동안 `.load-state` 스켈레톤(느린 기기·지연 시 표시, JS 꺼짐이면 `html.js` 클래스가 없어 `assets/styles.css`의 `.load-state{display:none}`만으로 숨김 — 인라인 `<noscript><style>` 없음), 실패 시 `#load-error` 오류 안내 + **다시 시도**(재시도 횟수 안내) + 정적 영수증 유지, 모델 이름 필터의 **빈 결과**(`#empty-state` + **필터 초기화** 버튼), `localStorage` 차단 환경(`try/catch` + 메모리 폴백 + `.storage-note` 안내). |
| **GenRank API 응답을 비교 기준으로** | `rank == 1`인 모델을 `ai_top()`으로 선정(하드코딩 없음), `score` 격차, `previous_rank` 전주 변동, `history` 최근 10~11주 변화, **동일 예산 대비 AI 1위와 차액**(`diff_vs_ai_krw`)과 같은 예산으로 쓸 수 있는 기간(`same_budget_years`)을 `build.py`와 `assets/app.js`가 계산합니다. 결과는 `data/genrank_derived.json`에 저장되고 `verify.py`가 다시 대조하며 `/method/`에 표로 공개합니다. |

- 페이지별 고유 `<title>`, `<meta name="description">`, `<link rel="canonical">`, `og:title`, `og:description`, `og:image`(1200×630), `og:url`, `twitter:card`, JSON-LD 포함
- 모든 페이지 상단·하단에 `출처: GenRank.com (한국 인덱스 · 2026-12-27 주차)` + 카테고리 GenRank 링크(`https://www.genrank.com/ko-kr/c/{key}`)
- `영수증 공유하기` 버튼: 현재 슬라이더/토글 상태를 URL 쿼리로 반영(`history.replaceState`)하고 링크를 클립보드에 복사
- JS 데이터 로드 실패·지원하지 않는 쿼리 값일 때 친절한 영수증 안내 박스 표시 + **정적 기본 영수증 폴백 유지**
- JavaScript 꺼짐(`<noscript>`) 안내, 모바일 390×844·데스크톱 1280×800 모두 가로 넘침 없음

### 4차 마이크로 다듬기 (2026-12-30 · 뮤즈 #217 · 버드 #218·#221 피드백)

| 요구 항목 | 구현 |
| --- | --- |
| **가정 한 줄 상시 노출** | 랜딩 영수증 카드 3장의 `.rc-assume`과 상세 3개 페이지 상단 `.assume-line`: `기준일 2026-12-30 · [교체 주기/사용량 핵심 가정] · 공식 출처: [링크]`. 예) CGM `3년 = 365일 × 3 = 1,095일 연속 사용·올림 계산 기준 · 센서 10~15일 교체 · 비급여 공식 판매가(요양비 미차감) · 공식 출처: 케어센스몰 공식 판매가 · i-SENS 제품 페이지(교체 주기) · GenRank.com CGM 순위`. 상세 페이지에서는 기간·출력량·착용일수·토글을 바꾸면 `#assume-period` 문구도 함께 갱신됩니다. |
| **첫 화면 대표 차액 숫자** | 랜딩 히어로 `.hero-diff`: `+₩4,795,000`을 98px(모바일 42~64px) 큰 숫자로 강조(데스크톱 글자 크기 ≥ 70px QA). 아래 차분한 설명에 `연속혈당측정기(CGM) 3년 · AI 1위 덱스콤 G7 ₩11,000,000 → 진짜 1위 케어센스 에어 ₩6,205,000`, `꾸러미(6개 ₩450,000) 할인을 쓰면 진짜 1위는 ₩5,485,000, 차액은 +₩5,515,000까지 벌어집니다`, 다른 카테고리 차액(프린터 +₩110,000 · 콘택트렌즈 +₩2,064,000). 값은 데이터에서 동적으로 최대값을 고릅니다. |
| **CGM 한정 훅 + 중립 카피** | `hook_text(ai_pos, n_rows)`가 AI 추천 1위가 TCO 꼴찌(최고가)일 때만 `AI가 추천한 1위, 3년 뒤엔 꼴찌(최고가)`를 반환합니다. 현재는 CGM(4종 중 4위)만 해당해 CGM 카드·CGM 페이지 상단 훅·`<title>`·설명·영수증 텍스트에만 나오고, 프린터(4위/5종)·콘택트렌즈(4위/5종)는 중립 카피 `AI 추천 제품, 3년 총비용은 얼마나 다를까?`를 씁니다. |
| **공유 텍스트 보강** | `영수증 텍스트 복사` 출력에 `비교 제품`(진짜 1위 vs AI 추천 1위, 전체 제품명) · `비교 기간` · `조건` · `핵심 가정` · `기준일: 2026-12-30 · GenRank 한국 인덱스 2026-12-27 주차` · `순위` · `출처: GenRank.com https://www.genrank.com/ko-kr/c/{key}` · `라이브: https://yongj7.github.io/real-cost-3Y/{cat}/...` · CGM은 의료기기 안내까지 포함합니다. |
| **CGM 기간 기준·의료기기 안내 (버드 #221)** | CGM 페이지 상단 가정 한 줄에 `3년 = 365일 × 3 = 1,095일 연속 사용·올림 계산 기준`을 명시하고, 바로 아래 `#med-note`에 `CGM은 의료기기이므로 가격 순위는 의학적 적합성·성능 순위가 아니며, 의료진 판단을 대신하지 않습니다.`를 넣었습니다(랜딩 CGM 카드에도 같은 안내, CGM 영수증 텍스트 끝에도 포함). |
| **영수증 카드 구조 수정** | 카드 전체를 덮은 `<a>` 안에 출처 링크 `<a>`가 겹쳐(HTML 중첩 앵커) 카드 하단 출처 줄이 카드 밖으로 밀려나던 문제를 `<article class="receipt-card">` + `.rc-hit`(전체 클릭 링크) 구조로 고쳐 카드 3장이 정상 그리드로 표시됩니다. |

### 4차 보강 (2027-01-01 · 3차 재심사 57.4/80 심사평 대응)

| 요구 항목 | 구현 |
| --- | --- |
| **첫 화면 ‘이번 주 바뀐 것’ 요약 카드** | 히어로 대표 차액 바로 아래 `#this-week` 고정 노출(데스크톱 1280×800 첫 화면 안). `#tw-badge`(변동 7건), 이번 주 순위 변동 모델 7개(`삼성 SL-M2030W 19→11 ▲8`, `바로잰 Fit 14→7 ▲7`, `캐논 PIXMA G3910 5→9 ▼4` 등 — `previous_rank`에서 계산), 주간 유지비 역전 여부 한 줄(`3년 유지비 역전은 이번 주에도 그대로 — CGM AI 1위 덱스콤 G7 ₩11,000,000 vs 진짜 1위 케어센스 에어 ₩6,205,000 (+₩4,795,000) · 프린터 AI 1위 브라더 DCP-T730DW ₩299,000 vs 진짜 1위 캐논 PIXMA G3910 ₩189,000 (+₩110,000) · 콘택트렌즈 AI 1위 아큐브 오아시스 1-Day with HydraLuxe ₩2,628,000 vs 진짜 1위 아큐브 비타 ₩564,000 (+₩2,064,000)`). 정적 HTML에 미리 렌더하고 `assets/app.js`의 `RC3.renderThisWeek()`가 최신 데이터로 다시 계산합니다. |
| **‘저장 조건 변동 이력’** | 랜딩 `#saved-history`(표: 기록 시각·주차·조건·진짜 1위·AI 1위·3년 차액·변동) + 상세 사이드바 `#saved-history-mini`. `localStorage` `rc3.savedHistory.v1`에 저장 조건의 스냅샷을 누적합니다(기존 `rc3.saved.v1`·`rc3.lastVisit.v1`·`rc3.checklist.v1` 키와 별개, 하위 호환). 조건 저장 시 첫 스냅샷, 방문할 때 주차·1위·차액이 달라졌으면 새 스냅샷과 `변동 · 진짜 1위 A→B · 차액 +A→+B` 배지·`이번 방문 새 변동` 배지·제목 옆 `방문 시 새 변동 N건` 배지, `지금 스냅샷 기록하기` 수동 기록(`변동 없음 · 수동 기록`). 최대 200건 보관. |
| **스타일·스크립트 분리** | `assets/styles.css`(CSS 3,482줄)와 `assets/app.js`(JS 1,448줄)로 완전히 분리 — 8개 페이지 모두 인라인 `<style>`·`<script>`(코드) 0건, `style` 속성 0건(외부 `<link rel="stylesheet">`·`<script src>`만). 로딩 스켈레톤 숨김도 인라인 `<noscript><style>` 대신 `app.js`가 `<html>`에 붙이는 `js` 클래스와 `styles.css`의 `.load-state`/`.js .load-state:not([hidden])` 규칙으로 처리합니다. CJK 서브셋 폰트·OG·title/desc/og·종이 영수증 디자인 유지. |
| **README 실행법·코드 위치 안내** | 맨 위 빠른 시작 한 줄 + 맨 위 **주간 자동 갱신 바로가기**(`.github/workflows/refresh-data.yml` 실제 GitHub 직링크·실행/오류 확인 위치 표) + 아래 “오류·빈 결과·로딩 처리 코드 위치”·“모바일 반응형 미디어쿼리 위치” 표(실제 파일·줄 번호). |

### 4차+ 보강 3종 (2027-01-01 · 셋톡 `#228~#232` 최소·고효율 합의안)

| 요구 항목 | 구현 |
| --- | --- |
| **1. 프레이밍 — 질문형 문구 + `same_budget_years` 전면 배치** | 랜딩 히어로에 질문형 훅 `「AI 추천 1위, 내 사용량에서도 쌀까?」`(`#hero-q`, `.hero-q`)와 부제 `「같은 기간·같은 가정에서 사용량을 바꿔 본 3년 비용 비교」`(`.deck` 첫 문장)를 넣고, 대표 차액(`+₩4,795,000`) 바로 아래 `#same-budget` 스트립에 **CGM 5.3년 · 프린터 4.7년 · 콘택트렌즈 14.0년**을 큰 글씨로 배치했습니다(`same_budget_years = AI 1위 3년 총비용 ÷ 진짜 1위 3년 총비용 × 3년`, `data/genrank_derived.json` 값 그대로 — 계산식·기준일 2026-12-30·GenRank.com 2026-12-27 주차 한 줄 유지). “AI 세금”·“본전 날짜”·“지난주 달라진 금액” 같은 오해 소지 문구는 쓰지 않으며 `verify.py`가 검사합니다. 데스크톱 1280×800 첫 화면에 `#same-budget`과 `#this-week` 카드가 그대로 들어옵니다(`#this-week` top 769px). |
| **2. 계단식 비용 우위 구간 (`#stairs`, 상세 3개 페이지)** | 검증 데이터·계산 함수(`cgm_calc`·`printer_calc`·`lens_calc`, `assets/app.js`와 같은 식)를 그대로 재사용해 `build.py build_stairs()`가 `data/dominance_stairs.json`을 만들고 표(`.stair-table`) + 우위 구간 맵(`.dom-strip`) + 차액 막대(`.sb-bar`, 인라인 `style` 없이 `sb-w*` 클래스)로 렌더합니다. **프린터**: 월 50/100/150/200/250/300/400/500장 8지점, 잉크 1병·토너 1통 올림 기준과 용량 비례 배분 병기 — 전 구간 우위 변화 없음(캐논 PIXMA G3910 1위, 브라더 DCP-T730DW 4위, 삼성 SL-M2030W 최고가; 올림 차액 +₩61,840~+₩146,000 · 비례 +₩107,551~+₩121,549). **콘택트렌즈**: 주 1~7일, 30매 팩 올림 반영 — 관리액 포함 시 **경계 주 2일**(주 1일 원데이 ₩396,000 < 한달용 ₩564,000, 주 2일 원데이 ₩756,000 > 한달용 ₩564,000; 직선 손익분기 주 1.50일과 구분), 관리액 제외 시 **주 1일부터 한달용 우세**(직선 1.02일이지만 팩 올림으로 앞당겨짐), 동률 없음. **CGM**: 1·2·3년 × 단품/꾸러미 6조건, 센서 개수 올림 — 검토한 범위에서 우위 변화 없음(케어센스 에어 모든 조건 1위, 덱스콤 G7 모든 조건 최고가; 차액 +₩1,575,000~+₩5,515,000), 바로잰 Fit은 센서 가격만 같고 보정용 혈당측정기·혈당검사지 비용이 `null`(별도·미확인)이라 동률 1위로 보지 않음, 결과 바로 아래 CGM 의료기기 안내 표시. |
| **3. 질문형 개별 페이지 3개 + 내부 링크** | `q/cgm-3year-cost/` · `q/printer-volume-cost/` · `q/contacts-days-cost/`를 `build.py` 정적 생성으로 추가(고유 `title`·`description`·`og:*`·`canonical`·JSON-LD, `sitemap.xml` 반영). 첫 화면(데스크톱 1280×800) 스크롤 없이 4요소: ① 질문 H1 ② 조건 칩(`#q-cond`) ③ A vs B 비용·차액·우위 변화(`#q-answer`) ④ 출처·미확인 항목(`#q-src`) — CGM은 ③ 바로 아래 `#q-med-note` 의료기기 안내. 아래에 계단식 표(`#stairs`), 조건별 계산기 링크(`cgm/?y=3&bundle=1`, `contacts/?w=2&y=3&sol=1&b90=0` 등), 상세 영수증·방법론 링크, 관련 질문·카테고리 링크(`.q-rel-grid`). 랜딩 `#questions` 카드 3개와 카테고리 페이지 `#stairs`의 “질문형 페이지” 링크로 연결합니다. |

### 오류·빈 결과·로딩 처리 코드 위치

| 처리 | 동작 | 코드 위치(파일 · 줄) |
| --- | --- | --- |
| 로딩 스켈레톤 | JS가 실행된 경우(`html.js`)에만 표시, 초기화가 끝나면 `hidden` | `assets/styles.css` 2299–2308(`.load-state{display:none}` · `.js .load-state:not([hidden]){display:block}`) · `assets/app.js` 15(`classList.add('js')`), 1396–1439 `boot()`(1405 `hideLoad()`, 1408 표시) · 마크업 `build.py` 2076 `load_state_html()` |
| 데이터 오류 안내 + 다시 시도 | 파싱 실패·데이터 없음·빈 모델이면 `#load-error` 표시(재시도 횟수 안내) + 정적 영수증 유지 | `assets/app.js` 1415·1417·1421(`throw new Error('no data' / 'incomplete landing data' / 'empty models')`), 1428–1435 `catch`, 1438 재시도 버튼 · 마크업 `build.py` 2076–2088 · `assets/styles.css` 2334–2344 `.load-error` |
| 빈 필터 결과 + 초기화 | 모델 이름 필터 결과 0건이면 `#empty-state`와 `필터 초기화` 버튼 표시 | `assets/app.js` 828–854 `wireFilter()`(846–848 빈 결과 판정, 852 초기화 버튼) · 마크업 `build.py` 2068 `empty_state_html()` · `assets/styles.css` 2374 `.empty-state` |
| 잘못된 URL 쿼리 | 지원하지 않는 값이면 기본값으로 되돌리고 안내 박스 | `assets/app.js` 113–118 `RC3.notice()`, 호출 950(CGM)·1069(프린터)·1205(콘택트렌즈) |
| localStorage 차단 | `try/catch` + 메모리 폴백 + `.storage-note` 안내 | `assets/app.js` 65–105(`storageOK` 65, `storeGet` 73, `storeSet` 83, `refreshStorageNotes` 103) · `.storage-note` 요소 `build.py` 1794·1809·2029·2258 |
| 저장 조건 변동 이력 | 방문 시 저장 조건을 다시 계산해 달라졌으면 새 스냅샷 추가, 배지 표시 | `assets/app.js` 582 `histSnapshot()`, 601 `appendHistory()`, 619 `recordHistory()`, 637 `renderHistory()`, 550–551 `renderSaved()`에서 호출 · 마크업 `build.py` 1797 `history_box` |
| 이번 주 바뀐 것 카드 | 정적 HTML 렌더 후 JS가 최신 데이터로 재계산 | `build.py` 1584 `this_week_html` · `assets/app.js` 1212–1269 `RC3.renderThisWeek()`, 호출 1371 |
| 질문형 페이지(`q-*`) 부팅 | `receipt-data`가 없는 질문형 페이지는 `boot()`이 로딩 처리 없이 바로 반환 | `assets/app.js` 1413 `if (page === 'method' \|\| page.indexOf('q-') === 0)` · 페이지 생성 `build.py` 3317 `build_q_cgm()`·3411 `build_q_printer()`·3502 `build_q_contacts()`·3593 `build_questions()` |
| 계단식 비용 우위 구간 | `build_stairs()`가 `data/dominance_stairs.json` 생성, 상세·질문형 페이지에 표·우위 맵·차액 막대 렌더 | `build.py` 787 `build_stairs()` · 965 `write_stairs()` · 989 `_stairs_printer_html()`·1058 `_stairs_contacts_html()`·1133 `_stairs_cgm_html()` · 1198 `stairs_section_html()` · 마크업 삽입 `build.py` 2267 `build_cgm()`·2548 `build_printer()`·2848 `build_contacts()`(각 `</main>` 직전) · `styles.css` `.stair-box`·`.dom-strip`·`.stair-table`·`.sb-w*` |
| 랜딩 프레이밍·질문 카드 | 히어로 질문 훅·부제·`#same-budget` 스트립·`#questions` 카드 3개 | `build.py` 1510 `hero_budget_html` · 1537 `questions_html` · `styles.css` `.hero-q`·`.hero-budget`·`.qs-card` |

### 모바일 반응형 미디어쿼리 위치 (`assets/styles.css`)

| 줄 | 미디어쿼리 | 내용 |
| --- | --- | --- |
| 1691 | `@media (max-width: 960px)` | 영수증 카드 2열, 상세 레이아웃 1열(`.layout`), 사이드 패널 고정 해제, 2단 → 1단 |
| 1713 | `@media (max-width: 760px)` | 모바일 기본: `.wrap` 여백 16px, 영수증 카드 1열(최대 480px), 헤더·표·내비 축소 |
| 1850 | `@media (max-width: 420px)` | 소형 화면 글꼴·브랜드·내비 추가 축소 |
| 2568 | `@media (max-width: 520px)` | 대표 차액 숫자 42~64px, 가정 한 줄 글자 크기 |
| 2581 | `@media (max-width: 860px)` | 빠른 계산 1열, 주간 변동판 1열 |
| 2592 | `@media (max-width: 520px)` | `.quick-box`·`.saved-box`·`.history-box`·`.this-week-box`·`.weekly-box`·`.cta-box` 패딩 축소, 슬라이더·버튼 100% |
| 2883 | `@media (max-width: 860px)` | 4차 보강: 이번 주 카드 1열, 변동 이력 표를 2열 카드형으로(헤더 숨김, `data-label` 표시) |
| 2907·2919 | `prefers-reduced-motion` · `print` | 모션 최소화, 인쇄 시 사이드·헤더 숨김 |
| 3455 | `@media (max-width: 860px)` | 4차+: 질문 카드·계산기 링크·관련 질문 그리드 1열 |
| 3462 | `@media (max-width: 760px)` | 4차+: 히어로 상단 여백 30px, `same_budget` 모델 설명 노출, 조건 칩 줄바꿈 허용, 계단 박스 패딩 축소 |
| 3479 | `@media (max-width: 420px)` | 4차+: 질문형 답 카드(A vs B) 글꼴·패딩 축소 |

### 주요 역전 결과 (기본 조건 · 3년)

| 카테고리 | AI 추천 최상위 모델 | 3년 총비용 | 진짜 유지비 1위 | 3년 총비용 | 차이 |
| --- | --- | --- | --- | --- | --- |
| 연속혈당측정기(CGM) | 덱스콤 G7 (AI #1) | ₩11,000,000 | 케어센스 에어 (AI #3) | ₩6,205,000 | +₩4,795,000 |
| 프린터 — 문서(월 100장) | 브라더 DCP-T730DW (AI #2) | ₩299,000 | 캐논 PIXMA G3910 (AI #9) | ₩189,000 | +₩110,000 |
| 프린터 — 사진(월 20장) | 캐논 SELPHY CP1500 (AI #1) | ₩480,000 | *(단일 모델 · 별도 영수증)* | — | — |
| 콘택트렌즈(매일 착용) | 아큐브 오아시스 1-Day (AI #1) | ₩2,628,000 | 아큐브 비타 (AI #10) | ₩564,000 | +₩2,064,000 |

- 프린터: AI 1위 캐논 SELPHY CP1500은 **포토프린터**라 문서 비교에서 제외하고 사진 시나리오(월 20장)로 별도 영수증을 분리했습니다.
- 콘택트렌즈: **손익분기 주 1.5일** — 주 2일 이상 착용하면 한달용이, 주 1일이면 AI 1위 원데이가 더 저렴합니다.
- CGM: **바로잰 Fit(한독)** 은 보정용 혈당측정기·혈당검사지 비용이 공식 출처로 확인되지 않아(null) 3년 TCO에 넣지 않았고, 화면 곳곳에 `별도·미확인` 배지로 표시합니다(0원 아님).
- CGM 요양비 기준금액(1형 성인 ₩10,000/일 · 19세 미만 ₩11,000/일)은 참고로만 표시하며 3년 TCO(비급여 공식 판매가 기준)에서 차감하지 않았습니다.

---

## 2. 데이터와 출처

- `data/tco_verified_sources.json` — 공식 출처 **50건**(`sources`), 카테고리·모델별 가격/교체 주기/계산값, 요양비 참고, 계산 규칙. 수집·확인일 `2026-12-30`, 통화 KRW, 부가세 포함, 배송비·쿠폰 미반영.
- `data/tco_calc_results.json` — 독립 재계산 검증 결과(`ok: true`, 경고 0건). 
- `data/rank_products-{key}.json` — GenRank API v2 **2026-12-27 주차** 한국 인덱스 카테고리 순위(상위 50위, 이전 주차 순위·점수 포함).
- `data/hist_products-{key}.json` — 최근 10~11주 순위 히스토리(스파크라인용).
- `data/genrank_derived.json` — **GenRank API 응답 파생 기준값**(`build.py build_genrank_derived()`가 생성): 카테고리별 `ai_top`(`rank == 1`), `comparison`(`winner`·`benchmark`·`diff_vs_ai_krw`·`same_budget_years`·`rank_gap`·`score_gap`), `weekly_moves`(`week_delta`=previous_rank−rank, `window_delta`=history 첫 rank−현재 rank).
- `data/categories_ko.json` — `GET /categories?language=ko&limit=1000` 응답(전체 657개 카테고리 목록 스냅샷, `fetch_genrank.py`가 갱신).

대상 카테고리 key:

- `products-health-monitors` — 가정용 건강 측정기기 → 연속혈당측정기(CGM) 4종
- `products-electronics-printers` — 프린터 및 스캐너 → 문서 프린터 5종 + 포토프린터 1종
- `products-health-contacts` — 콘택트렌즈 → 5종

GenRank 페이지 링크:

- 한국 인덱스: <https://www.genrank.com/ko-kr>
- 카테고리: `https://www.genrank.com/ko-kr/c/products-health-monitors` · `https://www.genrank.com/ko-kr/c/products-electronics-printers` · `https://www.genrank.com/ko-kr/c/products-health-contacts`

### 사용한 GenRank API v2 경로 (실제 호출 코드: `fetch_genrank.py`)

Base URL: `https://www.genrank.com/api/v2` · 인증: `Authorization: Bearer $GENRANK_API_KEY` (키는 **저장소 밖** 금고/환경변수·GitHub Repository secret에만 보관)

| 용도 | 경로 |
| --- | --- |
| 카테고리 목록 갱신 | `GET /categories?language=ko&limit=1000` |
| 카테고리 순위 갱신 | `GET /categories/{key}/rankings?language=ko` |
| 최근 10~11주 순위 히스토리 | `GET /categories/{key}/history?language=ko&weeks=11&top=15` |

`fetch_genrank.py`가 위 3개 경로를 `urllib.request`로 실제 호출해 `data/categories_ko.json`·`data/rank_products-{key}.json`·`data/hist_products-{key}.json`을 원자적으로 다시 씁니다. HTTP 오류·빈 응답·형식 오류가 나면 그 파일의 기존 스냅샷을 그대로 두고 실패를 알립니다(종료코드 1). API 키는 어떤 로그·파일·오류 메시지에도 쓰지 않습니다.

```bash
# 로컬에서 갱신 + 빌드 (키 값은 환경변수에서만 읽고, 어떤 파일에도 쓰지 않습니다)
GENRANK_API_KEY=... python3 build.py --refresh   # 내부에서 fetch_genrank.py 실행 → 정적 빌드
python3 verify.py                               # 독립 재계산 검증
```

### 주간 자동 갱신 (`.github/workflows/refresh-data.yml` · 활성화됨)

- `.github/workflows/refresh-data.yml`(커밋 `3a28d1f`)이 **매주 월요일 06:00 KST**(일요일 21:00 UTC — GenRank 한국 인덱스 주간 측정 직후)에 `python3 build.py --refresh` → `python3 verify.py` → 비밀값 누출 검사 → 바뀐 `data/`·HTML을 `main`과 `gh-pages`에 자동 커밋·푸시합니다. `ci/refresh-data.yml`은 같은 내용의 템플릿입니다.
- **활성화·실행 확인(2026-12-30)**: Repository secret `GENRANK_API_KEY` 등록 후 Actions 탭에서 수동 실행한 **run #52680644949**(`GenRank 주간 순위 갱신`, 04:39:46–04:40:05 UTC)의 모든 단계가 **success**: `build.py --refresh` — API v2로 7개 파일 갱신(카테고리 657개, 3개 카테고리 rankings 50위·history 11/11/10주), `verify.py` — **오류 0건 / 경고 0건**, 비밀값 누출 0건, 커밋 `ffa20da`를 `main`·`gh-pages`에 푸시. 이 커밋에는 갱신된 `data/` 6개 파일이 포함됐고, 다음 정기 실행은 2027-01-04 06:00 KST입니다.
- `build.py`는 최신 주차(`week_start`)를 `data/rank_*.json`에서 읽어 화면 문구에 반영하고, 모델의 GenRank 순위·점수도 최신 순위 파일에서 다시 읽습니다.
- 수동 실행: GitHub Actions 탭 → `GenRank 주간 순위 갱신` → `Run workflow`(`workflow_dispatch`).

> 주의: 이 저장소의 HTML/JS/JSON/빌드 스크립트 어디에도 API 키는 포함되어 있지 않습니다. `build.py`는 빌드 마지막에 키 접두사 패턴과 (설정된 경우) 환경변수 키 값이 저장소 파일에 있는지 자동 검사합니다. 브라우저 런타임에는 API 키가 없어 사이트가 직접 외부 API를 호출하지 않고, 서버 측에서 API v2 응답을 받아 저장한 `data/` 스냅샷을 사용합니다.

---

## 3. 로컬 실행 · 빌드 · 검증

```bash
# 1) 빌드 (정적 HTML·sitemap·robots·폰트 서브셋 생성, 비밀값 검사 포함)
python3 build.py

# 1-b) GenRank API v2 갱신 + 빌드 (환경변수 GENRANK_API_KEY 필요)
#      내부에서 fetch_genrank.py가 API v2를 호출해 data/ 스냅샷을 갱신한 뒤 빌드합니다.
python3 build.py --refresh

# 2) OG 이미지(1200×630) 재생성 — Pillow + Noto CJK KR 필요
python3 make_og.py

# 3) 독립 재계산 검증 (오류 0·경고 0 확인)
python3 verify.py

# 4) 로컬 미리보기
python3 -m http.server 8000
# → http://localhost:8000/
```

- `fetch_genrank.py`: GenRank.com API v2를 `urllib.request`로 호출(`Authorization: Bearer $GENRANK_API_KEY`)해 `data/categories_ko.json`·`data/rank_products-*.json`·`data/hist_products-*.json`을 갱신합니다. 키가 없으면 명확한 오류로 종료(코드 2), HTTP 오류·빈 응답·형식 오류면 기존 스냅샷 보존 + 오류 안내(코드 1).
- `build.py`: `data/`의 JSON만 읽어 `index.html`, `cgm/index.html`, `printer/index.html`, `contacts/index.html`, `method/index.html`, `q/{cgm-3year-cost,printer-volume-cost,contacts-days-cost}/index.html`, `sitemap.xml`, `robots.txt`, `.nojekyll`을 생성하고, 쓴 글자만 모아 `assets/fonts/*.woff2`(Noto Serif/Sans/Mono CJK KR, OFL)를 서브셋합니다. `--refresh`를 주면 `fetch_genrank.py`를 먼저 실행합니다(실패하면 기존 스냅샷으로 빌드하고 종료코드 1).
- `ci/refresh-data.yml`: `.github/workflows/refresh-data.yml`(활성화됨, 커밋 `3a28d1f`)과 같은 내용의 템플릿 — 매주 월요일 06:00 KST(일 21:00 UTC): `python3 build.py --refresh` → `verify.py` → 비밀값 누출 검사 → 변경 시 `main`·`gh-pages` 커밋·푸시. 2026-12-30 수동 실행 run #52680644949에서 전 단계 success(커밋 `ffa20da`).
- `verify.py`: `data/tco_verified_sources.json`을 독립적으로 다시 계산해 저장된 calc 값·`tco_calc_results.json`(20행)·순위표 4개·GenRank 순위 파일(id·name·slug·score)·**파생 기준값 `data/genrank_derived.json`(ai_top·diff_vs_ai_krw·same_budget_years·weekly_moves)**·**계단식 우위 구간 `data/dominance_stairs.json`(프린터 8지점·콘택트렌즈 7지점·CGM 6조건, 경계 주2일·동률 없음·미확인 동률 구분)**·질문형 페이지 3개(질문 H1·canonical·sitemap·첫 화면 4요소·의료기기 안내 위치·내부 링크)·금지 문구·README 워크플로 직링크·정적 HTML 인라인 style 0건·출처 50건의 URL·확인일·근거를 대조합니다.
- 폰트 폴더가 다른 환경에서는 `RC_FONT_DIR=/path/to/fonts python3 build.py` (Serif/Sans/Mono CJK KR `.ttf` 3종과 `OFL.txt` 포함)로 지정하세요. 폰트가 없으면 서브셋을 건너뛰고 시스템 폰트로 폴백합니다.
- `_qa/qa_check.py`: 로컬 HTTP 서버를 띄워 Playwright(Chromium headless)로 390×844·1280×800 스크린샷과 상호작용을 검증합니다(**380개 체크** — 기존 171개 + 3차 보강 42개 + 4차 다듬기 34개 + 4차 보강 18개 + 4차+ 3종 보강 115개: 질문형 페이지 3개 기본 검사·인라인 style 0·질문형 프레이밍·same_budget·계단식 우위 구간 수치·질문형 페이지 첫 화면 4요소·모바일 가로 넘침). 실행에는 `playwright` 패키지와 Chromium이 필요합니다.

```bash
python3 _qa/qa_check.py     # 결과: 380/380 통과, 실패 0
```

### 검증 요약 (2027-01-01 · 4차+ 3종 보강 반영)

- `verify.py`: **오류 0건 / 경고 0건** — 계산값 20개 재계산, 순위표 4개, 출처 50건, 파생 기준값(ai_top·비교 차액·주간 변동 week_delta·window_delta), 계단식 우위 구간(프린터·콘택트렌즈·CGM 독립 재계산), 질문형 페이지 3개·프레이밍·링크·README 직링크·인라인 style 0건 대조
- `_qa/qa_check.py`: **380개 체크 전부 통과** — 콘솔 오류 0, 실패 요청 0, 가로 넘침 0
  - 4차+ 보강: 랜딩 질문형 훅·부제·`#same-budget`(5.3년·4.7년·14.0년·계산식 한 줄·첫 화면 안)·금지 문구 없음·`#questions` 카드 3개, 상세 3개 `#stairs`(프린터 8지점 올림 값·비례 병기·SL-M2030W ₩590,900 일치, 콘택트렌즈 주1일 ₩396,000 vs ₩564,000 / 주2일 ₩756,000 vs ₩564,000 경계·동률 없음, CGM 6조건 우위 변화 없음·결과 바로 아래 의료기기 안내·바로잰 Fit 동률 주의), 질문형 페이지 3개 첫 화면 4요소(1280×800 안)·차액·same_budget·우위 변화·출처/미확인·계산기 링크·관련 링크·콘솔 오류 0, 모바일 7개 페이지 가로 넘침 0, 전 페이지 인라인 style·script 코드 0
  - 4차 보강: 첫 화면 `#this-week` 카드(첫 화면 안 노출·변동 7건·삼성 SL-M2030W 19→11 ▲8·바로잰 Fit 14→7 ▲7·캐논 PIXMA G3910 5→9 ▼4·역전 여부 한 줄), `#saved-history` 빈 상태 → 이전 주차 스냅샷 심고 재방문 시 새 스냅샷 누적·`방문 시 새 변동 1건` 배지·변동 사유·`이번 방문 새 변동`·수동 기록(`변동 없음 · 수동 기록`)·상세 사이드 미니 이력·콘택트렌즈 저장 시 첫 기록, 8개 페이지 인라인 `<style>`/`<script>` 코드 0건·`style` 속성 0건·외부 `styles.css`/`app.js`만 사용, JS 꺼짐 시 스켈레톤 숨김·정적 영수증 유지, 모바일 가로 넘침 0
  - 4차: 대표 차액 `+₩4,795,000`(≥70px)·꾸러미 `+₩5,515,000`, 카드 3장·가정 한 줄 3개, ‘꼴찌’ 훅 CGM 전용(프린터·콘택트렌즈 중립), CGM 가정 한 줄(1,095일 연속 사용·올림 계산 기준)·의료기기 안내·기간 변경 시 갱신, 영수증 텍스트(비교 제품·비교 기간·핵심 가정·기준일·GenRank.com 링크·라이브 URL·CGM 한정 훅·의료기기 안내), 모바일 4개 페이지 가로 넘침 없음
  - CGM·프린터·콘택트렌즈 슬라이더·프리셋·토글 조작 시 TCO·순위·계산식·판정 문구가 실제로 재계산되는지
  - 바로잰 Fit의 `별도·미확인` 배지가 모든 상태에서 유지되는지
  - `영수증 공유하기` → URL 쿼리 반영·클립보드 복사·재방문 시 상태 복원
  - 잘못된 쿼리(`?y=9`, `?m=999` 등) → 안내 박스 + 기본값 폴백
  - 인라인 JSON을 깨뜨린 응답 → `#load-error` 오류 안내 + **다시 시도**(재시도 횟수 안내) + 정적 영수증 폴백 유지(콘솔 오류 0)
  - **첫 화면 빠른 계산**: 기본값(3년·월 300장·주 2일), 조건 칩 클릭 즉시 재계산·링크 쿼리, 슬라이더 즉시 계산
  - **저장·재방문**: 이 조건 저장하기/내 비교 목록 저장 → 저장된 비교 3개·미리보기·지난 방문 대비 “변동 없음”, 재방문 시 같은 주차 안내, 새 주차면 변동 목록, 삭제
  - **주간 변동**: 랜딩 카드 3장·변동판 3개 카테고리·상세 스트립(바로잰 Fit 14→7 ▲7)·모델 행 배지 4개
  - **실행 CTA**: 공식 판매가 링크(검증 출처 도메인)·꾸러미/AI 1위 링크, 영수증 텍스트 복사(“복사됨!” + 클립보드 내용), 현재 조건 링크 공유, 체크리스트 저장·복원, 조건 변경 시 CTA 즉시 갱신(콘택트렌즈 주 1일 → 아큐브 오아시스, 프린터 300장 → ₩225,477)
  - **방어**: 모델 이름 필터 → 1개 / 빈 결과시 초기화 버튼·복원, `localStorage` 차단 환경 안내·계산 정상, 로딩 스켈레톤 표시·숨김
  - 8개 페이지 title 고유, meta description·canonical·OG·twitter 카드·JSON-LD, 내부 링크·OG 파일 존재
- `build.py`: 비밀값 검사 **누출 0건**
- `fetch_genrank.py` 실제 호출 검증(2026-12-30 12:45 KST): GenRank API v2로 7개 파일 갱신 성공 — `categories` 657개, 3개 카테고리 `rankings`(50위)·`history`(11/11/10주) 갱신, 기존 상위 15위 순위·점수 동일 확인, `verify.py` 오류 0·경고 0
- 스크린샷·QA 결과: `_qa/` (아래 목록)

`_qa/` 파일:

- 기본 화면: `{index,cgm,printer,contacts,method,q-cgm,q-printer,q-contacts}-{mobile-390x844,desktop-1280x800}.png`, `*-full.png`
- 조작 상태: `state-cgm-desktop-bundle.png`, `state-cgm-desktop-invalid-param.png`, `state-cgm-desktop-data-fallback.png`, `state-cgm-desktop-details-open.png`, `state-cgm-mobile-bundle.png`, `state-printer-desktop-300p.png`, `state-printer-mobile-conservative.png`, `state-contacts-desktop-day2.png`, `state-contacts-desktop-90p.png`, `state-contacts-mobile-day1.png`, `state-home-desktop-saved.png`, `state-cgm-desktop-cta.png`, `state-cgm-desktop-empty-filter.png`, `state-cgm-desktop-loading.png`, `v3-*.png`(3차 보강 요소별 캡처), `v4-index-{desktop,mobile}-top.png` · `v4-receipts-desktop.png` · `v4-{cgm,printer,contacts}-desktop-top.png` · `v4-cgm-mobile-top.png`(4차 다듬기 캡처)
- 스크립트·요약: `qa_check.py`, `REPORT.md`, `qa_output.txt`
- 4차+ 보강 캡처: `v6-index-desktop-top.png` · `v6-index-mobile-top.png` · `v6-index-questions.png` · `v6-index-budget-mobile.png` · `v6-{cgm,printer,contacts}-stairs.png` · `v6-q-{cgm,printer,contacts}-desktop.png` · `v6-q-contacts-mobile.png`

---

## 4. 디자인 원칙

- **종이 영수증 / 청구서 컨셉**: 미색 열전사 용지(`#FAF8F2`·`#F4EFE3`), 진한 먹색 잉크(`#1C1B18`), 빨간 도장·강조(`#B42318`), 위아래 톱니 절취선, 점선 구분선, tabular-nums 모노스페이스 숫자, 바코드, 에디토리얼 세리프 제목.
- 금지 요소(보라·파랑 그라데이션, 이모지 아이콘, 색 띠 카드, 유리 상자, 흔한 AI 대시보드/카드 격자)를 쓰지 않았습니다.
- AI 서비스별 추천 비교·챗봇·검색창 없음. 추적 스크립트·쿠키·외부 광고 없음(외부 요청은 앱 내부 CSS/JS/폰트뿐).
- 접근성: 건너뛰기 링크, 의미 있는 제목 구조, `<label>` 연결, 키보드 포커스 링, 44px 이상 터치 영역, `aria-live` 판정 문구, 본문 대비 4.5:1 이상.

---

## 5. AI 도구 사용 범위 (투명 기재)

- **데이터 수집**: GenRank API v2는 `fetch_genrank.py`가 서버 측(로컬 빌드·GitHub Actions)에서 `urllib.request`로 호출하고(키는 저장소 밖 금고·Repository secret 보관), 응답 스냅샷만 `data/`에 저장했습니다. 가격·교체 주기·출력매수는 2026-12-30에 공식 판매처·제조사 페이지를 직접 열어 기록했으며, AI가 가격을 추정해 넣은 값은 없습니다.
- **제작**: 정적 생성 스크립트(`build.py`), 인터랙티브 스크립트(`assets/app.js`), 스타일(`assets/styles.css`), 문구 초안은 AI 어시스턴트의 도움으로 작성했습니다. 화면의 모든 숫자는 `data/`의 JSON에서만 생성됩니다.
- **검증**: 별도 재계산 스크립트(`verify.py`)와 헤드리스 브라우저 QA(`_qa/qa_check.py`)로 숫자·동작을 대조했습니다.

---

## 6. 한계와 면책

- **GenRank.com 순위는 AI 서비스가 추천·언급한 정도를 집계한 지수이며 제품의 품질·판매량·안전성 순위가 아닙니다.**
- 가격은 2026-12-30 확인 시점의 공개 판매가이며 변동될 수 있습니다. 배송비·쿠폰·카드 할인·이벤트 증정은 반영하지 않았습니다.
- 3년 총비용은 명시된 가정(사용 기간·월 출력량·주 착용일수·관리액 포함 여부·꾸러미 적용 등) 아래의 계산값입니다.
- 확인하지 못한 비용은 0원으로 처리하지 않고 `별도·미확인`으로 표시했습니다. 전체 목록은 `/method/`의 “미확인·제외 항목” 표에 있습니다.
  - 대표 사례: 바로잰 Fit 보정용 혈당측정기·검사지(미확인, null), 요양비 지급률(미반영), 프린터 자동 노즐 청소 잉크(제외), 캐논 G3910 동봉 잉크 정량 여부(보수적 대안 병기), 콘택트렌즈 관리액 1병=1개월(계산 가정, 제조사 문구 미확인), 프린터·콘택트렌즈 일부 가격의 판매점 기준 등.
- 의료기기·의약품 관련 내용은 정보 제공 목적이며 의사·약사·안경사 등 전문가의 진단·처방을 대신하지 않습니다.
- 이 사이트는 GenRank.com과 별개로 제작된 공모전 출품작이며 GenRank.com의 공식 입장이 아닙니다. GenRank.com 데이터 인용 시 “출처: GenRank.com”을 표기합니다.

---

## 7. English summary

**“Three Years After You Pick: The Real Cost-of-Ownership No.1”** is a static web app entry for the GenRank.com Developer Contest 2027. It takes GenRank.com's Korean AI-recommendation rankings (week of 2026-12-27, methodology v7.3) and cross-checks them against 50 official prices, replacement cycles and consumable costs verified on 2026-12-30. The result is a set of thermal-paper-style “receipts” that show where the AI's No.1 flips once three-year total cost of ownership (TCO) is counted:

- **CGM (continuous glucose monitors):** Dexcom G7 (AI #1) — ₩11,000,000 vs. CareSens Air (AI #3) — ₩6,205,000.
- **Printers (100 pages/month, documents):** Brother DCP-T730DW (AI #2) — ₩299,000 vs. Canon PIXMA G3910 (AI #9) — ₩189,000. Canon SELPHY CP1500 (AI #1) is a photo printer and is shown separately (20 photos/month — ₩480,000).
- **Contact lenses (daily wear):** ACUVUE OASYS 1-Day (AI #1) — ₩2,628,000 vs. ACUVUE Vita monthly (AI #10) — ₩564,000. Break-even: ≥ 2 days/week; crossover at 1.5 days/week.

Pages (`index.html`, `cgm/`, `printer/`, `contacts/`, `method/`) are pre-rendered with `build.py`; all core tables, numbers and source links are present in the initial HTML without JavaScript. Interactive sliders/toggles recompute TCO client-side from an inline JSON snapshot. Unverified costs are never entered as zero — they are marked “별도·미확인 (separate / unverified)” — e.g. the calibration meter and test strips for Barozen Fit. Every page cites “출처: GenRank.com (한국 인덱스 · 2026-12-27 주차)” at the top and bottom. GenRank API v2 is called by `fetch_genrank.py` (`urllib.request`, `Authorization: Bearer $GENRANK_API_KEY` from the environment / GitHub secret); `python3 build.py --refresh` re-fetches the snapshots and rebuilds; `ci/refresh-data.yml` is the GitHub Actions workflow template (copy it to `.github/workflows/refresh-data.yml` to run every Monday 06:00 KST). No API key is contained in this repository; the API key prefix and value are scanned by `build.py` on every build.

**3rd-round additions (2026-12-30):** a first-screen quick calculator on `/` (preset chips + sliders compute the true-cost No.1, the gap vs. the AI No.1 and deep-link to that exact condition), saved comparisons in `localStorage` (“저장한 내 조건으로 바로 보기”, change-since-last-visit status), weekly movement badges derived from the API's `previous_rank` and `history` (weekly change panel, per-card line, per-model badges), action CTAs right below each result (re-check official price/consumables, copy receipt text, share current-condition link, 30-second pre-purchase checklist persisted locally), loading skeleton / error retry / empty-filter reset / storage-blocked notices, and API-derived baselines in `data/genrank_derived.json` (AI No.1 selected by `rank == 1`, same-budget gap vs. AI No.1, weekly deltas) verified by `verify.py`.

**4th-round micro-polish (2026-12-30 · Muse #217 · Bird #218/#221):** every category now shows a one-line assumption strip on its receipt card and at the top of its detail page (`기준일 2026-12-30 · key assumption · official source links`), the homepage hero highlights the largest gap (`+₩4,795,000`; `+₩5,515,000` with the 6-pack bundle) as a single large figure, the “AI’s No.1 ends up last (most expensive) after 3 years” hook is generated by `hook_text(ai_pos, n_rows)` only when the AI No.1 is actually the TCO worst (today only CGM, 4 of 4 — printers and lenses use the neutral line “AI 추천 제품, 3년 총비용은 얼마나 다를까?”), the copied receipt text now carries compared products, comparison period, key assumptions, base date, GenRank.com source URL and the live URL, and the CGM page states `3년 = 365일 × 3 = 1,095일 연속 사용·올림 계산 기준` plus a medical-device notice (“CGM은 의료기기이므로 가격 순위는 의학적 적합성·성능 순위가 아니며, 의료진 판단을 대신하지 않습니다.”). The weekly refresh workflow is live at `.github/workflows/refresh-data.yml` with the `GENRANK_API_KEY` repository secret; manual run #52680644949 (2026-12-30 04:39 UTC) finished with every step succeeded and pushed commit `ffa20da` to `main` and `gh-pages`.

Reproduce: `python3 build.py && python3 verify.py` (or `python3 build.py --refresh` with `GENRANK_API_KEY` set to re-fetch from GenRank API v2 first), then `python3 -m http.server 8000`. QA screenshots and automated browser checks live in `_qa/`.

**4th-round reinforcement (2027-01-01):** a fixed “이번 주 바뀐 것” (what changed this week) card at the top of the first screen lists the seven GenRank rank movers of the week (`삼성 SL-M2030W 19→11 ▲8`, `바로잰 Fit 14→7 ▲7`, `캐논 PIXMA G3910 5→9 ▼4`, …) plus a one-line TCO-reversal status; a new “저장 조건 변동 이력” (saved-condition change history) view on `/` and in each detail sidebar records date, week, true No.1, AI No.1 and the 3-year gap for every saved condition on each visit (and on manual request) in `localStorage` key `rc3.savedHistory.v1`, flagging new changes with badges (`방문 시 새 변동`). CSS and JS are fully separated into `assets/styles.css` and `assets/app.js` (zero inline `<style>`/`<script>` code and zero `style` attributes across all five pages; the loading skeleton is hidden by CSS via an `html.js` class instead of `<noscript><style>`), and the README now includes a one-line local run (`python3 -m http.server 8000`), a table of error/empty/loading handling locations and a table of mobile media-query locations in `styles.css` with real line numbers. Playwright QA: 265 checks, 0 failures.

**4th+ reinforcement — 3 additions (2027-01-01):** (1) question-style framing on the first screen (`「AI 추천 1위, 내 사용량에서도 쌀까?」`, subtitle `「같은 기간·같은 가정에서 사용량을 바꿔 본 3년 비용 비교」`) and a prominent `same_budget_years` strip right below the headline gap (CGM **5.3 years** · printer **4.7 years** · contacts **14.0 years**, with the formula and base-date line); (2) a **staircase cost-dominance section** (`#stairs`) on the three detail pages, computed with the same `cgm_calc`/`printer_calc`/`lens_calc` functions into `data/dominance_stairs.json` — printer 8 volume points (50–500 pages/month, whole-bottle/cartridge ceiling plus proportional figures; no dominance change, G3910 stays cheapest, SL-M2030W most expensive), contacts wear-days 1–7 with 30-lens pack ceiling (boundary **2 days/week** with solution: day 1 one-day ₩396,000 < monthly ₩564,000, day 2 one-day ₩756,000 > ₩564,000; boundary moves to day 1 without solution; no ties), CGM 1–3 years × single/bundle 6 conditions with sensor ceiling (no dominance change; Barozen Fit sensor-only tie is flagged `null` unverified calibration cost, not a tie) with the medical-device notice directly under the result; (3) **three question pages** (`q/cgm-3year-cost/`, `q/printer-volume-cost/`, `q/contacts-days-cost/`) with own title/description/OG/canonical/sitemap, first-screen four elements (question H1, condition chips, A-vs-B costs/gap/dominance change, sources & unverified items), staircase table, calculator deep links and related-question links — linked from the landing `#questions` cards and each category `#stairs`. `verify.py` now independently recomputes the staircase data/screens and checks the pages; Playwright QA: 380 checks, 0 failures.

---

## 8. 디렉터리

```text
real-cost-3y/
├── index.html            # 메인 랜딩 (하이라이트 영수증 3장 + 카테고리 진입 + 방법론 요약)
├── cgm/index.html        # 연속혈당측정기(CGM) 3년 영수증
├── printer/index.html    # 프린터 3년 영수증 (+ SELPHY 사진 별도 영수증)
├── contacts/index.html   # 콘택트렌즈 3년 영수증
├── method/index.html     # 계산식·출처 50건·한계·면책·AI 도구 사용 범위
├── q/cgm-3year-cost/index.html     # 질문형 페이지 — CGM 3년 비용
├── q/printer-volume-cost/index.html # 질문형 페이지 — 프린터 월 출력량별 유지비
├── q/contacts-days-cost/index.html  # 질문형 페이지 — 콘택트렌즈 주 착용일 경계
├── build.py              # 정적 생성 스크립트 (데이터 → HTML·sitemap·폰트 서브셋·비밀값 검사, --refresh)
├── fetch_genrank.py      # GenRank API v2 호출로 data/ 스냅샷 갱신 (키는 환경변수 GENRANK_API_KEY)
├── verify.py             # 독립 재계산 검증 스크립트
├── make_og.py            # OG 이미지(1200×630) 생성 (Pillow + Noto CJK KR)
├── .github/workflows/refresh-data.yml  # GitHub Actions 주간 자동 갱신 (활성화됨 · 매주 월요일 06:00 KST)
├── ci/refresh-data.yml   # 같은 내용의 템플릿
├── assets/
│   ├── styles.css, app.js, favicon.svg   # 스타일·스크립트 분리 (인라인 <style>/<script> 코드 0건)
│   ├── og-image.png, og-cgm.png, og-printer.png, og-contacts.png
│   └── fonts/noto-{serif,sans,mono}-sub.woff2, OFL.txt
├── data/                 # API 키 없는 정적 JSON 스냅샷
│   ├── tco_verified_sources.json   # 공식 출처 50건 + 가격·주기·계산 규칙 (2026-12-30)
│   ├── tco_calc_results.json       # 독립 재계산 검증 결과
│   ├── rank_products-*.json        # GenRank 2026-12-27 주차 카테고리 순위 (상위 50위)
│   ├── hist_products-*.json        # 최근 10~11주 히스토리
│   ├── genrank_derived.json        # API 응답 파생 기준값 (ai_top · comparison · weekly_moves)
│   ├── dominance_stairs.json       # 계단식 비용 우위 구간 (프린터 8지점 · 콘택트렌즈 7지점 · CGM 6조건)
│   └── categories_ko.json          # GenRank /categories?language=ko&limit=1000 응답
├── sitemap.xml, robots.txt, .nojekyll
└── _qa/                  # QA 스크린샷(390×844 · 1280×800 · 조작 상태), qa_check.py, REPORT.md
```
