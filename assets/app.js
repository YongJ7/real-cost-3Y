/* ==========================================================================
   고른 뒤 3년: 진짜 유지비 1위 — 인터랙티브 영수증 스크립트
   모든 페이지는 JS 없이도 기본 조건 영수증(정적 HTML)이 그대로 보입니다.
   JS는 조건(기간·출력량·착용일수·토글)에 따라 숫자와 순위를 다시 계산하고,
   ① 첫 화면 빠른 계산(랜딩) ② 내 조건 저장·다시 보기(localStorage)
   ③ 이번 주 GenRank 순위 변동(rank·previous_rank·history 응답에서 계산)
   ④ 결과 후 실행 CTA(공식 판매가 재확인·영수증 텍스트 복사·조건 링크·체크리스트)
   ⑤ 로딩 스켈레톤·오류 재시도·빈 필터 결과·localStorage 차단 안내를 담당합니다.
   모든 순위·AI 1위는 GenRank API 응답(rank == 1)에서 선정하며 하드코딩하지 않습니다.
   ========================================================================== */
(function () {
  'use strict';

  /* JS가 실행된다는 표시 — 로딩 스켈레톤은 이 클래스가 있을 때만 보인다(JS 꺼짐이면 CSS만으로 숨김) */
  document.documentElement.classList.add('js');

  var RC3 = {};
  var SAVED_KEY = 'rc3.saved.v1';
  var HISTORY_KEY = 'rc3.savedHistory.v1';
  var CHECK_KEY = 'rc3.checklist.v1';
  var VISIT_KEY = 'rc3.lastVisit.v1';
  var CAT_LABEL = { cgm: 'CGM', printer: '프린터', contacts: '콘택트렌즈' };

  /* ---------- 숫자 서식 ---------- */
  RC3.fmt = function (n) {
    var r = Math.round(Number(n));
    if (!isFinite(r)) return '0';
    var neg = r < 0;
    r = Math.abs(r);
    return (neg ? '-' : '') + String(r).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  };
  RC3.dec = function (x, d) {
    var v = Number(x);
    if (!isFinite(v)) return '0';
    var fixed = v.toFixed(d);
    var parts = fixed.split('.');
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return parts.join('.');
  };
  RC3.trimNum = function (x) {
    var v = Math.round(Number(x) * 10) / 10;
    if (Math.abs(v - Math.round(v)) < 1e-9) return RC3.fmt(v);
    return RC3.dec(v, 1);
  };
  RC3.krw = function (n) { return '\u20A9' + RC3.fmt(n); };
  RC3.wtext = function (x) {
    var v = Math.round(Number(x) * 100) / 100;
    if (Math.abs(v - Math.round(v)) < 1e-9) return String(Math.round(v));
    return String(v);
  };
  RC3.krwText = function (s) { return '\u20A9' + s; };
  RC3.fmtDate = function (iso) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso || '');
    function p(n) { return n < 10 ? '0' + n : '' + n; }
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  };
  function escHtml(s) {
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function escAttr(s) { return escHtml(s).replace(/'/g, '&#39;'); }

  /* ---------- 저장소 (localStorage 차단 환경에서는 메모리 폴백 + 안내) ---------- */
  var memStore = {};
  RC3.storageOK = (function () {
    try {
      var k = '__rc3_probe__';
      window.localStorage.setItem(k, '1');
      window.localStorage.removeItem(k);
      return true;
    } catch (e) { return false; }
  })();
  RC3.storeGet = function (key, fallback) {
    if (RC3.storageOK) {
      try {
        var v = window.localStorage.getItem(key);
        if (v !== null && v !== undefined) return JSON.parse(v);
        return fallback;
      } catch (e) { return fallback; }
    }
    return Object.prototype.hasOwnProperty.call(memStore, key) ? memStore[key] : fallback;
  };
  RC3.storeSet = function (key, value) {
    if (RC3.storageOK) {
      try {
        window.localStorage.setItem(key, JSON.stringify(value));
        return true;
      } catch (e) {
        RC3.storageOK = false;
      }
    }
    memStore[key] = value;
    RC3.refreshStorageNotes();
    return false;
  };
  RC3.storeRemove = function (key) {
    if (RC3.storageOK) {
      try { window.localStorage.removeItem(key); return true; } catch (e) { RC3.storageOK = false; }
    }
    delete memStore[key];
    return false;
  };
  RC3.refreshStorageNotes = function () {
    RC3.qsa('.storage-note').forEach(function (el) { el.hidden = RC3.storageOK; });
  };

  /* ---------- 데이터 · 안내 박스 ---------- */
  RC3.readData = function () {
    var el = document.getElementById('receipt-data');
    if (!el) throw new Error('no receipt-data');
    return JSON.parse(el.textContent);
  };
  RC3.notice = function (msg) {
    var box = document.getElementById('js-notice');
    var txt = document.getElementById('js-notice-text');
    if (!box || !txt) return;
    txt.textContent = msg;
    box.hidden = false;
  };
  RC3.toast = function (msg) {
    var m = document.getElementById('share-msg');
    if (m) m.textContent = msg;
  };
  RC3.copy = function (text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      try {
        var ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.top = '-1000px';
        document.body.appendChild(ta);
        ta.select();
        var ok = document.execCommand('copy');
        document.body.removeChild(ta);
        if (ok) resolve(); else reject(new Error('copy failed'));
      } catch (e) { reject(e); }
    });
  };
  RC3.syncUrl = function (query) {
    var url = location.pathname + (query ? '?' + query : '');
    try { history.replaceState(null, '', url); } catch (e) { /* noop */ }
  };
  RC3.wireShare = function (getQuery) {
    var btn = document.getElementById('share-btn');
    if (!btn) return;
    btn.addEventListener('click', function () {
      var q = getQuery();
      RC3.syncUrl(q);
      var url = location.href.split('#')[0];
      RC3.copy(url).then(function () {
        RC3.toast('영수증 링크를 복사했습니다 — ' + url);
      }).catch(function () {
        RC3.toast('주소창의 링크를 복사해 주세요 — ' + url);
      });
    });
  };
  RC3.grLink = function (url, catLabel) {
    if (!url) return '';
    return '<a class="gr-link gr-mini" href="' + escAttr(url) + '" target="_blank" rel="noopener noreferrer" '
      + 'aria-label="GenRank.com ' + escAttr(catLabel || '') + ' 순위 페이지 새 창에서 열기">GenRank.com'
      + '<span class="gr-arrow" aria-hidden="true"> \u2197</span></a>';
  };
  RC3.qs = function (sel, root) { return (root || document).querySelector(sel); };
  RC3.qsa = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  RC3.setRank = function (item, pos) {
    var rankEl = RC3.qs('[data-role="rank"]', item);
    if (rankEl) rankEl.textContent = String(pos + 1);
    var stamp = RC3.qs('[data-role="stamp"]', item);
    if (stamp) stamp.hidden = pos !== 0;
    item.classList.toggle('li-first', pos === 0);
  };
  RC3.set = function (item, role, text) {
    var el = RC3.qs('[data-role="' + role + '"]', item);
    if (el) el.textContent = text;
  };

  /* ---------- 쿼리 파싱 ---------- */
  function parseQuery(q) {
    var out = {};
    String(q || '').split('&').forEach(function (kv) {
      if (!kv) return;
      var p = kv.split('=');
      out[decodeURIComponent(p[0])] = p.length > 1 ? decodeURIComponent(p[1]) : '1';
    });
    return out;
  }

  /* ==========================================================================
     계산 (build.py와 같은 식)
     ========================================================================== */
  function cgmBestBulk(m) {
    if (!m.bulk || !m.bulk.length) return null;
    return m.bulk.reduce(function (a, b) {
      if (b.unit < a.unit) return b;
      if (b.unit === a.unit && b.packSize > a.packSize) return b;
      return a;
    });
  }
  function cgmCalc(m, years, bundle) {
    var days = years * 365;
    var sensors = Math.ceil(days / m.wearDays - 1e-9);
    var single = m.price;
    var costSingle = sensors * single;
    var best = cgmBestBulk(m);
    var cost = costSingle;
    var packInfo = null;
    if (bundle && best) {
      var full = Math.floor(sensors / best.packSize);
      var rest = sensors % best.packSize;
      cost = full * best.price + rest * single;
      packInfo = { best: best, full: full, rest: rest };
    }
    return { days: days, sensors: sensors, single: single, costSingle: costSingle, cost: cost, packInfo: packInfo };
  }
  function cgmFormula(m, r, bundle) {
    var base = '\u2308' + RC3.fmt(r.days) + '일 \u00F7 ' + m.wearDays + '일\u2309 = ' + r.sensors + '개';
    var s;
    if (bundle && r.packInfo && r.cost !== r.costSingle) {
      var p = r.packInfo;
      if (p.rest === 0) {
        s = base + ' \u2192 ' + p.best.packSize + '개 꾸러미 ' + p.full + '팩 \u00D7 ' + RC3.krw(p.best.price) + ' = ' + RC3.krw(r.cost);
      } else {
        s = base + ' \u2192 ' + p.best.packSize + '개 꾸러미 ' + p.full + '팩(' + RC3.krw(p.best.price) + ') + 단품 ' + p.rest + '개 \u00D7 ' + RC3.krw(r.single) + ' = ' + RC3.krw(r.cost);
      }
    } else if (bundle && r.packInfo) {
      s = base + ' \u00D7 ' + RC3.krw(r.single) + ' = ' + RC3.krw(r.cost) + ' (꾸러미 단가가 단품과 같아 동일)';
    } else {
      s = base + ' \u00D7 ' + RC3.krw(r.single) + ' = ' + RC3.krw(r.cost);
    }
    if (m.unverified) s += ' \u00B7 보정 비용 별도·미확인(미포함)';
    return s;
  }
  function cgmTexts(m, r, bundle) {
    var qty = '센서 ' + m.wearDays + '일 \u00B7 ' + r.sensors + '개';
    var unit;
    if (bundle && r.packInfo && r.cost !== r.costSingle) {
      unit = '꾸러미 ' + r.packInfo.best.packSize + '개 ' + r.packInfo.full + '팩' + (r.packInfo.rest ? ' + 단품 ' + r.packInfo.rest + '개' : '') + ' (' + RC3.krw(r.cost) + ')';
    } else if (bundle && r.packInfo) {
      unit = '꾸러미 단가 동일 \u00B7 ' + r.sensors + '개 \u00D7 ' + RC3.krw(r.single);
    } else {
      unit = r.sensors + '개 \u00D7 ' + RC3.krw(r.single);
    }
    return { qty: qty, unit: unit };
  }
  function rankByCost(list) {
    return list.slice().sort(function (a, b) {
      if (a.r.cost !== b.r.cost) return a.r.cost - b.r.cost;
      if (!!a.m.unverified !== !!b.m.unverified) return a.m.unverified ? 1 : -1;
      return a.m.genrankRank - b.m.genrankRank;
    });
  }

  var COLOR_KO = { black: '검정', cyan: '청색', magenta: '자홍', yellow: '황색' };

  function printerCalc(m, monthly, deduct) {
    var total = monthly * 36;
    if (m.kind === 'inkjet') {
      var raw = 0, parts = [];
      m.inks.forEach(function (ink) {
        var covered = deduct ? (ink.color === 'black' ? m.included.black : m.included.color) : 0;
        var need = Math.max(0, total - covered);
        var cost = need / ink.yield * ink.price;
        raw += cost;
        parts.push({ ink: ink, need: need, cost: cost });
      });
      var inkCost = Math.round(raw);
      return { total: total, inkCost: inkCost, raw: raw, cost: m.body + inkCost, parts: parts };
    }
    var incToner = deduct ? m.includedToner : 0;
    var needT = Math.max(0, total - incToner);
    var rawT = needT / m.toner.yield * m.toner.price;
    var inkT = Math.round(rawT);
    var altRaw = needT / m.tonerAlt.yield * m.tonerAlt.price;
    return {
      total: total, inkCost: inkT, raw: rawT, cost: m.body + inkT,
      needToner: needT, incToner: incToner, altCost: Math.round(m.body + altRaw)
    };
  }
  function printerTexts(m, r) {
    var word = m.kind === 'inkjet' ? '잉크' : '토너';
    return {
      qty: '본체 ' + RC3.krw(m.body) + ' + ' + word + ' ' + RC3.krw(r.inkCost),
      unit: '3년 ' + RC3.fmt(r.total) + '장 \u00B7 장당 ' + RC3.krwText(RC3.dec(r.cost / r.total, 1))
    };
  }
  function printerFormula(m, r, deduct, monthly) {
    if (m.kind === 'inkjet') {
      var segs = [];
      r.parts.forEach(function (p) {
        if (p.need > 0) {
          segs.push(COLOR_KO[p.ink.color] + ' ' + RC3.fmt(p.need) + '매 \u00F7 ' + RC3.fmt(p.ink.yield) + '매 \u00D7 ' + RC3.krw(p.ink.price) + ' = ' + RC3.krwText(RC3.dec(p.cost, 1)));
        }
      });
      var head = '3년 ' + RC3.fmt(r.total) + '장(월 ' + RC3.fmt(monthly) + '장 \u00D7 36개월)' + (deduct ? ' \u2212 동봉 잉크' : ' \u00B7 동봉 잉크 미차감');
      var body = segs.length ? segs.join(' + ') : '추가 잉크 없음(동봉 잉크로 충당)';
      return head + ': ' + body + ' \u2192 잉크비 ' + RC3.krw(r.inkCost) + ' + 본체 ' + RC3.krw(m.body) + ' = ' + RC3.krw(r.cost);
    }
    return '3년 ' + RC3.fmt(r.total) + '장 \u2212 동봉 토너 ' + RC3.fmt(r.incToner) + '매 = ' + RC3.fmt(r.needToner) + '매 \u00F7 ' + RC3.fmt(m.toner.yield) + '매 \u00D7 ' + RC3.krw(m.toner.price) + ' = ' + RC3.krw(r.inkCost) + ' + 본체 ' + RC3.krw(m.body) + ' = ' + RC3.krw(r.cost);
  }

  function lensCalc(m, w, years, solOn, bulk90On, solPrice) {
    var days = years * 365;
    var months = years * 12;
    if (m.replacement === 'daily') {
      var wornDays = days * w / 7;
      var lenses = wornDays * 2;
      var packSize = m.packSize;
      var price = m.price;
      var usedBulk = false;
      if (bulk90On && m.bulk) {
        packSize = m.bulk.packSize;
        price = m.bulk.price;
        usedBulk = true;
      }
      var packs = Math.ceil(lenses / packSize - 1e-9);
      var lensCost = packs * price;
      return { days: days, months: months, wornDays: wornDays, lenses: lenses, packs: packs, packSize: packSize, price: price, usedBulk: usedBulk, lensCost: lensCost, solCost: 0, cost: lensCost };
    }
    var pairs = months * 2;
    var packsM = Math.ceil(pairs / m.packSize - 1e-9);
    var lensCostM = packsM * m.price;
    var bottles = months;
    var solCost = solOn ? bottles * solPrice : 0;
    return { days: days, months: months, wornDays: days, lenses: pairs, packs: packsM, packSize: m.packSize, price: m.price, usedBulk: false, lensCost: lensCostM, bottles: bottles, solCost: solCost, cost: lensCostM + solCost };
  }
  function lensTexts(m, r, solOn) {
    if (m.replacement === 'daily') {
      return {
        qty: '착용 ' + RC3.trimNum(r.wornDays) + '일 \u00D7 양안 2개 = ' + RC3.trimNum(r.lenses) + '개',
        unit: r.packs + '팩' + (r.usedBulk ? '(90P)' : '') + ' \u00D7 ' + RC3.krw(r.price)
      };
    }
    var unit = r.packs + '팩 \u00D7 ' + RC3.krw(r.price) + (solOn ? ' + 관리액 ' + r.bottles + '병 ' + RC3.krw(r.solCost) : ' \u00B7 관리액 제외');
    return {
      qty: r.months + '개월 \u00B7 양안 ' + r.lenses + '개',
      unit: unit
    };
  }
  function lensFormula(m, r, solOn, solPrice) {
    if (m.replacement === 'daily') {
      return '착용 ' + RC3.trimNum(r.wornDays) + '일 \u00D7 양안 2개 = ' + RC3.trimNum(r.lenses) + '개 \u00F7 ' + r.packSize + '매 \u2192 ' + r.packs + '팩 \u00D7 ' + RC3.krw(r.price) + ' = ' + RC3.krw(r.cost);
    }
    var s = r.months + '개월 \u00D7 양안 2개 = ' + r.lenses + '개 \u00F7 ' + r.packSize + '매 \u2192 ' + r.packs + '팩 \u00D7 ' + RC3.krw(r.price) + ' = ' + RC3.krw(r.lensCost);
    if (solOn) s += ' + 관리액 ' + r.bottles + '병 \u00D7 ' + RC3.krw(solPrice) + ' = ' + RC3.krw(r.solCost);
    else s += ' (관리액 미포함)';
    s += ' = ' + RC3.krw(r.cost);
    return s;
  }

  /* ---------- 요약(정렬·AI 1위 선정·차액) ---------- */
  function cgmSummary(data, years, bundle) {
    var list = data.models.map(function (m) { return { m: m, r: cgmCalc(m, years, bundle) }; });
    var ordered = rankByCost(list);
    var winner = ordered[0];
    var aiPos = 0;
    for (var i = 0; i < ordered.length; i++) {
      if (ordered[i].m.genrankRank === 1) { aiPos = i; break; }
    }
    return {
      ordered: ordered, winner: winner, ai: ordered[aiPos], aiPos: aiPos,
      cond: years + '년 \u00B7 꾸러미 ' + (bundle ? '적용' : '미적용'),
      period: years + '년(' + RC3.fmt(years * 365) + '일) · 매일 연속 사용',
      query: 'y=' + years + (bundle ? '&bundle=1' : '')
    };
  }
  function printerSummary(data, monthly, deduct) {
    var list = data.models.map(function (m) { return { m: m, r: printerCalc(m, monthly, deduct) }; });
    var ordered = list.slice().sort(function (a, b) {
      if (a.r.cost !== b.r.cost) return a.r.cost - b.r.cost;
      return a.m.genrankRank - b.m.genrankRank;
    });
    var aiBest = ordered.slice().sort(function (a, b) { return a.m.genrankRank - b.m.genrankRank; })[0];
    return {
      ordered: ordered, winner: ordered[0], ai: aiBest, aiPos: ordered.indexOf(aiBest),
      cond: '월 ' + RC3.fmt(monthly) + '장 \u00B7 동봉 잉크 ' + (deduct ? '차감' : '미차감'),
      period: '3년(36개월) · 월 ' + RC3.fmt(monthly) + '장 × 36개월 = ' + RC3.fmt(monthly * 36) + '장',
      query: 'm=' + monthly + '&inc=' + (deduct ? '1' : '0')
    };
  }
  function contactsSummary(data, w, years, solOn, bulk90On) {
    var solPrice = (data.solution && data.solution.price) || 5000;
    var list = data.models.map(function (m) { return { m: m, r: lensCalc(m, w, years, solOn, bulk90On, solPrice) }; });
    var ordered = list.slice().sort(function (a, b) {
      if (a.r.cost !== b.r.cost) return a.r.cost - b.r.cost;
      return a.m.genrankRank - b.m.genrankRank;
    });
    var aiPos = 0;
    for (var i = 0; i < ordered.length; i++) {
      if (ordered[i].m.genrankRank === 1) { aiPos = i; break; }
    }
    return {
      ordered: ordered, winner: ordered[0], ai: ordered[aiPos], aiPos: aiPos,
      cond: '주 ' + w + '일 \u00B7 ' + years + '년 \u00B7 관리액 ' + (solOn ? '포함' : '제외') + (bulk90On ? ' \u00B7 토탈원 90P' : ''),
      period: years + '년(' + RC3.fmt(years * 365) + '일) · 주 ' + w + '일 착용' + (solOn ? ' · 관리액 포함' : ' · 관리액 제외') + (bulk90On ? ' · 토탈원 90P' : ''),
      query: 'w=' + w + '&y=' + years + '&sol=' + (solOn ? '1' : '0') + '&b90=' + (bulk90On ? '1' : '0')
    };
  }
  function evalCondition(data, cat, query) {
    var p = parseQuery(query);
    var s = null;
    if (cat === 'cgm' && data && data.cgm) {
      var y = parseInt(p.y, 10);
      if (!(y >= 1 && y <= 3)) y = 3;
      s = cgmSummary(data.cgm, y, p.bundle === '1');
    } else if (cat === 'printer' && data && data.printer) {
      var m = parseInt(p.m, 10);
      if (!(m >= 50 && m <= 500)) m = 100;
      m = Math.round(m / 10) * 10;
      s = printerSummary(data.printer, m, p.inc !== '0');
    } else if (cat === 'contacts' && data && data.contacts) {
      var w = parseInt(p.w, 10);
      if (!(w >= 1 && w <= 7)) w = 7;
      var yy = parseInt(p.y, 10);
      if (!(yy >= 1 && yy <= 3)) yy = 3;
      s = contactsSummary(data.contacts, w, yy, p.sol !== '0', p.b90 === '1');
    }
    if (s) s.cat = cat;
    return s;
  }
  function sameBudgetText(winner, ai) {
    if (!winner || !ai || ai === winner) return '';
    var y = ai.r.cost / winner.r.cost * 3;
    return ' 같은 3년 예산 ' + RC3.krw(ai.r.cost) + '이면 진짜 1위(' + winner.m.label + ')를 ' + RC3.dec(y, 1) + '년 쓸 수 있습니다.';
  }

  /* ==========================================================================
     주간 변동(GenRank API 응답 previous_rank·history에서 계산)
     ========================================================================== */
  function deltaText(d) {
    if (d === null || d === undefined) return '신규';
    if (d === 0) return '동일';
    return d > 0 ? '\u25B2' + d : '\u25BC' + (-d);
  }
  RC3.weekDelta = function (m) {
    if (m.prevRank === null || m.prevRank === undefined) return null;
    return m.prevRank - m.genrankRank;
  };
  RC3.windowDelta = function (m) {
    if (m.firstRank === null || m.firstRank === undefined) return null;
    return m.firstRank - m.genrankRank;
  };
  function weekMovesAll(data) {
    var parts = [];
    ['cgm', 'printer', 'contacts'].forEach(function (cat) {
      if (!data[cat] || !data[cat].models) return;
      data[cat].models.forEach(function (m) {
        var d = RC3.weekDelta(m);
        if (d !== null && d !== 0) {
          parts.push(deltaText(d) + ' ' + m.label + ' (' + m.prevRank + '\u2192' + m.genrankRank + ')');
        }
      });
    });
    return parts.length ? parts.join(' \u00B7 ') : '순위 변동 없음(전주와 동일)';
  }
  RC3.revisitText = function (data) {
    var lv = RC3.storeGet(VISIT_KEY, null);
    if (!lv || !lv.at) {
      return '첫 방문입니다. 조건을 저장하거나 체크리스트를 체크해 두면, 다음 방문 때 지난 방문 대비 순위가 바뀌었는지 여기서 바로 알려 드립니다.';
    }
    var base = '지난 방문 ' + RC3.fmtDate(lv.at) + ' (GenRank ' + lv.week + ' 주차)';
    if (lv.week === data.week) {
      return base + '과 같은 주차입니다 \u2014 순위 변동 없음. 새 주차는 일요일 00:00 KST에 반영됩니다.';
    }
    return base + ' 이후 새 주차(' + data.week + ')가 반영되었습니다 \u2014 이번 주 변동: ' + weekMovesAll(data);
  };
  RC3.touchVisit = function (data) {
    RC3.storeSet(VISIT_KEY, { at: new Date().toISOString(), week: data.week });
  };
  RC3.applyRevisit = function (data) {
    var txt = RC3.revisitText(data);
    ['revisit-msg', 'revisit-msg-mini'].forEach(function (id) {
      var el = document.getElementById(id);
      if (el) el.textContent = txt;
    });
    RC3.touchVisit(data);
  };

  /* ==========================================================================
     저장한 비교 목록 (localStorage) — 랜딩 '저장한 내 조건으로 바로 보기' + 상세 미니 목록
     ========================================================================== */
  RC3.getSaved = function () {
    var arr = RC3.storeGet(SAVED_KEY, []);
    return Object.prototype.toString.call(arr) === '[object Array]' ? arr : [];
  };
  function makeSavedItem(cat, s) {
    return {
      id: cat + '|' + s.query,
      cat: cat, query: s.query, cond: s.cond,
      winner: { name: s.winner.m.label, cost: s.winner.r.cost, aiRank: s.winner.m.genrankRank },
      ai: { name: s.ai.m.label, cost: s.ai.r.cost, pos: s.aiPos + 1 },
      week: RC3.week, savedAt: new Date().toISOString()
    };
  }
  RC3.saveCondition = function (cat, s) {
    var arr = RC3.getSaved();
    var item = makeSavedItem(cat, s);
    var out = arr.filter(function (x) { return x.id !== item.id; });
    out.unshift(item);
    if (out.length > 12) out = out.slice(0, 12);
    var ok = RC3.storeSet(SAVED_KEY, out);
    /* 저장 시점 스냅샷을 '저장 조건 변동 이력'의 첫 기록으로 남긴다 */
    RC3.appendHistory(histSnapshot(cat, s), false);
    return ok;
  };
  RC3.renderSaved = function (data) {
    var arr = RC3.getSaved();
    /* 상세 페이지의 데이터는 해당 카테고리 모델만 담고 있어, 저장 항목 재계산용 래퍼를 만든다 */
    var evalData = data.cgm ? data : (function () { var o = {}; o[data.cat] = data; return o; })();
    ['saved-list', 'saved-list-mini'].forEach(function (id) {
      var ul = document.getElementById(id);
      if (!ul) return;
      var base = id === 'saved-list-mini' ? '../' : '';
      var html = '';
      arr.forEach(function (it) {
        var now = evalCondition(evalData, it.cat, it.query);
        var href = base + it.cat + '/?' + it.query;
        var status, cls;
        if (!now) {
          if (data.cat && it.cat !== data.cat) {
            status = '저장 때 ' + it.winner.name + ' ' + RC3.krw(it.winner.cost) + ' \u00B7 ' + (CAT_LABEL[it.cat] || it.cat) + ' 영수증을 열어 지금 순위 확인';
            cls = 'saved-same';
          } else {
            status = '지금 데이터로 다시 계산하지 못했습니다';
            cls = 'saved-changed';
          }
        } else {
          var sameWinner = now.winner.m.label === it.winner.name && now.winner.r.cost === it.winner.cost;
          var sameAi = (now.aiPos + 1) === it.ai.pos;
          if (sameWinner && sameAi) {
            status = '지난 방문과 동일 \u2014 변동 없음 (GenRank ' + it.week + ' 주차)';
            cls = 'saved-same';
          } else {
            status = '변동 있음: 저장 때 ' + it.winner.name + ' ' + RC3.krw(it.winner.cost) + ' \u2192 지금 ' + now.winner.m.label + ' ' + RC3.krw(now.winner.r.cost) + ' \u00B7 AI 1위 ' + it.ai.pos + '위 \u2192 ' + (now.aiPos + 1) + '위 (GenRank ' + data.week + ' 주차)';
            cls = 'saved-changed';
          }
        }
        html += '<li class="saved-item">'
          + '<a class="saved-link" href="' + escAttr(href) + '">' + escHtml(CAT_LABEL[it.cat] || it.cat) + ' \u00B7 ' + escHtml(it.cond) + ' \u2192 ' + escHtml(now ? now.winner.m.label : it.winner.name) + ' ' + RC3.krw(now ? now.winner.r.cost : it.winner.cost) + '</a>'
          + '<span class="saved-meta ' + cls + '">' + escHtml(status) + ' \u00B7 저장 ' + escHtml(RC3.fmtDate(it.savedAt)) + '</span>'
          + '<button class="saved-del" type="button" data-del="' + escAttr(it.id) + '" aria-label="저장한 비교 삭제">\uc0AD\uc81C</button>'
          + '</li>';
      });
      ul.innerHTML = html;
    });
    var count = document.getElementById('saved-count');
    if (count) count.textContent = String(arr.length);
    ['saved-empty', 'saved-empty-mini'].forEach(function (id) {
      var el = document.getElementById(id);
      if (el) el.hidden = arr.length > 0;
    });
    /* 방문 시 저장 조건을 다시 계산해 달라졌으면 변동 이력에 새 스냅샷을 추가한다 */
    RC3.recordHistory(data, false);
    RC3.renderHistory(data);
  };
  RC3.wireSavedLists = function (data) {
    ['saved-list', 'saved-list-mini'].forEach(function (id) {
      var ul = document.getElementById(id);
      if (!ul) return;
      ul.addEventListener('click', function (e) {
        var t = e.target;
        while (t && t !== ul && !(t.getAttribute && t.getAttribute('data-del'))) t = t.parentNode;
        if (t && t !== ul && t.getAttribute && t.getAttribute('data-del')) {
          var delId = t.getAttribute('data-del');
          var arr = RC3.getSaved().filter(function (x) { return x.id !== delId; });
          RC3.storeSet(SAVED_KEY, arr);
          RC3.renderSaved(data);
        }
      });
    });
  };

  /* ==========================================================================
     저장 조건 변동 이력 (localStorage rc3.savedHistory.v1)
     — 방문할 때마다(주차·1위·차액이 달라졌을 때) 또는 수동 기록 시
       날짜·주차·진짜 1위·AI 1위·3년 차액 스냅샷을 누적하고, 변화가 있으면 배지로 표시한다.
     ========================================================================== */
  RC3._histFresh = [];
  RC3._histChanged = 0;
  function histFreshKey(e) { return e.id + '@' + e.at; }
  RC3.getHistory = function () {
    var arr = RC3.storeGet(HISTORY_KEY, []);
    return Object.prototype.toString.call(arr) === '[object Array]' ? arr : [];
  };
  function histSnapshot(cat, s) {
    return {
      id: cat + '|' + s.query, cat: cat, query: s.query, cond: s.cond,
      at: new Date().toISOString(), week: RC3.week,
      winner: { name: s.winner.m.label, cost: s.winner.r.cost, aiRank: s.winner.m.genrankRank },
      ai: { name: s.ai.m.label, cost: s.ai.r.cost, pos: s.aiPos + 1 },
      diff: s.ai.r.cost - s.winner.r.cost
    };
  }
  function histSame(a, b) {
    return !!a && !!b && a.week === b.week && a.winner.name === b.winner.name && a.winner.cost === b.winner.cost
      && a.ai.pos === b.ai.pos && a.ai.name === b.ai.name && a.ai.cost === b.ai.cost && a.diff === b.diff;
  }
  function histLastFor(arr, id) {
    for (var i = arr.length - 1; i >= 0; i--) {
      if (arr[i] && arr[i].id === id) return arr[i];
    }
    return null;
  }
  RC3.appendHistory = function (snap, manual) {
    var arr = RC3.getHistory();
    var last = histLastFor(arr, snap.id);
    var same = histSame(last, snap);
    if (last && same && !manual) return { added: 0, changed: 0 };
    var entry = {
      id: snap.id, cat: snap.cat, query: snap.query, cond: snap.cond, at: snap.at, week: snap.week,
      winner: snap.winner, ai: snap.ai, diff: snap.diff, manual: !!manual
    };
    arr.push(entry);
    while (arr.length > 200) arr.shift();
    RC3.storeSet(HISTORY_KEY, arr);
    if (last && !same) {
      RC3._histFresh.push(histFreshKey(entry));
      RC3._histChanged += 1;
    }
    return { added: 1, changed: (last && !same) ? 1 : 0, first: !last };
  };
  RC3.recordHistory = function (data, force) {
    var saved = RC3.getSaved();
    var evalData = data.cgm ? data : (function () { var o = {}; o[data.cat] = data; return o; })();
    var added = 0, changed = 0;
    saved.forEach(function (it) {
      var now = evalCondition(evalData, it.cat, it.query);
      if (!now) return;
      var res = RC3.appendHistory(histSnapshot(it.cat, now), !!force);
      added += res.added;
      changed += res.changed;
    });
    return { added: added, changed: changed };
  };
  function histDiffText(diff) {
    if (diff > 0) return '+' + RC3.krw(diff);
    if (diff < 0) return '-' + RC3.krw(-diff);
    return RC3.krw(0);
  }
  RC3.renderHistory = function (data) {
    var arr = RC3.getHistory();
    var saved = RC3.getSaved();
    var savedIds = {};
    saved.forEach(function (it) { savedIds[it.id] = true; });
    var prevById = {};
    var rows = [];
    arr.forEach(function (e) {
      if (!e || !e.id || !e.winner || !e.ai) return;
      var prev = prevById[e.id] || null;
      var flagCls, flagTxt;
      if (!prev) {
        flagCls = 'flag-first';
        flagTxt = '첫 기록';
      } else if (histSame(prev, e)) {
        flagCls = 'flag-same';
        flagTxt = e.manual ? '변동 없음 · 수동 기록' : ('변동 없음 · 새 주차 ' + e.week + ' 기록');
      } else {
        flagCls = 'flag-changed';
        var parts = [];
        if (prev.winner.name !== e.winner.name) parts.push('진짜 1위 ' + prev.winner.name + '\u2192' + e.winner.name);
        else if (prev.winner.cost !== e.winner.cost) parts.push('진짜 1위 비용 ' + RC3.krw(prev.winner.cost) + '\u2192' + RC3.krw(e.winner.cost));
        if (prev.ai.pos !== e.ai.pos) parts.push('AI 1위 순위 ' + prev.ai.pos + '위\u2192' + e.ai.pos + '위');
        else if (prev.ai.name !== e.ai.name) parts.push('AI 1위 ' + prev.ai.name + '\u2192' + e.ai.name);
        if (prev.diff !== e.diff) parts.push('차액 ' + histDiffText(prev.diff) + '\u2192' + histDiffText(e.diff));
        flagTxt = '변동 · ' + (parts.length ? parts.join(' \u00B7 ') : '값 변경');
      }
      prevById[e.id] = e;
      rows.push({ e: e, prev: prev, flagCls: flagCls, flagTxt: flagTxt });
    });

    function flagHtml(r) {
      var e = r.e;
      var fresh = RC3._histFresh.indexOf(histFreshKey(e)) !== -1 && r.prev && r.flagCls === 'flag-changed';
      return '<b class="flag ' + r.flagCls + '">' + escHtml(r.flagTxt) + '</b>'
        + (fresh ? ' <b class="flag flag-new">이번 방문 새 변동</b>' : '')
        + (savedIds[e.id] ? '' : ' <span class="hi-del">(저장 목록에서 삭제됨)</span>');
    }
    function rowHtml(r, compact) {
      var e = r.e;
      var cat = CAT_LABEL[e.cat] || e.cat;
      if (compact) {
        return '<li class="hist-item hist-compact ' + r.flagCls + '">'
          + '<span class="hi-at">' + escHtml(RC3.fmtDate(e.at)) + '</span> '
          + '<span class="hi-week">' + escHtml(e.week) + ' 주차</span> \u00B7 '
          + '<span class="hi-cond">' + escHtml(cat + ' \u00B7 ' + e.cond) + '</span> \u2192 '
          + '<b class="hi-win">' + escHtml(e.winner.name) + ' ' + RC3.krw(e.winner.cost) + '</b> '
          + '<span class="hi-ai">(AI 1위 ' + escHtml(e.ai.name) + ' ' + RC3.krw(e.ai.cost) + ' \u00B7 ' + e.ai.pos + '위 \u00B7 ' + histDiffText(e.diff) + ')</span> '
          + flagHtml(r) + '</li>';
      }
      return '<li class="hist-item ' + r.flagCls + (r.flagCls === 'flag-changed' ? ' hist-row-changed' : '') + '">'
        + '<span class="hi-at" data-label="기록 시각">' + escHtml(RC3.fmtDate(e.at)) + '</span>'
        + '<span class="hi-week" data-label="주차">' + escHtml(e.week) + ' 주차</span>'
        + '<span class="hi-cond" data-label="조건">' + escHtml(cat + ' \u00B7 ' + e.cond) + '</span>'
        + '<span class="hi-win" data-label="진짜 1위"><b>' + escHtml(e.winner.name) + '</b> ' + RC3.krw(e.winner.cost) + '</span>'
        + '<span class="hi-ai" data-label="AI 1위">' + escHtml(e.ai.name) + ' ' + RC3.krw(e.ai.cost) + ' \u00B7 ' + e.ai.pos + '위</span>'
        + '<span class="hi-diff" data-label="3년 차액">' + histDiffText(e.diff) + '</span>'
        + '<span class="hi-flag" data-label="변동">' + flagHtml(r) + '</span>'
        + '</li>';
    }

    var full = document.getElementById('history-list');
    if (full) full.innerHTML = rows.slice().reverse().map(function (r) { return rowHtml(r, false); }).join('');
    var mini = document.getElementById('history-list-mini');
    var miniCount = 0;
    if (mini) {
      var subset = rows.slice();
      if (data && data.cat) subset = subset.filter(function (r) { return r.e.cat === data.cat; });
      miniCount = subset.length;
      mini.innerHTML = subset.slice(-6).reverse().map(function (r) { return rowHtml(r, true); }).join('');
    }
    var tbl = document.getElementById('history-table');
    if (tbl) tbl.hidden = rows.length === 0;
    var empty = document.getElementById('history-empty');
    if (empty) empty.hidden = rows.length > 0;
    var emptyMini = document.getElementById('history-empty-mini');
    if (emptyMini) emptyMini.hidden = miniCount > 0;
    var badgeTxt = RC3._histChanged > 0 ? ('방문 시 새 변동 ' + RC3._histChanged + '건') : '';
    ['history-badge', 'history-badge-mini'].forEach(function (id) {
      var b = document.getElementById(id);
      if (!b) return;
      b.textContent = badgeTxt;
      b.hidden = !badgeTxt;
    });
  };

  /* ==========================================================================
     결과 후 실행 CTA — 공식 판매가 재확인 · 영수증 텍스트 복사 · 조건 링크 · 체크리스트
     ========================================================================== */
  function receiptText(catLabel, s, data) {
    var lines = [];
    lines.push('\u25A0 고른 뒤 3년: 진짜 유지비 1위 \u2014 ' + catLabel);
    if (data.hook) lines.push(data.hook);
    lines.push('비교 제품: 진짜 1위 ' + (s.winner.m.display || s.winner.m.label) + ' vs AI 추천 1위 ' + (s.ai.m.display || s.ai.m.label));
    lines.push('진짜 유지비 1위: ' + s.winner.m.label + ' ' + RC3.krw(s.winner.r.cost) + ' (AI 추천 ' + s.winner.m.genrankRank + '위 \u00B7 점수 ' + RC3.dec(s.winner.m.score, 1) + ')');
    if (s.aiPos === 0) {
      lines.push('AI 추천 1위: ' + s.ai.m.label + ' \u2014 진짜 유지비 1위와 동일');
    } else {
      lines.push('AI 추천 1위: ' + s.ai.m.label + ' ' + RC3.krw(s.ai.r.cost) + ' (' + (s.aiPos + 1) + '위) \u2192 3년 차액 +' + RC3.krw(s.ai.r.cost - s.winner.r.cost) + ' \u00B7 같은 예산이면 ' + RC3.dec(s.ai.r.cost / s.winner.r.cost * 3, 1) + '년');
    }
    lines.push('비교 기간: ' + s.period);
    lines.push('조건: ' + s.cond);
    lines.push('핵심 가정: ' + (data.assume || ''));
    lines.push('기준일: ' + data.collected + ' \u00B7 GenRank 한국 인덱스 ' + data.week + ' 주차 · 공식 판매가 확인일');
    lines.push('순위: ' + s.ordered.map(function (it, i) { return (i + 1) + ') ' + it.m.label + ' ' + RC3.krw(it.r.cost); }).join(' \u00B7 '));
    lines.push('출처: GenRank.com ' + (data.genrankUrl || 'https://www.genrank.com/ko-kr') + ' \u00B7 공식 판매가 ' + data.collected + ' 확인');
    lines.push('라이브: ' + location.href.split('#')[0]);
    if (data.disclaimer) lines.push('\u203B ' + data.disclaimer);
    return lines.join('\n');
  }
  function updateCta(catLabel, data, s) {
    var wn = document.getElementById('cta-winner');
    if (!wn) return;
    wn.textContent = s.winner.m.label;
    var wc = document.getElementById('cta-winner-cost');
    if (wc) wc.textContent = RC3.krw(s.winner.r.cost);
    var sub = document.getElementById('cta-sub');
    if (sub) {
      var lead = s.aiPos > 0
        ? ('AI 1위 ' + s.ai.m.label + ' ' + RC3.krw(s.ai.r.cost) + '보다 ' + RC3.krw(s.ai.r.cost - s.winner.r.cost) + ' 덜 냅니다')
        : 'AI 추천 1위와 같은 모델입니다';
      sub.textContent = lead + ' \u00B7 구매 전에 아래 4가지를 바로 하세요.';
    }
    var links = s.winner.m.official || [];
    var aiLinks = s.ai.m.official || [];
    var off = document.getElementById('cta-official');
    var offModel = document.getElementById('cta-official-model');
    if (off && links.length) off.setAttribute('href', links[0].url);
    if (offModel) offModel.textContent = s.winner.m.label;
    var box = document.getElementById('cta-links');
    if (box) {
      var parts = links.slice(0, 4).map(function (o) {
        return '<a href="' + escAttr(o.url) + '" target="_blank" rel="noopener noreferrer">' + escHtml(o.label) + '</a>';
      });
      if (aiLinks.length && s.ai !== s.winner) {
        parts.push('<a href="' + escAttr(aiLinks[0].url) + '" target="_blank" rel="noopener noreferrer">AI 1위 ' + escHtml(s.ai.m.label) + ' 공식 판매가</a>');
      }
      box.innerHTML = parts.join(' \u00B7 ');
    }
  }
  function wireDoNext(catLabel, data, getSummary) {
    var msg = document.getElementById('cta-msg');
    function setMsg(t) { if (msg) msg.textContent = t; }
    var copyBtn = document.getElementById('cta-copy');
    if (copyBtn) {
      copyBtn.addEventListener('click', function () {
        var s = getSummary();
        var text = receiptText(catLabel, s, data);
        RC3.copy(text).then(function () {
          setMsg('\uBCF5\uC0AC\uB428! 영수증 텍스트를 클립보드에 복사했습니다 \u2014 가족\u00B7친구 공유나 장보기 체크리스트에 붙여 넣으세요.');
        }).catch(function () {
          setMsg('클립보드 복사가 막혀 있습니다. 페이지의 영수증 내용을 길게 눌러 직접 복사해 주세요.');
        });
      });
    }
    var linkBtn = document.getElementById('cta-link');
    if (linkBtn) {
      linkBtn.addEventListener('click', function () {
        var s = getSummary();
        RC3.syncUrl(s.query);
        var url = location.href.split('#')[0];
        RC3.copy(url).then(function () {
          setMsg('현재 조건 링크를 복사했습니다 \u2014 ' + url);
        }).catch(function () {
          setMsg('주소창의 링크를 복사해 주세요 \u2014 ' + url);
        });
      });
    }
    /* 구매 전 30초 체크리스트 — 체크 상태를 localStorage에 저장 */
    var box = RC3.storeGet(CHECK_KEY, {});
    if (!box || typeof box !== 'object') box = {};
    var st = (box[data.cat] && typeof box[data.cat] === 'object') ? box[data.cat] : {};
    RC3.qsa('[data-check]').forEach(function (cb) {
      var k = cb.getAttribute('data-check');
      cb.checked = !!st[k];
      cb.addEventListener('change', function () {
        st[k] = cb.checked;
        box[data.cat] = st;
        var ok = RC3.storeSet(CHECK_KEY, box);
        setMsg(ok ? '체크리스트를 이 브라우저에 저장했습니다.' : '저장(localStorage)이 차단되어 이번 방문 동안만 체크가 유지됩니다.');
      });
    });
    RC3.refreshStorageNotes();
  }
  function afterRender(catLabel, data, s) {
    updateCta(catLabel, data, s);
  }

  /* ==========================================================================
     빈 필터 결과 · 필터 초기화
     ========================================================================== */
  function wireFilter(ledger) {
    var input = document.getElementById('model-filter');
    var clear = document.getElementById('filter-clear');
    var empty = document.getElementById('empty-state');
    var emptyQ = document.getElementById('empty-q');
    var reset = document.getElementById('empty-reset');
    if (!input || !ledger) return { apply: function () {} };
    function apply() {
      var q = (input.value || '').trim().toLowerCase();
      var items = RC3.qsa('.ledger-item', ledger);
      var shown = 0;
      items.forEach(function (li) {
        var hay = (li.getAttribute('data-search') || '').toLowerCase();
        var ok = !q || hay.indexOf(q) !== -1;
        li.hidden = !ok;
        if (ok) shown++;
      });
      if (clear) clear.hidden = !q;
      if (empty) empty.hidden = shown !== 0;
      if (emptyQ) emptyQ.textContent = input.value.trim();
      ledger.hidden = shown === 0;
    }
    input.addEventListener('input', apply);
    if (clear) clear.addEventListener('click', function () { input.value = ''; apply(); input.focus(); });
    if (reset) reset.addEventListener('click', function () { input.value = ''; apply(); input.focus(); });
    return { apply: apply };
  }

  /* ==========================================================================
     CGM (연속혈당측정기)
     ========================================================================== */
  function initCGM(data) {
    var params = new URLSearchParams(location.search);
    var years = 3, bundle = false, bad = false;
    if (params.has('y')) {
      var py = params.get('y');
      if (/^[123]$/.test(py)) years = parseInt(py, 10); else bad = true;
    }
    if (params.has('bundle')) {
      var pb = params.get('bundle');
      if (pb === '1') bundle = true;
      else if (pb === '0') bundle = false;
      else bad = true;
    }
    var elYears = document.getElementById('years');
    var elBundle = document.getElementById('bundle');
    var elYearsOut = document.getElementById('years-out');
    var elVerdict = document.getElementById('verdict');
    var ledger = document.getElementById('ledger');
    var insAdult = RC3.qsa('[data-ins="adult"]');
    var insMinor = RC3.qsa('[data-ins="minor"]');
    var insLabels = RC3.qsa('[data-ins-label]');
    var filter = wireFilter(ledger);

    elYears.value = String(years);
    elBundle.checked = bundle;

    function query() { return 'y=' + years + (bundle ? '&bundle=1' : ''); }
    function summary() { return cgmSummary(data, years, bundle); }

    function render() {
      var days = years * 365;
      var s = summary();
      s.ordered.forEach(function (item, i) {
        var el = ledger.querySelector('.ledger-item[data-model="' + item.m.id + '"]');
        if (!el) return;
        RC3.setRank(el, i);
        RC3.set(el, 'tco', RC3.krw(item.r.cost));
        RC3.set(el, 'per', '하루 ' + RC3.krw(Math.round(item.r.cost / days)));
        var t = cgmTexts(item.m, item.r, bundle);
        RC3.set(el, 'qty', t.qty);
        RC3.set(el, 'unit', t.unit);
        RC3.set(el, 'formula', cgmFormula(item.m, item.r, bundle));
        ledger.appendChild(el);
      });

      elYearsOut.textContent = years + '년 \u00B7 ' + RC3.fmt(days) + '일';
      var cgmPeriod = document.getElementById('assume-period');
      if (cgmPeriod) cgmPeriod.textContent = years + '년 = 365일 × ' + years + ' = ' + RC3.fmt(days) + '일 연속 사용·올림 계산 기준';
      insAdult.forEach(function (x) { x.textContent = RC3.krw(days * data.insurance.adult); });
      insMinor.forEach(function (x) { x.textContent = RC3.krw(days * data.insurance.minor); });
      insLabels.forEach(function (x) { x.textContent = years + '년(' + RC3.fmt(days) + '일)'; });

      var winner = s.winner, ai = s.ai, aiPos = s.aiPos;
      var html = '지금 조건(' + years + '년 \u00B7 꾸러미 ' + (bundle ? '적용' : '미적용') + '): 진짜 유지비 1위는 <b>' + winner.m.display + ' ' + RC3.krw(winner.r.cost) + '</b>. ';
      if (ai === winner) {
        html += 'AI 추천 1위 <b>' + ai.m.display + '</b>가 그대로 1위입니다.';
      } else {
        html += 'AI 추천 1위 <b>' + ai.m.display + '</b>은 ' + (aiPos + 1) + '위(' + RC3.krw(ai.r.cost) + ')로 <span class="v-red">' + RC3.krw(ai.r.cost - winner.r.cost) + ' 더 듭니다</span>.';
        html += sameBudgetText(winner, ai);
      }
      if (winner.m.unverified) {
        html += ' 1위 금액에는 별도·미확인 비용이 있어 실제 지출은 더 큽니다.';
      }
      elVerdict.innerHTML = html;
      filter.apply();
      afterRender(data.catLabel, data, s);
    }

    elYears.addEventListener('input', function () { years = parseInt(elYears.value, 10); render(); RC3.syncUrl(query()); });
    elBundle.addEventListener('change', function () { bundle = elBundle.checked; render(); RC3.syncUrl(query()); });
    RC3.wireShare(query);

    var saveBtn = document.getElementById('save-btn');
    if (saveBtn) {
      saveBtn.addEventListener('click', function () {
        var s = summary();
        var ok = RC3.saveCondition('cgm', s);
        var m = document.getElementById('save-msg');
        if (m) m.textContent = ok
          ? '저장했습니다 — 다음 방문 때 ' + data.catLabel + '의 [저장된 비교]에서 바로 열 수 있습니다 (' + RC3.getSaved().length + '개 저장됨).'
          : '저장(localStorage)이 차단되어 이번 방문 동안만 저장됩니다. [현재 조건 링크 공유]로 링크를 복사해 두세요.';
        RC3.renderSaved(data);
      });
    }
    RC3.renderSaved(data);
    RC3.wireSavedLists(data);
    wireDoNext(data.catLabel, data, summary);
    RC3.applyRevisit(data);

    render();
    if (bad) {
      RC3.notice('지원하지 않는 조건이 링크에 들어 있어 기본값(3년 · 꾸러미 미적용)으로 되돌렸습니다. 아래 영수증은 되돌린 조건으로 계산했습니다.');
    }
  }

  /* ==========================================================================
     프린터
     ========================================================================== */
  function initPrinter(data) {
    var params = new URLSearchParams(location.search);
    var monthly = 100, deduct = true, bad = false;
    if (params.has('m')) {
      var pm = params.get('m');
      if (/^\d{1,3}$/.test(pm)) {
        var mv = parseInt(pm, 10);
        if (mv >= 50 && mv <= 500) {
          var snapped = Math.round(mv / 10) * 10;
          snapped = Math.max(50, Math.min(500, snapped));
          if (snapped !== mv) bad = true;
          monthly = snapped;
        } else bad = true;
      } else bad = true;
    }
    if (params.has('inc')) {
      var pi = params.get('inc');
      if (pi === '1') deduct = true;
      else if (pi === '0') deduct = false;
      else bad = true;
    }
    var elMonthly = document.getElementById('monthly');
    var elDeduct = document.getElementById('deduct');
    var elMonthlyOut = document.getElementById('monthly-out');
    var elVerdict = document.getElementById('verdict');
    var ledger = document.getElementById('ledger');
    var presets = RC3.qsa('[data-preset]');
    var filter = wireFilter(ledger);

    elMonthly.value = String(monthly);
    elDeduct.checked = deduct;

    function query() { return 'm=' + monthly + '&inc=' + (deduct ? '1' : '0'); }
    function summary() { return printerSummary(data, monthly, deduct); }

    function render() {
      var s = summary();
      s.ordered.forEach(function (item, i) {
        var el = ledger.querySelector('.ledger-item[data-model="' + item.m.id + '"]');
        if (!el) return;
        RC3.setRank(el, i);
        RC3.set(el, 'tco', RC3.krw(item.r.cost));
        RC3.set(el, 'per', '장당 ' + RC3.krwText(RC3.dec(item.r.cost / item.r.total, 1)));
        var t = printerTexts(item.m, item.r);
        RC3.set(el, 'qty', t.qty);
        RC3.set(el, 'unit', t.unit);
        RC3.set(el, 'formula', printerFormula(item.m, item.r, deduct, monthly));
        if (item.m.kind === 'laser') {
          RC3.set(el, 'alt', '대용량 토너 ' + item.m.tonerAlt.model + '(' + RC3.krw(item.m.tonerAlt.price) + ' \u00B7 ' + RC3.fmt(item.m.tonerAlt.yield) + '매) 사용 시: ' + RC3.krw(item.r.altCost));
        }
        ledger.appendChild(el);
      });

      elMonthlyOut.textContent = '월 ' + RC3.fmt(monthly) + '장 \u00B7 3년 ' + RC3.fmt(monthly * 36) + '장';
      var prnPeriod = document.getElementById('assume-period');
      if (prnPeriod) prnPeriod.textContent = '3년 = 36개월 × 월 ' + RC3.fmt(monthly) + '장 = ' + RC3.fmt(monthly * 36) + '장 · 동봉 잉크 ' + (deduct ? '차감' : '미차감');
      presets.forEach(function (b) {
        b.setAttribute('aria-pressed', String(parseInt(b.getAttribute('data-preset'), 10) === monthly));
      });

      var winner = s.winner, aiBest = s.ai, aiPos = s.aiPos;
      var html = '지금 조건(월 ' + RC3.fmt(monthly) + '장 \u00B7 동봉 잉크 ' + (deduct ? '차감' : '미차감') + '): 진짜 유지비 1위는 <b>' + winner.m.display + ' ' + RC3.krw(winner.r.cost) + '</b>. ';
      if (aiBest === winner) {
        html += 'AI 추천 최상위 문서 프린터 <b>' + aiBest.m.display + '</b>가 그대로 1위입니다.';
      } else {
        html += 'AI 추천 최상위 문서 프린터 <b>' + aiBest.m.display + '(AI #' + aiBest.m.genrankRank + ')</b>은 ' + (aiPos + 1) + '위(' + RC3.krw(aiBest.r.cost) + ')로 <span class="v-red">' + RC3.krw(aiBest.r.cost - winner.r.cost) + ' 더 듭니다</span>. AI 추천 #' + winner.m.genrankRank + ' 모델이 1위입니다.';
        html += sameBudgetText(winner, aiBest);
      }
      elVerdict.innerHTML = html;
      filter.apply();
      afterRender(data.catLabel, data, s);
    }

    elMonthly.addEventListener('input', function () {
      monthly = parseInt(elMonthly.value, 10);
      render();
      RC3.syncUrl(query());
    });
    elDeduct.addEventListener('change', function () {
      deduct = elDeduct.checked;
      render();
      RC3.syncUrl(query());
    });
    presets.forEach(function (b) {
      b.addEventListener('click', function () {
        monthly = parseInt(b.getAttribute('data-preset'), 10);
        elMonthly.value = String(monthly);
        render();
        RC3.syncUrl(query());
      });
    });
    RC3.wireShare(query);

    var saveBtn = document.getElementById('save-btn');
    if (saveBtn) {
      saveBtn.addEventListener('click', function () {
        var s = summary();
        var ok = RC3.saveCondition('printer', s);
        var m = document.getElementById('save-msg');
        if (m) m.textContent = ok
          ? '저장했습니다 — 다음 방문 때 ' + data.catLabel + '의 [저장된 비교]에서 바로 열 수 있습니다 (' + RC3.getSaved().length + '개 저장됨).'
          : '저장(localStorage)이 차단되어 이번 방문 동안만 저장됩니다. [현재 조건 링크 공유]로 링크를 복사해 두세요.';
        RC3.renderSaved(data);
      });
    }
    RC3.renderSaved(data);
    RC3.wireSavedLists(data);
    wireDoNext(data.catLabel, data, summary);
    RC3.applyRevisit(data);

    render();
    if (bad) {
      RC3.notice('지원하지 않는 조건이 링크에 들어 있어 기본값(월 100장 \u00B7 동봉 잉크 차감)으로 되돌렸습니다. 아래 영수증은 되돌린 조건으로 계산했습니다.');
    }
  }

  /* ==========================================================================
     콘택트렌즈
     ========================================================================== */
  function initContacts(data) {
    var params = new URLSearchParams(location.search);
    var w = 7, years = 3, solOn = true, bulk90On = false, bad = false;
    if (params.has('w')) {
      var pw = params.get('w');
      if (/^[1-7]$/.test(pw)) w = parseInt(pw, 10); else bad = true;
    }
    if (params.has('y')) {
      var py = params.get('y');
      if (/^[123]$/.test(py)) years = parseInt(py, 10); else bad = true;
    }
    if (params.has('sol')) {
      var ps = params.get('sol');
      if (ps === '1') solOn = true; else if (ps === '0') solOn = false; else bad = true;
    }
    if (params.has('b90')) {
      var pb = params.get('b90');
      if (pb === '1') bulk90On = true; else if (pb === '0') bulk90On = false; else bad = true;
    }
    var elW = document.getElementById('wear-days');
    var elY = document.getElementById('years');
    var elSol = document.getElementById('solution');
    var el90 = document.getElementById('bulk90');
    var elWOut = document.getElementById('wear-out');
    var elYOut = document.getElementById('years-out');
    var elVerdict = document.getElementById('verdict');
    var elBeMain = document.getElementById('be-main');
    var elBeSub = document.getElementById('be-sub');
    var ledger = document.getElementById('ledger');
    var filter = wireFilter(ledger);
    var solPrice = (data.solution && data.solution.price) || 5000;

    elW.value = String(w);
    elY.value = String(years);
    elSol.checked = solOn;
    el90.checked = bulk90On;

    function query() { return 'w=' + w + '&y=' + years + '&sol=' + (solOn ? '1' : '0') + '&b90=' + (bulk90On ? '1' : '0'); }
    function summary() { return contactsSummary(data, w, years, solOn, bulk90On); }

    function render() {
      var days = years * 365;
      var s = summary();
      var ordered = s.ordered;
      ordered.forEach(function (item, i) {
        var el = ledger.querySelector('.ledger-item[data-model="' + item.m.id + '"]');
        if (!el) return;
        RC3.setRank(el, i);
        RC3.set(el, 'tco', RC3.krw(item.r.cost));
        RC3.set(el, 'per', '하루 ' + RC3.krw(Math.round(item.r.cost / days)));
        var t = lensTexts(item.m, item.r, solOn);
        RC3.set(el, 'qty', t.qty);
        RC3.set(el, 'unit', t.unit);
        RC3.set(el, 'formula', lensFormula(item.m, item.r, solOn, solPrice));
        ledger.appendChild(el);
      });

      elWOut.textContent = '주 ' + w + '일 착용' + (w === 7 ? ' (매일)' : '');
      elYOut.textContent = years + '년 \u00B7 ' + RC3.fmt(days) + '일';
      var lenPeriod = document.getElementById('assume-period');
      if (lenPeriod) lenPeriod.textContent = years + '년 = ' + RC3.fmt(days) + '일 · 주 ' + w + '일 착용' + (w === 7 ? '(매일)' : '') + ' · 관리액 ' + (solOn ? '포함' : '제외') + (bulk90On ? ' · 토탈원 90P' : '');

      /* 손익분기: AI 1위 원데이(rank==1) vs 최저가 한달용 */
      var oasys = s.ai;
      var monthlyBest = null;
      ordered.forEach(function (it) {
        if (it.m.replacement === 'monthly' && (!monthlyBest || it.r.cost < monthlyBest.r.cost)) monthlyBest = it;
      });
      var full = lensCalc(oasys.m, 7, years, solOn, false, solPrice);
      var wStar = monthlyBest.r.cost / full.cost * 7;
      var beMain;
      if (monthlyBest.r.cost >= full.cost) {
        beMain = '주 7일을 모두 착용해도 AI 1위 원데이(' + oasys.m.short + ')가 더 저렴합니다 \u2014 손익분기 역전은 없습니다.';
      } else if (wStar <= 1 + 1e-9) {
        beMain = '주 1일만 착용해도 한달용이 더 저렴합니다 (손익분기 주 ' + RC3.wtext(wStar) + '일).';
      } else {
        var wCeil = Math.ceil(wStar - 1e-9);
        if (wCeil > 7) wCeil = 7;
        beMain = '주 ' + wCeil + '일 이상 착용하면 AI 1위 원데이보다 한달용이 더 저렴합니다 (손익분기 주 ' + RC3.wtext(wStar) + '일).';
      }
      elBeMain.textContent = beMain;
      var beSub;
      if (monthlyBest.r.cost < oasys.r.cost) {
        beSub = '지금은 주 ' + w + '일 착용 \u2014 최저가 한달용 ' + monthlyBest.m.short + '(' + RC3.krw(monthlyBest.r.cost) + ')이 AI 1위 원데이 ' + oasys.m.short + '(' + RC3.krw(oasys.r.cost) + ')보다 ' + RC3.krw(oasys.r.cost - monthlyBest.r.cost) + ' 저렴합니다.';
      } else {
        beSub = '지금은 주 ' + w + '일 착용 \u2014 AI 1위 원데이 ' + oasys.m.short + '(' + RC3.krw(oasys.r.cost) + ')가 최저가 한달용 ' + monthlyBest.m.short + '(' + RC3.krw(monthlyBest.r.cost) + ')보다 ' + RC3.krw(monthlyBest.r.cost - oasys.r.cost) + ' 저렴합니다 (역전 전).';
      }
      elBeSub.textContent = beSub;

      var winner = s.winner;
      var aiPos = s.aiPos;
      var cond = '주 ' + w + '일 \u00B7 ' + years + '년 \u00B7 관리액 ' + (solOn ? '포함' : '제외') + (bulk90On ? ' \u00B7 토탈원 90P' : '');
      var html = '지금 조건(' + cond + '): 진짜 유지비 1위는 <b>' + winner.m.short + ' ' + RC3.krw(winner.r.cost) + '</b>. ';
      if (oasys === winner) {
        html += 'AI 추천 1위 <b>' + oasys.m.short + '</b>가 그대로 1위입니다.';
      } else {
        html += 'AI 추천 1위 <b>' + oasys.m.short + '</b>는 ' + (aiPos + 1) + '위(' + RC3.krw(oasys.r.cost) + ')로 <span class="v-red">' + RC3.krw(oasys.r.cost - winner.r.cost) + ' 더 듭니다</span>.';
        html += sameBudgetText(winner, oasys);
      }
      elVerdict.innerHTML = html;
      filter.apply();
      afterRender(data.catLabel, data, s);
    }

    elW.addEventListener('input', function () { w = parseInt(elW.value, 10); render(); RC3.syncUrl(query()); });
    elY.addEventListener('input', function () { years = parseInt(elY.value, 10); render(); RC3.syncUrl(query()); });
    elSol.addEventListener('change', function () { solOn = elSol.checked; render(); RC3.syncUrl(query()); });
    el90.addEventListener('change', function () { bulk90On = el90.checked; render(); RC3.syncUrl(query()); });
    RC3.wireShare(query);

    var saveBtn = document.getElementById('save-btn');
    if (saveBtn) {
      saveBtn.addEventListener('click', function () {
        var s = summary();
        var ok = RC3.saveCondition('contacts', s);
        var m = document.getElementById('save-msg');
        if (m) m.textContent = ok
          ? '저장했습니다 — 다음 방문 때 ' + data.catLabel + '의 [저장된 비교]에서 바로 열 수 있습니다 (' + RC3.getSaved().length + '개 저장됨).'
          : '저장(localStorage)이 차단되어 이번 방문 동안만 저장됩니다. [현재 조건 링크 공유]로 링크를 복사해 두세요.';
        RC3.renderSaved(data);
      });
    }
    RC3.renderSaved(data);
    RC3.wireSavedLists(data);
    wireDoNext(data.catLabel, data, summary);
    RC3.applyRevisit(data);

    render();
    if (bad) {
      RC3.notice('지원하지 않는 조건이 링크에 들어 있어 기본값(주 7일 \u00B7 3년 \u00B7 관리액 포함)으로 되돌렸습니다. 아래 영수증은 되돌린 조건으로 계산했습니다.');
    }
  }

  /* ==========================================================================
     첫 화면 '이번 주 바뀐 것' 요약 카드 — previous_rank·현재 데이터에서 다시 계산
     ========================================================================== */
  RC3.renderThisWeek = function (data) {
    var list = document.getElementById('tw-list');
    if (!list) return;
    var label = { cgm: 'CGM', printer: '프린터', contacts: '콘택트렌즈' };
    var moves = [];
    ['cgm', 'printer', 'contacts'].forEach(function (cat) {
      if (!data[cat] || !data[cat].models) return;
      data[cat].models.forEach(function (m) {
        var d = RC3.weekDelta(m);
        if (d !== null && d !== 0) moves.push({ cat: cat, m: m, d: d });
      });
    });
    moves.sort(function (a, b) { return Math.abs(b.d) - Math.abs(a.d); });
    var html = '';
    moves.slice(0, 10).forEach(function (x) {
      var m = x.m;
      var nm = String(m.display || m.label || m.name).split(' (')[0];
      html += '<li class="tw-move ' + (x.d > 0 ? 'tw-up' : 'tw-down') + '">'
        + '<span class="tw-delta">' + deltaText(x.d) + '</span>'
        + '<b class="tw-model">' + escHtml(nm) + '</b>'
        + '<span class="tw-ranks">' + m.prevRank + '위 \u2192 ' + m.genrankRank + '위</span>'
        + '<span class="tw-cat">' + label[x.cat] + ' ' + RC3.grLink(data[x.cat].genrankUrl, label[x.cat]) + '</span></li>';
    });
    list.innerHTML = html;
    var none = document.getElementById('tw-none');
    if (none) none.hidden = moves.length !== 0;
    var badge = document.getElementById('tw-badge');
    if (badge) {
      badge.textContent = moves.length ? ('변동 ' + moves.length + '건') : '변동 없음';
      badge.className = 'tw-badge' + (moves.length ? '' : ' tw-badge-same');
    }
    var rev = document.getElementById('tw-reversal');
    if (rev) {
      var defs = [
        ['cgm', 'CGM', function () { return cgmSummary(data.cgm, 3, false); }],
        ['printer', '프린터', function () { return printerSummary(data.printer, 100, true); }],
        ['contacts', '콘택트렌즈', function () { return contactsSummary(data.contacts, 7, 3, true, false); }]
      ];
      var parts = [], allRev = true, any = false;
      defs.forEach(function (c) {
        if (!data[c[0]] || !data[c[0]].models) return;
        var s = c[2]();
        any = true;
        if (s.aiPos > 0) {
          parts.push(c[1] + ' AI 1위 ' + String(s.ai.m.display || s.ai.m.label).split(' (')[0] + ' ' + RC3.krw(s.ai.r.cost)
            + ' vs 진짜 1위 ' + String(s.winner.m.display || s.winner.m.label).split(' (')[0] + ' ' + RC3.krw(s.winner.r.cost)
            + ' (+' + RC3.krw(s.ai.r.cost - s.winner.r.cost) + ')');
        } else {
          allRev = false;
        }
      });
      var title = (any && allRev && parts.length) ? '3년 유지비 역전은 이번 주에도 그대로' : '3년 유지비 역전 여부';
      rev.innerHTML = '<b>' + title + '</b> \u2014 ' + escHtml(parts.length ? parts.join(' \u00B7 ') : '이번 주는 AI 1위와 진짜 1위가 같은 카테고리가 있습니다.');
    }
  };

  /* ==========================================================================
     랜딩 — 첫 화면 빠른 계산기 + 저장한 내 조건 + 지난 방문 대비 변경
     ========================================================================== */
  RC3.initHome = function (data) {
    RC3.wireShare(function () { return ''; });
    RC3.week = data.week;

    var elCgmY = document.getElementById('q-cgm-year');
    var elCgmB = document.getElementById('q-cgm-bundle');
    var elPrnM = document.getElementById('q-prn-monthly');
    var elPrnD = document.getElementById('q-prn-deduct');
    var elLenW = document.getElementById('q-len-w');
    var elLenS = document.getElementById('q-len-sol');
    if (!elCgmY || !elPrnM || !elLenW) return;

    var st = {
      cgm: { y: parseInt(elCgmY.value, 10) || 3, bundle: !!elCgmB.checked },
      printer: { m: parseInt(elPrnM.value, 10) || 300, inc: !!elPrnD.checked },
      contacts: { w: parseInt(elLenW.value, 10) || 2, y: 3, sol: !!elLenS.checked, b90: false }
    };

    function setText(id, html) {
      var el = document.getElementById(id);
      if (el) el.innerHTML = html;
    }
    function quickResultHtml(s, catUrl, catLabel) {
      var txt = '진짜 1위 <b>' + escHtml(s.winner.m.label) + ' ' + RC3.krw(s.winner.r.cost) + '</b>';
      if (s.aiPos > 0) {
        txt += ' \u00B7 AI 1위 ' + escHtml(s.ai.m.label) + ' ' + RC3.krw(s.ai.r.cost) + '보다 <b>+' + RC3.krw(s.ai.r.cost - s.winner.r.cost) + '</b>';
      } else {
        txt += ' \u00B7 AI 1위와 동일';
      }
      return txt + ' ' + RC3.grLink(catUrl, catLabel);
    }
    function renderQuick() {
      var sc = cgmSummary(data.cgm, st.cgm.y, st.cgm.bundle);
      setText('q-cgm-year-out', st.cgm.y + '년');
      setText('q-cgm-res', quickResultHtml(sc, data.cgm.genrankUrl, 'CGM'));
      var g1 = document.getElementById('q-cgm-go');
      if (g1) g1.setAttribute('href', 'cgm/?' + sc.query);

      var sp = printerSummary(data.printer, st.printer.m, st.printer.inc);
      setText('q-prn-monthly-out', '월 ' + RC3.fmt(st.printer.m) + '장');
      setText('q-prn-res', quickResultHtml(sp, data.printer.genrankUrl, '프린터'));
      var g2 = document.getElementById('q-prn-go');
      if (g2) g2.setAttribute('href', 'printer/?' + sp.query);

      var sl = contactsSummary(data.contacts, st.contacts.w, st.contacts.y, st.contacts.sol, st.contacts.b90);
      setText('q-len-w-out', '주 ' + st.contacts.w + '일');
      setText('q-len-res', quickResultHtml(sl, data.contacts.genrankUrl, '콘택트렌즈'));
      var g3 = document.getElementById('q-len-go');
      if (g3) g3.setAttribute('href', 'contacts/?' + sl.query);
    }
    function syncControls() {
      elCgmY.value = String(st.cgm.y);
      elCgmB.checked = !!st.cgm.bundle;
      elPrnM.value = String(st.printer.m);
      elPrnD.checked = !!st.printer.inc;
      elLenW.value = String(st.contacts.w);
      elLenS.checked = !!st.contacts.sol;
    }
    function setMsg(t) {
      var m = document.getElementById('quick-msg');
      if (m) m.textContent = t;
    }

    elCgmY.addEventListener('input', function () { st.cgm.y = parseInt(elCgmY.value, 10); renderQuick(); });
    elCgmB.addEventListener('change', function () { st.cgm.bundle = elCgmB.checked; renderQuick(); });
    elPrnM.addEventListener('input', function () { st.printer.m = parseInt(elPrnM.value, 10); renderQuick(); });
    elPrnD.addEventListener('change', function () { st.printer.inc = elPrnD.checked; renderQuick(); });
    elLenW.addEventListener('input', function () { st.contacts.w = parseInt(elLenW.value, 10); renderQuick(); });
    elLenS.addEventListener('change', function () { st.contacts.sol = elLenS.checked; renderQuick(); });

    RC3.qsa('.quick-chip').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var cat = btn.getAttribute('data-quick');
        var p = parseQuery(btn.getAttribute('data-cond'));
        if (cat === 'cgm') { st.cgm.y = parseInt(p.y, 10) || 3; st.cgm.bundle = p.bundle === '1'; }
        else if (cat === 'printer') { st.printer.m = parseInt(p.m, 10) || 300; st.printer.inc = p.inc !== '0'; }
        else { st.contacts.w = parseInt(p.w, 10) || 2; st.contacts.y = parseInt(p.y, 10) || 3; st.contacts.sol = p.sol !== '0'; st.contacts.b90 = p.b90 === '1'; }
        syncControls();
        renderQuick();
        RC3.qsa('.quick-chip').forEach(function (b) { b.setAttribute('aria-pressed', b === btn ? 'true' : 'false'); });
        setMsg('빠른 조건 적용 \u2014 ' + btn.textContent.trim() + '. [영수증으로 \u2192]\uB97C 누르면 같은 조건의 영수증으로 이동합니다.');
      });
    });

    var quickSave = document.getElementById('quick-save');
    if (quickSave) {
      quickSave.addEventListener('click', function () {
        var sc = cgmSummary(data.cgm, st.cgm.y, st.cgm.bundle);
        var sp = printerSummary(data.printer, st.printer.m, st.printer.inc);
        var sl = contactsSummary(data.contacts, st.contacts.w, st.contacts.y, st.contacts.sol, st.contacts.b90);
        sc.cat = 'cgm'; sp.cat = 'printer'; sl.cat = 'contacts';
        RC3.saveCondition('cgm', sc);
        RC3.saveCondition('printer', sp);
        var ok = RC3.saveCondition('contacts', sl);
        RC3.renderSaved(data);
        setMsg(ok ? '세 조건을 내 비교 목록에 저장했습니다 \u2014 다음 방문 때 [저장한 내 조건으로 바로 보기]\uC5D0\uC11C \uBC14\uB85C \uC5F4 \uC218 \uC788\uC2B5\uB2C8\uB2E4.' : '저장(localStorage)이 차단되어 이번 방문 동안만 유지됩니다.');
      });
    }

    renderQuick();
    RC3.renderThisWeek(data);
    RC3.applyRevisit(data);
    RC3.renderSaved(data);
    RC3.wireSavedLists(data);
    RC3.refreshStorageNotes();

    /* 수동으로 지금 스냅샷을 변동 이력에 기록 */
    var histRec = document.getElementById('history-record');
    if (histRec) {
      histRec.addEventListener('click', function () {
        var res = RC3.recordHistory(data, true);
        RC3.renderHistory(data);
        var m = document.getElementById('history-msg');
        if (m) {
          m.textContent = res.added
            ? '지금 스냅샷 ' + res.added + '건을 변동 이력에 기록했습니다.'
            : '기록할 저장 조건이 없습니다. 먼저 조건을 저장해 주세요.';
        }
      });
    }
  };

  /* ==========================================================================
     부팅 — 로딩 스켈레톤 · 느린 응답 안내 · 오류 안내+재시도 · 빈 결과 · 정적 영수증 폴백 유지
     상태 강제 확인용: 주소 뒤 ?state=slow | error | error-once | empty
       slow       데이터 초기화를 2.6초 늦춰 1초 뒤 #slow-notice(느린 응답 안내)를 띄운다
       error      데이터 읽기 실패를 흉내 내 #load-error(재시도 버튼)를 띄운다
       error-once 첫 시도만 실패하고 [다시 시도]를 누르면 정상 초기화된다
       empty      모델 이름 필터에 없는 이름을 넣어 빈 결과 안내(#empty-state)를 띄운다
     ========================================================================== */
  function boot() {
    var page = document.body.getAttribute('data-page');
    if (!page) return;
    var loadState = document.getElementById('load-state');
    var errBox = document.getElementById('load-error');
    var errText = document.getElementById('load-error-text');
    var slowBox = document.getElementById('slow-notice');
    var retry = document.getElementById('retry-btn');
    var tries = 0;
    var state = '';
    try { state = (new URLSearchParams(location.search).get('state') || '').toLowerCase(); } catch (e) { state = ''; }
    var slowTimer = null;

    function hideLoad() {
      if (loadState) loadState.hidden = true;
      if (slowBox) slowBox.hidden = true;
      if (slowTimer) { window.clearTimeout(slowTimer); slowTimer = null; }
    }

    function applyEmptyDemo() {
      var input = document.getElementById('model-filter');
      if (!input) return;
      input.value = '없는모델xyz';
      input.dispatchEvent(new Event('input', { bubbles: true }));
    }

    function run() {
      if (loadState) loadState.hidden = false;
      if (errBox) errBox.hidden = true;
      if (slowBox) slowBox.hidden = true;
      /* 로딩이 1초를 넘기면 '응답이 평소보다 느립니다' 배너를 켠다(정상 속도면 바로 끝나 안 보인다) */
      slowTimer = window.setTimeout(function () {
        if (slowBox && (!loadState || !loadState.hidden)) slowBox.hidden = false;
      }, 1000);
      var delay = state === 'slow' ? 2600 : 0;
      /* 데이터 파싱·초기화는 다음 틱에: 느린 기기에서 로딩 스켈레톤이 먼저 보인다 */
      window.setTimeout(function () {
        try {
          if (state === 'error' || (state === 'error-once' && tries === 0)) throw new Error('simulated data load failure (?state=' + state + ')');
          if (page === 'method' || page.indexOf('q-') === 0) { hideLoad(); return; }
          var data = RC3.readData();
          if (!data) throw new Error('no data');
          if (page === 'home') {
            if (!data.cgm || !data.printer || !data.contacts) throw new Error('incomplete landing data');
            RC3.week = data.week;
            RC3.initHome(data);
          } else {
            if (!data.models || !data.models.length) throw new Error('empty models');
            RC3.week = data.week;
            if (page === 'cgm') initCGM(data);
            else if (page === 'printer') initPrinter(data);
            else if (page === 'contacts') initContacts(data);
          }
          hideLoad();
          if (state === 'empty') applyEmptyDemo();
        } catch (e) {
          hideLoad();
          var msg = 'GenRank 순위·가격 데이터(JSON)를 불러오지 못해 기본 조건(정적 영수증)을 그대로 보여드립니다.';
          if (tries > 0) msg += ' 다시 시도 ' + tries + '회 실패 \u2014 잠시 후 페이지를 새로고침해 주세요.';
          else msg += ' 아래 [다시 시도]\uB97C \uB20C\uB7EC \uB2E4\uC2DC \uBD88\uB7EC\uC640 \uBCF4\uC138\uC694.';
          if (errBox) errBox.hidden = false;
          if (errText) errText.textContent = msg;
        }
      }, delay);
    }
    if (retry) retry.addEventListener('click', function () { tries++; run(); });
    run();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
