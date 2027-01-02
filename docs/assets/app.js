/* 하이브레인 임용 알리미 · 56세 박사 적합도 대시보드
 * 데이터: 같은 폴더의 data.json (build_dashboard.py 가 생성)
 * D-day·모집 상태·KPI·차트는 열람 시점(KST) 기준으로 이 스크립트에서 다시 계산한다.
 */
(function () {
  'use strict';

  var TRACK_ORDER = ['industry', 'non_tenure', 'research', 'tenure', 'staff', 'other'];
  var TRACK_META = {
    industry:   { label: '산학·실무',       color: '#f59e0b', cls: 't-industry',  badge: 'b-industry' },
    non_tenure: { label: '비전임·초빙',     color: '#10b981', cls: 't-non_tenure', badge: 'b-non_tenure' },
    research:   { label: '연구·강의',       color: '#0ea5e9', cls: 't-research',  badge: 'b-research' },
    tenure:     { label: '일반 전임',       color: '#94a3b8', cls: 't-tenure',    badge: 'b-tenure' },
    staff:      { label: '연구원(비교수)',   color: '#cbd5e1', cls: 't-staff',     badge: 'b-staff' },
    other:      { label: '판별 불가',       color: '#e2e8f0', cls: 't-other',     badge: 'b-other' }
  };
  var LEVEL_CLASS = {
    industry: 'b-industry',
    non_tenure: 'b-non_tenure',
    research_fit: 'b-research',
    research_low: 'b-research_low',
    tenure: 'b-tenure',
    staff: 'b-staff',
    other: 'b-other'
  };
  var SCORE_BINS = [
    ['0–19', 0, 19], ['20–39', 20, 39], ['40–49', 40, 49], ['50–59', 50, 59],
    ['60–69', 60, 69], ['70–79', 70, 79], ['80–89', 80, 89], ['90–100', 90, 100]
  ];
  // [key, 축에 표시할 짧은 라벨, 툴팁용 전체 라벨]
  var BUCKET_DEFS = [
    ['closed', '마감 지남', '마감 지남'], ['d0_3', 'D-3 이내', 'D-3 이내 (오늘~3일)'],
    ['d4_7', 'D-4~7', 'D-4 ~ D-7'], ['d8_14', 'D-8~14', 'D-8 ~ D-14'],
    ['d15_30', 'D-15~30', 'D-15 ~ D-30'], ['d31_plus', 'D-31+', 'D-31 이상'],
    ['rolling', '상시·채용시까지', '상시·채용시까지'], ['unknown', '마감 미상', '마감일 미상']
  ];
  var STATUS_RANK = { open: 0, upcoming: 1, unknown: 2, closed: 3 };
  var PAGE_SIZE = 48;

  var DATA = null;
  var ROWS = [];           // 실시간 D-day/상태를 입힌 공고 목록
  var STATE = {
    q: '', track: 'all', fit: false, priority: false,
    closing: false, open: false, sort: 'reco', limit: PAGE_SIZE
  };
  var charts = {};

  // ───────── 유틸 ─────────
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function kstToday() {
    return new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10);
  }
  function dayMs(iso) { return Date.parse(iso + 'T00:00:00Z'); }
  function ddayOf(p, today) {
    if (!p.deadline) return null;
    return Math.round((dayMs(p.deadline) - dayMs(today)) / 86400000);
  }
  function liveStatusOf(p, today) {
    if (p.deadline) {
      var d = ddayOf(p, today);
      if (d < 0) return 'closed';
      if (p.start && dayMs(p.start) > dayMs(today)) return 'upcoming';
      return 'open';
    }
    if (p.deadline_note === '채용시까지' || p.deadline_note === '상시') return 'open';
    return 'unknown';
  }
  function shortDate(iso) { return iso ? String(iso).slice(5, 10) : ''; }
  function fullDate(iso) { return iso ? String(iso).slice(0, 10) : ''; }
  function pct(n, d) { return d ? (Math.round((n / d) * 1000) / 10).toFixed(1) + '%' : '0%'; }

  // ───────── 데이터 로드 ─────────
  function load() {
    fetch('data.json', { cache: 'no-store' })
      .then(function (res) {
        if (!res.ok) throw new Error('HTTP ' + res.status);
        return res.json();
      })
      .then(function (data) {
        DATA = data;
        hydrate();
        renderAll();
      })
      .catch(function (err) {
        $('#hero-meta').innerHTML = '⚠️ 데이터를 불러오지 못했습니다 (' + esc(err.message) + '). GitHub Pages 배포 후 다시 확인해 주세요.';
        $('#kpis').innerHTML = '<div class="empty-state">data.json 을 불러오지 못했습니다.</div>';
      });
  }

  function hydrate() {
    var today = kstToday();
    ROWS = (DATA.postings || []).map(function (p) {
      var liveD = ddayOf(p, today);
      var st = liveStatusOf(p, today);
      return Object.assign({}, p, { liveD: liveD, liveStatus: st });
    });
  }

  // ───────── 필터/정렬 ─────────
  function matchesQuery(p, q) {
    if (!q) return true;
    var hay = [p.title, p.university, p.track_label, p.period, (p.tags || []).join(' '), (p.synergy || []).join(' '), p.badge, p.deadline_note]
      .join(' ').toLowerCase();
    var terms = q.toLowerCase().split(/\s+/).filter(Boolean);
    for (var i = 0; i < terms.length; i++) {
      if (hay.indexOf(terms[i]) === -1) return false;
    }
    return true;
  }
  function isClosingSoon(p) {
    return p.liveStatus === 'open' && p.liveD !== null && p.liveD >= 0 && p.liveD <= 7;
  }
  function passes(p) {
    if (STATE.track !== 'all' && p.track !== STATE.track) return false;
    if (STATE.fit && !p.fit) return false;
    if (STATE.priority && !p.priority) return false;
    if (STATE.closing && !isClosingSoon(p)) return false;
    if (STATE.open && p.liveStatus !== 'open') return false;
    return matchesQuery(p, STATE.q);
  }
  function cmpReco(a, b) {
    return (STATUS_RANK[a.liveStatus] - STATUS_RANK[b.liveStatus])
      || ((a.fit ? 0 : 1) - (b.fit ? 0 : 1))
      || ((a.priority ? 0 : 1) - (b.priority ? 0 : 1))
      || (b.score - a.score)
      || ((a.liveD === null ? 9999 : a.liveD) - (b.liveD === null ? 9999 : b.liveD))
      || String(b.first_seen).localeCompare(String(a.first_seen));
  }
  function cmpScore(a, b) {
    return (b.score - a.score)
      || (STATUS_RANK[a.liveStatus] - STATUS_RANK[b.liveStatus])
      || ((a.liveD === null ? 9999 : a.liveD) - (b.liveD === null ? 9999 : b.liveD));
  }
  function cmpDeadline(a, b) {
    var ka = a.liveD === null ? (a.liveStatus === 'closed' ? 2e6 : 1e6) : (a.liveD < 0 ? 2e6 - a.liveD : a.liveD);
    var kb = b.liveD === null ? (b.liveStatus === 'closed' ? 2e6 : 1e6) : (b.liveD < 0 ? 2e6 - b.liveD : b.liveD);
    return (ka - kb) || ((b.fit ? 1 : 0) - (a.fit ? 1 : 0)) || (b.score - a.score);
  }
  function cmpRecent(a, b) {
    return String(b.first_seen).localeCompare(String(a.first_seen)) || (b.score - a.score);
  }
  function filteredRows() {
    var out = ROWS.filter(passes);
    var cmp = STATE.sort === 'score' ? cmpScore
      : STATE.sort === 'deadline' ? cmpDeadline
      : STATE.sort === 'recent' ? cmpRecent : cmpReco;
    return out.sort(cmp);
  }

  // ───────── KPI ─────────
  function computeStats() {
    var total = ROWS.length;
    var classified = ROWS.filter(function (p) { return p.track !== 'other'; });
    var fit = classified.filter(function (p) { return p.fit; });
    var priority = classified.filter(function (p) { return p.priority; });
    var industry = classified.filter(function (p) { return p.track === 'industry'; });
    var nonTenure = classified.filter(function (p) { return p.track === 'non_tenure'; });
    var closing = ROWS.filter(isClosingSoon);
    var closingFit = closing.filter(function (p) { return p.fit; });
    var open = ROWS.filter(function (p) { return p.liveStatus === 'open'; });
    var openFit = open.filter(function (p) { return p.fit; });
    var univSet = {};
    var univFitSet = {};
    ROWS.forEach(function (p) {
      if (p.university) univSet[p.university] = true;
      if (p.fit && p.university) univFitSet[p.university] = true;
    });
    return {
      total: total, classified: classified.length, unclassified: total - classified.length,
      fit: fit.length, fitRatio: classified.length ? fit.length / classified.length : 0,
      fitRatioAll: total ? fit.length / total : 0,
      priority: priority.length, industry: industry.length, nonTenure: nonTenure.length,
      researchFit: classified.filter(function (p) { return p.track === 'research' && p.fit; }).length,
      closing: closing.length, closingFit: closingFit.length,
      open: open.length, openFit: openFit.length,
      universities: Object.keys(univSet).length, universitiesFit: Object.keys(univFitSet).length
    };
  }

  function renderKpis() {
    var s = computeStats();
    var cards = [
      {
        key: 'all', cls: '', label: '전체 수집 공고', value: s.total, unit: '건',
        note: '고유 공고(중복 제거) · 판별 가능 ' + s.classified + '건 · 지금 모집 중 ' + s.open + '건',
        action: 'reset', pressed: false
      },
      {
        key: 'fit', cls: 'k-fit', label: '🎯 56세 박사 적합', value: s.fit, unit: '건',
        note: '판별 가능 대비 ' + pct(s.fit, s.classified) + ' · 전체 대비 ' + pct(s.fit, s.total) + ' · 모집 중 ' + s.openFit + '건',
        action: 'fit', pressed: STATE.fit
      },
      {
        key: 'closing', cls: 'k-close', label: '⏰ 마감 임박 (D-7 이내)', value: s.closing, unit: '건',
        note: '오늘~7일 내 마감 · 이 중 적합 ' + s.closingFit + '건',
        action: 'closing', pressed: STATE.closing
      },
      {
        key: 'priority', cls: 'k-priority', label: '🤝 산학·비전임', value: s.priority, unit: '건',
        note: '산학·실무 ' + s.industry + ' · 비전임·초빙 ' + s.nonTenure + ' · 연구·강의 적합 ' + s.researchFit,
        action: 'priority', pressed: STATE.priority
      },
      {
        key: 'univ', cls: 'k-univ', label: '🏫 수집 대학', value: s.universities, unit: '곳',
        note: '적합 공고를 보유한 대학 ' + s.universitiesFit + '곳',
        action: 'scroll-univ', pressed: false
      }
    ];
    $('#kpis').innerHTML = cards.map(function (c) {
      return '<button type="button" class="kpi ' + c.cls + '" data-kpi="' + c.action + '" aria-pressed="' + (c.pressed ? 'true' : 'false') + '">'
        + '<span class="kpi-label">' + c.label + '</span>'
        + '<span class="kpi-value">' + c.value.toLocaleString('ko-KR') + '<small>' + c.unit + '</small></span>'
        + '<span class="kpi-note">' + c.note + '</span>'
        + '</button>';
    }).join('');
    $all('#kpis .kpi').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var action = btn.getAttribute('data-kpi');
        if (action === 'reset') {
          STATE.q = ''; STATE.track = 'all'; STATE.fit = false; STATE.priority = false;
          STATE.closing = false; STATE.open = false; STATE.limit = PAGE_SIZE;
          syncControls();
        } else if (action === 'scroll-univ') {
          var el = document.getElementById('chart-universities');
          if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
          return;
        } else {
          STATE[action] = !STATE[action];
          STATE.limit = PAGE_SIZE;
          syncControls();
        }
        renderKpis(); renderList();
      });
    });
  }

  // ───────── 차트 ─────────
  var valueLabelPlugin = {
    id: 'valueLabels',
    afterDatasetsDraw: function (chart, args, opts) {
      if (!opts || !opts.enabled) return;
      var ctx = chart.ctx;
      var horizontal = chart.options.indexAxis === 'y';
      ctx.save();
      ctx.font = '700 11px ' + Chart.defaults.font.family;
      ctx.fillStyle = opts.color || '#475569';
      chart.data.datasets.forEach(function (ds, di) {
        var meta = chart.getDatasetMeta(di);
        if (meta.hidden) return;
        meta.data.forEach(function (el, i) {
          if (ds.data[i] == null) return;
          if (horizontal) {
            ctx.textAlign = 'left';
            ctx.textBaseline = 'middle';
            ctx.fillText(String(ds.data[i]), el.x + 6, el.y);
          } else {
            ctx.textAlign = 'center';
            ctx.textBaseline = 'bottom';
            ctx.fillText(String(ds.data[i]), el.x, el.y - 3);
          }
        });
      });
      ctx.restore();
    }
  };
  var centerTextPlugin = {
    id: 'centerText',
    afterDraw: function (chart, args, opts) {
      if (!opts || !opts.text) return;
      var area = chart.chartArea;
      if (!area) return;
      var x = (area.left + area.right) / 2;
      var y = (area.top + area.bottom) / 2;
      var ctx = chart.ctx;
      ctx.save();
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillStyle = '#0f172a';
      ctx.font = '800 24px ' + Chart.defaults.font.family;
      ctx.fillText(opts.text, x, y - 8);
      ctx.fillStyle = '#64748b';
      ctx.font = '600 11px ' + Chart.defaults.font.family;
      ctx.fillText(opts.sub || '', x, y + 14);
      ctx.restore();
    }
  };

  function chartDefaults() {
    if (!window.Chart) return;
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.color = '#64748b';
    Chart.defaults.borderColor = '#e2e8f0';
    Chart.register(valueLabelPlugin, centerTextPlugin);
  }

  function destroyChart(id) {
    if (charts[id]) { charts[id].destroy(); delete charts[id]; }
  }
  function chartEmpty(boxId, message) {
    var box = document.getElementById(boxId).parentNode;
    var old = box.querySelector('.chart-empty');
    if (old) old.remove();
    var div = document.createElement('div');
    div.className = 'chart-empty';
    div.textContent = message;
    box.appendChild(div);
  }

  function renderCharts() {
    if (!window.Chart) {
      $all('.chart-box').forEach(function (box) {
        box.innerHTML = '<div class="chart-empty">차트 라이브러리를 불러오지 못했습니다.</div>';
      });
      return;
    }
    var total = ROWS.length;

    // ① 트랙별 분포 (도넛)
    destroyChart('chart-tracks');
    var trackCounts = TRACK_ORDER.map(function (k) {
      return ROWS.filter(function (p) { return p.track === k; }).length;
    });
    charts['chart-tracks'] = new Chart(document.getElementById('chart-tracks'), {
      type: 'doughnut',
      data: {
        labels: TRACK_ORDER.map(function (k) { return TRACK_META[k].label; }),
        datasets: [{
          data: trackCounts,
          backgroundColor: TRACK_ORDER.map(function (k) { return TRACK_META[k].color; }),
          borderColor: '#ffffff',
          borderWidth: 2,
          hoverOffset: 6
        }]
      },
      options: {
        responsive: true, maintainAspectRatio: false, cutout: '58%',
        plugins: {
          legend: { position: 'bottom', labels: { boxWidth: 10, boxHeight: 10, usePointStyle: true, pointStyle: 'circle', padding: 12, font: { size: 11.5 } } },
          tooltip: { callbacks: { label: function (ctx) { return ' ' + ctx.label + ' ' + ctx.parsed + '건 (' + pct(ctx.parsed, total) + ')'; } } },
          centerText: { text: total.toLocaleString('ko-KR') + '건', sub: '수집 공고' }
        }
      }
    });

    // ② 마감 일정 분포 (누적 막대)
    destroyChart('chart-deadline');
    var bucketFit = {}, bucketOther = {};
    BUCKET_DEFS.forEach(function (b) { bucketFit[b[0]] = 0; bucketOther[b[0]] = 0; });
    ROWS.forEach(function (p) {
      var key = bucketKeyOf(p);
      if (p.fit) bucketFit[key]++; else bucketOther[key]++;
    });
    charts['chart-deadline'] = new Chart(document.getElementById('chart-deadline'), {
      type: 'bar',
      data: {
        labels: BUCKET_DEFS.map(function (b) { return b[1]; }),
        datasets: [
          { label: '56세 박사 적합', data: BUCKET_DEFS.map(function (b) { return bucketFit[b[0]]; }), backgroundColor: '#f59e0b', borderRadius: 5, stack: 's' },
          { label: '그 외(일반 전임·판별 불가 등)', data: BUCKET_DEFS.map(function (b) { return bucketOther[b[0]]; }), backgroundColor: '#cbd5e1', borderRadius: 5, stack: 's' }
        ]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { position: 'bottom', labels: { boxWidth: 10, boxHeight: 10, padding: 10, font: { size: 11.5 } } },
          tooltip: {
            callbacks: {
              title: function (items) { var b = BUCKET_DEFS[items[0].dataIndex]; return b ? b[2] : ''; },
              label: function (ctx) { return ' ' + ctx.dataset.label + ': ' + ctx.parsed.y + '건'; }
            }
          }
        },
        scales: {
          x: { stacked: true, grid: { display: false }, ticks: { font: { size: 10 }, maxRotation: 0, autoSkip: false } },
          y: { stacked: true, beginAtZero: true, ticks: { precision: 0, font: { size: 11 } }, grid: { color: '#eef2f7' } }
        }
      }
    });

    // ③ 상위 대학 (가로 누적 막대)
    destroyChart('chart-universities');
    var byUniv = {};
    ROWS.forEach(function (p) {
      var u = p.university || '(미상)';
      if (!byUniv[u]) byUniv[u] = { total: 0, fit: 0 };
      byUniv[u].total++;
      if (p.fit) byUniv[u].fit++;
    });
    var univRows = Object.keys(byUniv).map(function (u) {
      return { u: u, total: byUniv[u].total, fit: byUniv[u].fit, other: byUniv[u].total - byUniv[u].fit };
    }).sort(function (a, b) { return (b.total - a.total) || (b.fit - a.fit) || a.u.localeCompare(b.u); }).slice(0, 12);
    charts['chart-universities'] = new Chart(document.getElementById('chart-universities'), {
      type: 'bar',
      data: {
        labels: univRows.map(function (r) { return r.u; }),
        datasets: [
          { label: '56세 박사 적합', data: univRows.map(function (r) { return r.fit; }), backgroundColor: '#f59e0b', borderRadius: 4, stack: 'u' },
          { label: '그 외', data: univRows.map(function (r) { return r.other; }), backgroundColor: '#cbd5e1', borderRadius: 4, stack: 'u' }
        ]
      },
      options: {
        indexAxis: 'y', responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { position: 'bottom', labels: { boxWidth: 10, boxHeight: 10, padding: 10, font: { size: 11.5 } } },
          tooltip: { callbacks: { label: function (ctx) { return ' ' + ctx.dataset.label + ': ' + ctx.parsed.x + '건'; } } }
        },
        scales: {
          x: { stacked: true, beginAtZero: true, ticks: { precision: 0, font: { size: 11 } }, grid: { color: '#eef2f7' } },
          y: { stacked: true, grid: { display: false }, ticks: { font: { size: 11.5 } } }
        }
      }
    });

    // ④-a 적합도 분포 (판별 가능 공고만)
    destroyChart('chart-scores');
    var classified = ROWS.filter(function (p) { return p.track !== 'other'; });
    var hist = SCORE_BINS.map(function (b) {
      return classified.filter(function (p) { return p.score >= b[1] && p.score <= b[2]; }).length;
    });
    var histColors = ['#e2e8f0', '#e2e8f0', '#cbd5e1', '#bae6fd', '#6ee7b7', '#34d399', '#fbbf24', '#f59e0b'];
    charts['chart-scores'] = new Chart(document.getElementById('chart-scores'), {
      type: 'bar',
      data: {
        labels: SCORE_BINS.map(function (b) { return b[0]; }),
        datasets: [{ label: '공고 수', data: hist, backgroundColor: histColors, borderRadius: 5 }]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: function (ctx) { return ' ' + ctx.parsed.y + '건'; } } },
          valueLabels: { enabled: true, color: '#475569' }
        },
        scales: {
          x: { grid: { display: false }, ticks: { font: { size: 11 } }, title: { display: true, text: '적합도 점수 구간', font: { size: 11 } } },
          y: { beginAtZero: true, ticks: { precision: 0, font: { size: 11 } }, grid: { color: '#eef2f7' } }
        }
      }
    });

    // ④-b 전공 키워드 히트
    destroyChart('chart-synergy');
    var syn = {};
    ROWS.forEach(function (p) { (p.synergy || []).forEach(function (t) { syn[t] = (syn[t] || 0) + 1; }); });
    var synRows = Object.keys(syn).map(function (t) { return { t: t, c: syn[t] }; })
      .sort(function (a, b) { return (b.c - a.c) || a.t.localeCompare(b.t); });
    if (!synRows.length) {
      chartEmpty('chart-synergy', '수집된 제목에서 전공 시너지 키워드가 아직 발견되지 않았습니다.');
      return;
    }
    charts['chart-synergy'] = new Chart(document.getElementById('chart-synergy'), {
      type: 'bar',
      data: {
        labels: synRows.map(function (r) { return r.t; }),
        datasets: [{ label: '언급 공고 수', data: synRows.map(function (r) { return r.c; }), backgroundColor: '#0ea5e9', borderRadius: 5 }]
      },
      options: {
        indexAxis: 'y', responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: function (ctx) { return ' ' + ctx.parsed.x + '건'; } } },
          valueLabels: { enabled: true, color: '#0369a1' }
        },
        scales: {
          x: { beginAtZero: true, suggestedMax: Math.max.apply(null, synRows.map(function (r) { return r.c; })) + 1, ticks: { precision: 0, font: { size: 11 } }, grid: { color: '#eef2f7' } },
          y: { grid: { display: false }, ticks: { font: { size: 12 } } }
        }
      }
    });
  }

  function bucketKeyOf(p) {
    if (p.liveD !== null && p.liveD !== undefined) {
      if (p.liveD < 0) return 'closed';
      if (p.liveD <= 3) return 'd0_3';
      if (p.liveD <= 7) return 'd4_7';
      if (p.liveD <= 14) return 'd8_14';
      if (p.liveD <= 30) return 'd15_30';
      return 'd31_plus';
    }
    if (p.deadline_note === '채용시까지' || p.deadline_note === '상시') return 'rolling';
    return 'unknown';
  }

  // ───────── 공고 카드 ─────────
  function ddayChip(p) {
    if (p.deadline) {
      if (p.liveStatus === 'closed') return { text: '마감 (D+' + Math.abs(p.liveD) + ')', cls: 'dd-closed' };
      if (p.liveStatus === 'upcoming') return { text: 'D-' + p.liveD + ' · ' + shortDate(p.start) + ' 시작', cls: 'dd-upcoming' };
      if (p.liveD === 0) return { text: 'D-DAY · 오늘 마감', cls: 'dd-urgent' };
      if (p.liveD <= 3) return { text: 'D-' + p.liveD + ' · 마감 임박', cls: 'dd-urgent' };
      if (p.liveD <= 7) return { text: 'D-' + p.liveD, cls: 'dd-soon' };
      return { text: 'D-' + p.liveD, cls: 'dd-normal' };
    }
    if (p.liveStatus === 'open') return { text: p.deadline_note || '상시', cls: 'dd-rolling' };
    var note = p.deadline_note && p.deadline_note !== '모집기간 미상' ? p.deadline_note : '마감일 미상';
    return { text: note, cls: 'dd-unknown' };
  }
  function scoreClass(p) {
    if (p.score >= 70) return 's-high';
    if (p.score >= 50) return 's-mid';
    return 's-low';
  }
  function postingCard(p) {
    var meta = TRACK_META[p.track] || TRACK_META.other;
    var levelCls = LEVEL_CLASS[p.level_key] || meta.badge;
    var chip = ddayChip(p);
    var titleHtml = p.title
      ? '<a href="' + esc(p.url) + '" target="_blank" rel="noopener">' + esc(p.title) + ' →</a>'
      : '<a href="' + esc(p.url) + '" target="_blank" rel="noopener">제목 미수집 — 하이브레인 원문 보기 →</a>';
    var tags = [];
    (p.tags || []).forEach(function (t) { tags.push('<span class="tag tag-signal">' + esc(t) + '</span>'); });
    (p.synergy || []).forEach(function (t) { tags.push('<span class="tag tag-synergy">' + esc(t) + '</span>'); });
    if (!tags.length) tags.push('<span class="tag tag-reason">' + esc(meta.label) + '</span>');
    var period = p.period ? esc(p.period) : '모집기간 미상';
    return '<article class="posting ' + meta.cls + (p.liveStatus === 'closed' ? ' is-closed' : '') + '">'
      + '<div class="posting-top">'
      + '<span class="badge ' + levelCls + '">' + esc(p.badge) + '</span>'
      + '<span class="score ' + scoreClass(p) + '" title="' + esc(p.reason) + '">' + p.score + '<small>점</small></span>'
      + '</div>'
      + '<h3 class="posting-title">' + titleHtml + '</h3>'
      + '<p class="posting-meta"><span class="univ">🎓 ' + esc(p.university || '대학 미상') + '</span>'
      + '<span>🗓 ' + period + '</span>'
      + '<span>' + esc(meta.label) + ' 트랙</span></p>'
      + '<div class="tags">' + tags.join('') + '</div>'
      + '<p class="reason">' + esc(p.reason) + '</p>'
      + '<div class="posting-foot">'
      + '<span class="dday ' + chip.cls + '">' + esc(chip.text) + '</span>'
      + '<span class="seen">최초 ' + esc(fullDate(p.first_seen)) + ' · 최근 ' + esc(fullDate(p.last_seen)) + '</span>'
      + '</div>'
      + '</article>';
  }

  function renderList() {
    var rows = filteredRows();
    var shown = rows.slice(0, STATE.limit);
    var box = $('#postings');
    if (!rows.length) {
      box.innerHTML = '<div class="empty-state">조건에 맞는 공고가 없습니다. 필터를 초기화해 보세요.</div>';
    } else {
      box.innerHTML = shown.map(postingCard).join('');
    }
    var meta = $('#list-meta');
    if (meta) {
      meta.innerHTML = '<span><b>' + rows.length.toLocaleString('ko-KR') + '건</b> 표시 중 (전체 ' + ROWS.length.toLocaleString('ko-KR') + '건'
        + (shown.length < rows.length ? ' · 현재 ' + shown.length + '건 렌더링' : '') + ')</span>'
        + '<button type="button" class="link-btn" id="reset-filters">필터 초기화</button>';
      var reset = $('#reset-filters');
      if (reset) reset.addEventListener('click', function () {
        STATE.q = ''; STATE.track = 'all'; STATE.fit = false; STATE.priority = false;
        STATE.closing = false; STATE.open = false; STATE.sort = 'reco'; STATE.limit = PAGE_SIZE;
        syncControls(); renderKpis(); renderList();
      });
    }
    var more = $('#load-more');
    if (more) {
      more.style.display = shown.length < rows.length ? '' : 'none';
      more.textContent = '더 보기 (' + Math.min(PAGE_SIZE, rows.length - shown.length) + '건)';
    }
  }

  // ───────── 컨트롤 ─────────
  function syncControls() {
    var q = $('#search');
    if (q && q.value !== STATE.q) q.value = STATE.q;
    var track = $('#track-filter');
    if (track && track.value !== STATE.track) track.value = STATE.track;
    var sort = $('#sort-filter');
    if (sort && sort.value !== STATE.sort) sort.value = STATE.sort;
    $all('.toggle').forEach(function (btn) {
      var key = btn.getAttribute('data-toggle');
      btn.setAttribute('aria-pressed', STATE[key] ? 'true' : 'false');
    });
  }

  function bindControls() {
    var q = $('#search');
    var timer = null;
    q.addEventListener('input', function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        STATE.q = q.value.trim();
        STATE.limit = PAGE_SIZE;
        renderList();
      }, 120);
    });
    $('#track-filter').addEventListener('change', function (e) {
      STATE.track = e.target.value;
      STATE.limit = PAGE_SIZE;
      renderList();
    });
    $('#sort-filter').addEventListener('change', function (e) {
      STATE.sort = e.target.value;
      STATE.limit = PAGE_SIZE;
      renderList();
    });
    $all('.toggle').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var key = btn.getAttribute('data-toggle');
        STATE[key] = !STATE[key];
        STATE.limit = PAGE_SIZE;
        syncControls();
        renderKpis();
        renderList();
      });
    });
    $('#load-more').addEventListener('click', function () {
      STATE.limit += PAGE_SIZE;
      renderList();
    });
  }

  function fillTrackOptions() {
    var sel = $('#track-filter');
    var counts = {};
    ROWS.forEach(function (p) { counts[p.track] = (counts[p.track] || 0) + 1; });
    sel.innerHTML = '<option value="all">트랙: 전체 (' + ROWS.length + ')</option>'
      + TRACK_ORDER.map(function (k) {
        return '<option value="' + k + '">트랙: ' + TRACK_META[k].label + ' (' + (counts[k] || 0) + ')</option>';
      }).join('');
  }

  // ───────── 규칙 패널 ─────────
  function renderRules() {
    var rules = DATA.rules;
    if (!rules) return;
    var tr = rules.tracks.map(function (t) {
      return '<tr><td>' + esc(t.label) + (t.priority ? ' <span class="badge b-industry">우선 적합</span>' : '') + '</td>'
        + '<td>' + esc(t.note) + '<div class="code-chips">'
        + (t.terms || []).map(function (k) { return '<span class="code-chip">' + esc(k) + '</span>'; }).join('')
        + '</div></td></tr>';
    }).join('');
    var sc = rules.scoring;
    var html = ''
      + '<p><b>타겟 프로필</b> · ' + esc(rules.target_profile) + '</p>'
      + '<h3>트랙 분류 규칙 (제목 키워드 매칭 · 위에서부터 먼저 일치하는 트랙)</h3>'
      + '<div class="table-scroll"><table class="rules-table"><thead><tr><th>트랙</th><th>판정 키워드와 비고</th></tr></thead><tbody>' + tr + '</tbody></table></div>'
      + '<h3>전공/경력 시너지 키워드</h3>'
      + '<div class="code-chips">' + rules.synergy_terms.map(function (k) { return '<span class="code-chip">' + esc(k) + '</span>'; }).join('') + '</div>'
      + '<h3>적합도 점수 공식</h3>'
      + '<p>' + esc(sc.formula) + '</p>'
      + '<ul>'
      + '<li>트랙별 기본점수: 산학·실무 ' + sc.base_scores.industry + ' · 비전임·초빙 ' + sc.base_scores.non_tenure + ' · 연구·강의 ' + sc.base_scores.research + ' · 일반 전임 ' + sc.base_scores.tenure + ' · 연구원(비교수) ' + sc.base_scores.staff + '</li>'
      + '<li>우선 신호(비전임·겸임·초빙교수·산학·연구교수 등) 1개당 +' + sc.senior_signal_bonus_per_hit + ' (최대 +' + sc.senior_signal_bonus_cap + ')</li>'
      + '<li>전공 시너지 1개당 +' + sc.synergy_bonus_per_hit + ' (최대 +' + sc.synergy_bonus_cap + ')</li>'
      + '<li>강사 단독은 -' + sc.lecturer_penalty + '점</li>'
      + '<li><b>적합 판정</b>: ' + esc(sc.fit_rule) + '</li>'
      + '<li><b>산학·비전임(최우선)</b>: ' + esc(sc.priority_rule) + '</li>'
      + '</ul>'
      + '<h3>데이터 출처와 한계</h3>'
      + '<ul>'
      + '<li>데이터는 이 저장소의 GitHub Issue 알림 이력(실제 수집분)과 <code>data/postings.json</code> 아카이브뿐입니다. 가짜·샘플 수치는 없습니다.</li>'
      + '<li>하이브레인 채용 고유번호(<code>/recruits/{id}</code>) 기준으로 중복을 제거한 고유 공고 ' + ROWS.length.toLocaleString('ko-KR') + '건입니다.</li>'
      + '<li>제목이 수집되지 않은 과거 공고 ' + ROWS.filter(function (p) { return p.track === 'other'; }).length.toLocaleString('ko-KR') + '건은 판별 불가로 전체 집계에만 포함하고 적합 비율 계산에서는 제외했습니다.</li>'
      + '<li>D-Day와 모집 상태는 페이지를 여는 시점(KST) 기준으로 계산합니다. 모집기간이 "오늘마감/내일마감"이던 공고는 마지막 감지일 기준으로 마감일을 환산했습니다.</li>'
      + '<li>공고 본문 자격요건(박사 학위·연령·임용 조건 등)은 수집하지 않으므로, 제목 키워드 기반 점수는 1차 필터로만 활용하고 지원 전 하이브레인 원문을 확인해야 합니다.</li>'
      + '</ul>';
    $('#rules-body').innerHTML = html;
  }

  // ───────── 전체 렌더 ─────────

  // ⑥ 월별 공고 추이(모집 시작월 × 트랙) · ⑦ 대학 × 트랙 구성표 — ROWS(data.json postings)만 사용
  function renderTrendViews() {
    var note = document.getElementById('chart-months-note');
    var byMonth = {}, noStart = 0;
    ROWS.forEach(function (p) {
      var m = /^\d{4}-\d{2}/.test(p.start || '') ? p.start.slice(0, 7) : null;
      if (!m) { noStart++; return; }
      byMonth[m] = byMonth[m] || {};
      byMonth[m][p.track] = (byMonth[m][p.track] || 0) + 1;
    });
    var keys = Object.keys(byMonth).sort();
    var months = [];
    if (keys.length) {
      var y = +keys[0].slice(0, 4), mo = +keys[0].slice(5, 7);
      var last = keys[keys.length - 1];
      for (var guard = 0; guard < 240; guard++) {
        var k = y + '-' + (mo < 10 ? '0' : '') + mo;
        months.push(k);
        if (k === last) break;
        mo++; if (mo > 12) { mo = 1; y++; }
      }
    }
    var dated = ROWS.length - noStart;
    if (note) note.textContent = '시작일이 있는 공고 ' + dated.toLocaleString('ko-KR') + '건 · 시작일 미상 ' + noStart + '건은 제외'
      + (months.length ? ' · 범위 ' + months[0] + ' ~ ' + months[months.length - 1] : '') + ' (산출: data.json postings.start)';
    if (window.Chart && document.getElementById('chart-months')) {
      destroyChart('chart-months');
      if (!months.length) {
        chartEmpty('chart-months', '시작일이 있는 공고가 아직 없습니다.');
      } else {
        charts['chart-months'] = new Chart(document.getElementById('chart-months'), {
          type: 'bar',
          data: {
            labels: months.map(function (m) { return m.slice(2).replace('-', '.'); }),
            datasets: TRACK_ORDER.map(function (t) {
              return {
                label: TRACK_META[t].label,
                data: months.map(function (m) { return (byMonth[m] && byMonth[m][t]) || 0; }),
                backgroundColor: TRACK_META[t].color, borderRadius: 3, stack: 'm'
              };
            })
          },
          options: {
            responsive: true, maintainAspectRatio: false,
            plugins: {
              legend: { position: 'bottom', labels: { boxWidth: 12, font: { size: 11 } } },
              tooltip: {
                mode: 'index', intersect: false,
                filter: function (item) { return item.parsed.y > 0; },
                callbacks: {
                  title: function (items) { return months[items[0].dataIndex] + ' 시작 공고'; },
                  label: function (ctx) { return ' ' + ctx.dataset.label + ': ' + ctx.parsed.y + '건'; },
                  footer: function (items) {
                    var m = months[items[0].dataIndex], n = 0;
                    Object.keys(byMonth[m] || {}).forEach(function (t) { n += byMonth[m][t]; });
                    return '합계 ' + n + '건';
                  }
                }
              }
            },
            scales: {
              x: { stacked: true, grid: { display: false }, ticks: { font: { size: 11 }, maxRotation: 0, autoSkip: true } },
              y: { stacked: true, beginAtZero: true, ticks: { precision: 0 }, grid: { color: '#eef2f7' } }
            }
          },
          plugins: [{
            id: 'monthTotals',
            afterDatasetsDraw: function (chart) {
              var ctx = chart.ctx, top = chart.data.datasets.length - 1;
              ctx.save(); ctx.font = '700 11px ' + Chart.defaults.font.family; ctx.fillStyle = '#334155'; ctx.textAlign = 'center';
              chart.data.labels.forEach(function (_, i) {
                var n = 0, yTop = null;
                chart.data.datasets.forEach(function (ds, di) {
                  if (!chart.isDatasetVisible(di)) return;
                  n += ds.data[i] || 0;
                  var el = chart.getDatasetMeta(di).data[i];
                  if (el && (ds.data[i] || 0) > 0 && (yTop === null || el.y < yTop)) yTop = el.y;
                });
                var x = chart.getDatasetMeta(top).data[i];
                if (n && x && yTop !== null) ctx.fillText(String(n), x.x, yTop - 4);
              });
              ctx.restore();
            }
          }]
        });
      }
    }

    // ⑦ 대학 × 트랙
    var box = document.getElementById('univ-track-matrix');
    if (!box) return;
    var byUniv = {};
    ROWS.forEach(function (p) {
      var u = p.university || '대학 미상';
      var r = byUniv[u] = byUniv[u] || { u: u, total: 0, fit: 0, t: {} };
      r.total++; if (p.fit) r.fit++;
      r.t[p.track] = (r.t[p.track] || 0) + 1;
    });
    var rows = Object.keys(byUniv).map(function (u) { return byUniv[u]; })
      .sort(function (a, b) { return (b.total - a.total) || (b.fit - a.fit) || a.u.localeCompare(b.u); }).slice(0, 12);
    if (!rows.length) { box.innerHTML = '<p class="chart-note">표시할 공고가 없습니다.</p>'; return; }
    var max = 1;
    rows.forEach(function (r) { TRACK_ORDER.forEach(function (t) { max = Math.max(max, r.t[t] || 0); }); });
    var head = '<tr><th scope="col">대학</th>' + TRACK_ORDER.map(function (t) {
      return '<th scope="col"><span class="ut-key" style="background:' + TRACK_META[t].color + '"></span>' + esc(TRACK_META[t].label) + '</th>';
    }).join('') + '<th scope="col">합계</th><th scope="col">⭐ 적합</th></tr>';
    var body = rows.map(function (r) {
      return '<tr><th scope="row" title="' + esc(r.u) + '">' + esc(r.u) + '</th>' + TRACK_ORDER.map(function (t) {
        var n = r.t[t] || 0, a = n / max;
        var c = t === 'tenure' || t === 'staff' || t === 'other' ? '#475569' : TRACK_META[t].color;
        return '<td class="' + (a > 0.55 ? 'hot' : '') + '" style="--a:' + a.toFixed(3) + ';--c:' + c + '" title="' + esc(r.u) + ' · ' + esc(TRACK_META[t].label) + ' ' + n + '건">' + (n || '') + '</td>';
      }).join('') + '<td class="ut-sum">' + r.total + '</td><td class="ut-fit">' + (r.fit || '–') + '</td></tr>';
    }).join('');
    box.innerHTML = '<table class="ut-table"><caption class="chart-note" style="caption-side:bottom;text-align:left">산출: data.json postings의 university × track 건수 (전체 ' + ROWS.length + '건 중 상위 12개 대학)</caption><thead>' + head + '</thead><tbody>' + body + '</tbody></table>';
  }

  // Accessible table view of the existing chart data, not a new classification.
  function renderChartDataTables() {
    ['chart-tracks', 'chart-deadline', 'chart-universities', 'chart-scores', 'chart-synergy', 'chart-months'].forEach(function (id) {
      var container = document.getElementById(id + '-table');
      if (!container) return;
      container.textContent = '';
      var chart = charts[id];
      if (!chart || !chart.data || !chart.data.labels.length) {
        var empty = document.createElement('p');
        empty.textContent = '표시 가능한 차트 데이터가 없습니다. 원본 JSON 및 수집 기준을 확인하세요.';
        container.appendChild(empty);
        return;
      }
      var table = document.createElement('table');
      var caption = document.createElement('caption');
      caption.textContent = '차트에 표시된 실제 수치 (건)';
      table.appendChild(caption);
      var thead = document.createElement('thead');
      var tr = document.createElement('tr');
      function cell(tag, value, row, scope) {
        var el = document.createElement(tag);
        el.textContent = value == null ? '미확인' : String(value);
        if (scope) el.setAttribute('scope', scope);
        row.appendChild(el);
      }
      cell('th', '구분', tr, 'col');
      chart.data.datasets.forEach(function (set) { cell('th', set.label || '공고 수', tr, 'col'); });
      thead.appendChild(tr);
      table.appendChild(thead);
      var body = document.createElement('tbody');
      chart.data.labels.forEach(function (label, i) {
        var row = document.createElement('tr');
        cell('th', label, row, 'row');
        chart.data.datasets.forEach(function (set) { cell('td', set.data[i], row); });
        body.appendChild(row);
      });
      table.appendChild(body);
      container.appendChild(table);
    });
  }

  function renderAll() {
    var src = DATA.source || {};
    var s = computeStats();
    $('#hero-meta').innerHTML = '데이터 생성 <b>' + esc(String(DATA.generated_at || '').replace('T', ' ').slice(0, 16)) + '</b> · '
      + '수집 공고 <b>' + s.total.toLocaleString('ko-KR') + '건</b> · '
      + '판별 가능 <b>' + s.classified + '건</b> · '
      + '<a href="' + esc(src.repo_url || '#') + '" target="_blank" rel="noopener" style="color:#fff;text-decoration:underline;">저장소</a> · '
      + 'D-Day는 오늘(KST) 기준 실시간 계산';
    fillTrackOptions();
    syncControls();
    renderKpis();
    renderCharts();
    renderTrendViews();
    renderChartDataTables();
    renderRules();
    renderList();
    var foot = $('#foot-updated');
    if (foot) foot.textContent = '마지막 데이터 생성: ' + String(DATA.generated_at || '').replace('T', ' ').slice(0, 19) + ' (KST)';
  }

  document.addEventListener('DOMContentLoaded', function () {
    chartDefaults();
    bindControls();
    load();
  });
})();
