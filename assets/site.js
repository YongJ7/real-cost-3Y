/* ==========================================================================
   고른 뒤 3년: 진짜 유지비 1위 — 인터랙티브 영수증 스크립트
   모든 페이지는 JS 없이도 기본 조건 영수증(정적 HTML)이 그대로 보입니다.
   JS는 조건(기간·출장량·착용일수·토글)에 따라 숫자와 순위만 다시 계산합니다.
   ========================================================================== */
(function () {
  'use strict';

  var RC3 = {};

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

  /* ==========================================================================
     CGM (연속혈당측정기)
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

    elYears.value = String(years);
    elBundle.checked = bundle;

    function query() {
      return 'y=' + years + (bundle ? '&bundle=1' : '');
    }

    function render() {
      var days = years * 365;
      var list = data.models.map(function (m) { return { m: m, r: cgmCalc(m, years, bundle) }; });
      var ordered = rankByCost(list);
      ordered.forEach(function (item, i) {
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
      insAdult.forEach(function (x) { x.textContent = RC3.krw(days * data.insurance.adult); });
      insMinor.forEach(function (x) { x.textContent = RC3.krw(days * data.insurance.minor); });
      insLabels.forEach(function (x) { x.textContent = years + '년(' + RC3.fmt(days) + '일)'; });

      var winner = ordered[0];
      var aiPos = 0;
      for (var i = 0; i < ordered.length; i++) {
        if (ordered[i].m.genrankRank === 1) { aiPos = i; break; }
      }
      var ai = ordered[aiPos];
      var html = '지금 조건(' + years + '년 \u00B7 꾸러미 ' + (bundle ? '적용' : '미적용') + '): 진짜 유지비 1위는 <b>' + winner.m.display + ' ' + RC3.krw(winner.r.cost) + '</b>. ';
      if (ai === winner) {
        html += 'AI 추천 1위 <b>' + ai.m.display + '</b>가 그대로 1위입니다.';
      } else {
        html += 'AI 추천 1위 <b>' + ai.m.display + '</b>은 ' + (aiPos + 1) + '위(' + RC3.krw(ai.r.cost) + ')로 <span class="v-red">' + RC3.krw(ai.r.cost - winner.r.cost) + ' 더 듭니다</span>.';
      }
      if (winner.m.unverified) {
        html += ' 1위 금액에는 별도·미확인 비용이 있어 실제 지출은 더 큽니다.';
      }
      elVerdict.innerHTML = html;
    }

    elYears.addEventListener('input', function () { years = parseInt(elYears.value, 10); render(); RC3.syncUrl(query()); });
    elBundle.addEventListener('change', function () { bundle = elBundle.checked; render(); RC3.syncUrl(query()); });
    RC3.wireShare(query);

    render();
    if (bad) {
      RC3.notice('지원하지 않는 조건이 링크에 들어 있어 기본값(3년 · 꾸러미 미적용)으로 되돌렸습니다. 아래 영수증은 되돌린 조건으로 계산했습니다.');
    }
  }

  /* ==========================================================================
     프린터
     ========================================================================== */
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

    elMonthly.value = String(monthly);
    elDeduct.checked = deduct;

    function query() { return 'm=' + monthly + '&inc=' + (deduct ? '1' : '0'); }

    function render() {
      var list = data.models.map(function (m) { return { m: m, r: printerCalc(m, monthly, deduct) }; });
      var ordered = list.slice().sort(function (a, b) {
        if (a.r.cost !== b.r.cost) return a.r.cost - b.r.cost;
        return a.m.genrankRank - b.m.genrankRank;
      });
      ordered.forEach(function (item, i) {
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
      presets.forEach(function (b) {
        b.setAttribute('aria-pressed', String(parseInt(b.getAttribute('data-preset'), 10) === monthly));
      });

      var winner = ordered[0];
      var aiBest = ordered.slice().sort(function (a, b) { return a.m.genrankRank - b.m.genrankRank; })[0];
      var aiPos = ordered.indexOf(aiBest);
      var html = '지금 조건(월 ' + RC3.fmt(monthly) + '장 \u00B7 동봉 잉크 ' + (deduct ? '차감' : '미차감') + '): 진짜 유지비 1위는 <b>' + winner.m.display + ' ' + RC3.krw(winner.r.cost) + '</b>. ';
      if (aiBest === winner) {
        html += 'AI 추천 최상위 문서 프린터 <b>' + aiBest.m.display + '</b>가 그대로 1위입니다.';
      } else {
        html += 'AI 추천 최상위 문서 프린터 <b>' + aiBest.m.display + '(AI #' + aiBest.m.genrankRank + ')</b>은 ' + (aiPos + 1) + '위(' + RC3.krw(aiBest.r.cost) + ')로 <span class="v-red">' + RC3.krw(aiBest.r.cost - winner.r.cost) + ' 더 듭니다</span>. AI 추천 #' + winner.m.genrankRank + ' 모델이 1위입니다.';
      }
      elVerdict.innerHTML = html;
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

    render();
    if (bad) {
      RC3.notice('지원하지 않는 조건이 링크에 들어 있어 기본값(월 100장 \u00B7 동봉 잉크 차감)으로 되돌렸습니다. 아래 영수증은 되돌린 조건으로 계산했습니다.');
    }
  }

  /* ==========================================================================
     콘택트렌즈
     ========================================================================== */
  function lensCalc(m, w, years, solOn, bulk90On) {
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
    var solCost = solOn ? bottles * 5000 : 0;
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
  function lensFormula(m, r, solOn) {
    if (m.replacement === 'daily') {
      return '착용 ' + RC3.trimNum(r.wornDays) + '일 \u00D7 양안 2개 = ' + RC3.trimNum(r.lenses) + '개 \u00F7 ' + r.packSize + '매 \u2192 ' + r.packs + '팩 \u00D7 ' + RC3.krw(r.price) + ' = ' + RC3.krw(r.cost);
    }
    var s = r.months + '개월 \u00D7 양안 2개 = ' + r.lenses + '개 \u00F7 ' + r.packSize + '매 \u2192 ' + r.packs + '팩 \u00D7 ' + RC3.krw(r.price) + ' = ' + RC3.krw(r.lensCost);
    if (solOn) s += ' + 관리액 ' + r.bottles + '병 \u00D7 ' + RC3.krw(5000) + ' = ' + RC3.krw(r.solCost);
    else s += ' (관리액 미포함)';
    s += ' = ' + RC3.krw(r.cost);
    return s;
  }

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

    elW.value = String(w);
    elY.value = String(years);
    elSol.checked = solOn;
    el90.checked = bulk90On;

    function query() { return 'w=' + w + '&y=' + years + '&sol=' + (solOn ? '1' : '0') + '&b90=' + (bulk90On ? '1' : '0'); }

    function render() {
      var days = years * 365;
      var list = data.models.map(function (m) { return { m: m, r: lensCalc(m, w, years, solOn, bulk90On) }; });
      var ordered = list.slice().sort(function (a, b) {
        if (a.r.cost !== b.r.cost) return a.r.cost - b.r.cost;
        return a.m.genrankRank - b.m.genrankRank;
      });
      ordered.forEach(function (item, i) {
        var el = ledger.querySelector('.ledger-item[data-model="' + item.m.id + '"]');
        if (!el) return;
        RC3.setRank(el, i);
        RC3.set(el, 'tco', RC3.krw(item.r.cost));
        RC3.set(el, 'per', '하루 ' + RC3.krw(Math.round(item.r.cost / days)));
        var t = lensTexts(item.m, item.r, solOn);
        RC3.set(el, 'qty', t.qty);
        RC3.set(el, 'unit', t.unit);
        RC3.set(el, 'formula', lensFormula(item.m, item.r, solOn));
        ledger.appendChild(el);
      });

      elWOut.textContent = '주 ' + w + '일 착용' + (w === 7 ? ' (매일)' : '');
      elYOut.textContent = years + '년 \u00B7 ' + RC3.fmt(days) + '일';

      /* 손익분기: AI 1위 원데이(오아시스) vs 최저가 한달용 */
      var oasys = null, monthlyBest = null;
      list.forEach(function (it) {
        if (it.m.genrankRank === 1) oasys = it;
        if (it.m.replacement === 'monthly' && (!monthlyBest || it.r.cost < monthlyBest.r.cost)) monthlyBest = it;
      });
      var full = lensCalc(oasys.m, 7, years, solOn, false);
      var wStar = monthlyBest.r.cost / full.cost * 7;
      var beMain;
      if (monthlyBest.r.cost >= full.cost) {
        beMain = '주 7일을 모두 착용해도 AI 1위 원데이(' + oasys.m.short + ')가 더 저렴합니다 — 손익분기 역전은 없습니다.';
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

      var winner = ordered[0];
      var aiPos = ordered.indexOf(oasys);
      var cond = '주 ' + w + '일 \u00B7 ' + years + '년 \u00B7 관리액 ' + (solOn ? '포함' : '제외') + (bulk90On ? ' \u00B7 토탈원 90P' : '');
      var html = '지금 조건(' + cond + '): 진짜 유지비 1위는 <b>' + winner.m.short + ' ' + RC3.krw(winner.r.cost) + '</b>. ';
      if (oasys === winner) {
        html += 'AI 추천 1위 <b>' + oasys.m.short + '</b>가 그대로 1위입니다.';
      } else {
        html += 'AI 추천 1위 <b>' + oasys.m.short + '</b>는 ' + (aiPos + 1) + '위(' + RC3.krw(oasys.r.cost) + ')로 <span class="v-red">' + RC3.krw(oasys.r.cost - winner.r.cost) + ' 더 듭니다</span>.';
      }
      elVerdict.innerHTML = html;
    }

    elW.addEventListener('input', function () { w = parseInt(elW.value, 10); render(); RC3.syncUrl(query()); });
    elY.addEventListener('input', function () { years = parseInt(elY.value, 10); render(); RC3.syncUrl(query()); });
    elSol.addEventListener('change', function () { solOn = elSol.checked; render(); RC3.syncUrl(query()); });
    el90.addEventListener('change', function () { bulk90On = el90.checked; render(); RC3.syncUrl(query()); });
    RC3.wireShare(query);

    render();
    if (bad) {
      RC3.notice('지원하지 않는 조건이 링크에 들어 있어 기본값(주 7일 \u00B7 3년 \u00B7 관리액 포함)으로 되돌렸습니다. 아래 영수증은 되돌린 조건으로 계산했습니다.');
    }
  }

  /* ==========================================================================
     메인
     ========================================================================== */
  function initHome() {
    RC3.wireShare(function () { return ''; });
  }

  /* ==========================================================================
     부팅 — 데이터 로드 실패·계산 오류 시 친절한 영수증 안내 박스 + 정적 폴백 유지
     ========================================================================== */
  function boot() {
    var page = document.body.getAttribute('data-page');
    if (page === 'home') { initHome(); return; }
    var inits = { cgm: initCGM, printer: initPrinter, contacts: initContacts };
    var init = inits[page];
    if (!init) return;
    var data;
    try {
      data = RC3.readData();
      if (!data || !data.models || !data.models.length) throw new Error('empty data');
    } catch (e) {
      RC3.notice('영수증 데이터를 불러오지 못해 기본 조건(정적 영수증)을 그대로 보여드립니다. 페이지를 새로고침하거나 잠시 후 다시 시도해 주세요.');
      return;
    }
    try {
      init(data);
    } catch (e) {
      RC3.notice('조건을 계산하는 중 문제가 생겨 기본 조건(정적 영수증)을 그대로 보여드립니다. 페이지를 새로고침해 주세요.');
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
