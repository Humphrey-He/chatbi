const questionInput = document.querySelector('#question');
const askForm = document.querySelector('#ask-form');
const sendButton = document.querySelector('#send-button');
const conversation = document.querySelector('#conversation');
const inspectorEmpty = document.querySelector('#inspector-empty');
const inspectorContent = document.querySelector('#inspector-content');
const inspectorTurnLabel = document.querySelector('#inspector-turn-label');
const dimensionSelect = document.querySelector('#dimension-select');
const tooltip = document.querySelector('#chart-tooltip');

let overviewData = null;
let currentTrendMetric = 'effective_gmv';
let turns = [];
let selectedTurnId = null;
let latestSql = '';

const LABELS = {
  effective_gmv: '有效 GMV',
  late_delivery_rate: '超 7 天妥投率',
  aov: '平均客单价',
  order_count: '有效订单量',
  site: '站点',
  channel: '渠道',
  sku: 'SKU',
  platform: '平台',
  pay_date: '日期',
  logistics_status: '物流状态',
  none: '总体',
  query: '指标问数',
  attribution: '异常归因',
};

const DONUT_COLORS = ['#116e50', '#2a986d', '#2563eb', '#d97706', '#7c3aed', '#0891b2', '#64748b', '#059669'];

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  })[char]);
}

function notify(message) {
  const toast = document.createElement('div');
  toast.className = 'toast';
  toast.textContent = message;
  document.body.append(toast);
  window.setTimeout(() => toast.remove(), 2000);
}

function formatValue(value, metric) {
  const num = Number(value);
  if (!Number.isFinite(num)) return escapeHtml(value);
  if (metric === 'effective_gmv' || metric === 'aov') {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: 'USD',
      maximumFractionDigits: 2,
    }).format(num);
  }
  if (metric === 'order_count' || metric === 'count') {
    return new Intl.NumberFormat('en-US').format(Math.round(num));
  }
  return `${num.toFixed(2)}%`;
}

function formatShortNumber(value, metric) {
  const num = Number(value);
  if (!Number.isFinite(num)) return '';
  if (metric === 'late_delivery_rate') return `${num.toFixed(1)}%`;
  if (metric === 'order_count' || metric === 'count') return `${Math.round(num)}`;
  if (Math.abs(num) >= 1000) return `$${(num / 1000).toFixed(1)}k`;
  return `$${num.toFixed(0)}`;
}

function highlightSql(sql) {
  const escaped = escapeHtml(sql || '');
  return escaped.replace(
    /\b(SELECT|FROM|WHERE|AND|OR|GROUP BY|ORDER BY|LIMIT|AS|CASE|WHEN|THEN|ELSE|END|SUM|COUNT|DISTINCT|NULLIF|ASC|DESC|WITH|FALSE|TRUE)\b/gi,
    match => `<span class="sql-kw">${match.toUpperCase()}</span>`
  );
}

/* ---------- Sparkline & Overview Charts ---------- */
function buildSparklineSvg(values, color) {
  if (!values?.length) return '';
  const w = 88;
  const h = 30;
  const pad = 3;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const points = values.map((v, i) => {
    const x = pad + (i / Math.max(1, values.length - 1)) * (w - pad * 2);
    const y = h - pad - ((v - min) / span) * (h - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  return `<svg class="kpi-spark" viewBox="0 0 ${w} ${h}" aria-hidden="true">
    <polyline fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="${points.join(' ')}" />
  </svg>`;
}

function renderOverviewKpis(data) {
  const grid = document.querySelector('#kpi-grid');
  grid.innerHTML = data.kpis.map(kpi => {
    const isPctMetric = kpi.unit === 'pct';
    const metricType = kpi.unit === 'usd' ? 'effective_gmv' : kpi.unit === 'count' ? 'order_count' : 'late_delivery_rate';
    const deltaSign = kpi.delta > 0 ? '+' : '';
    const deltaText = isPctMetric
      ? `${deltaSign}${kpi.delta.toFixed(1)}pp`
      : kpi.delta_pct !== null
        ? `${kpi.delta_pct > 0 ? '+' : ''}${kpi.delta_pct.toFixed(1)}%`
        : `${deltaSign}${kpi.delta}`;
    const isGood = kpi.delta === 0 ? null : (kpi.higher_is_better ? kpi.delta > 0 : kpi.delta < 0);
    const deltaClass = isGood === null ? 'neutral' : isGood ? 'good' : 'bad';
    const sparkColor = isGood === false ? '#d97706' : '#116e50';
    return `<article class="kpi-card">
      <div class="kpi-top">
        <span class="kpi-label">${escapeHtml(kpi.label)}</span>
        <span class="kpi-delta ${deltaClass}">${escapeHtml(deltaText)}</span>
      </div>
      <div class="kpi-main">
        <div>
          <div class="kpi-value">${escapeHtml(formatValue(kpi.current, metricType))}</div>
          <div class="kpi-prev">前 7 天 ${escapeHtml(formatValue(kpi.previous, metricType))}</div>
        </div>
        ${buildSparklineSvg(kpi.sparkline, sparkColor)}
      </div>
    </article>`;
  }).join('');
}

function renderSvgAreaChart(container, points, metric, options = {}) {
  if (!points?.length) {
    container.innerHTML = '<p class="muted-note">暂无趋势数据</p>';
    return;
  }
  const width = options.width || 660;
  const height = options.height || 176;
  const pad = {top: 16, right: 18, bottom: 28, left: 52};
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const vals = points.map(p => Number(p.value));
  const minVal = Math.min(...vals);
  const maxVal = Math.max(...vals);
  const yMin = metric === 'late_delivery_rate' ? 0 : Math.max(0, minVal * 0.88);
  const yMax = maxVal === yMin ? yMin + 1 : maxVal * 1.08;
  const ySpan = yMax - yMin;

  const color = metric === 'late_delivery_rate' ? '#d97706' : metric === 'order_count' ? '#2563eb' : '#116e50';
  const gradId = `area-grad-${Math.random().toString(36).slice(2, 8)}`;

  const coords = points.map((pt, idx) => {
    const x = pad.left + (idx / Math.max(1, points.length - 1)) * plotW;
    const y = pad.top + plotH - ((Number(pt.value) - yMin) / ySpan) * plotH;
    return {...pt, x, y};
  });

  const linePath = coords.map((c, i) => `${i === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(' ');
  const areaPath = `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} ${(pad.top + plotH).toFixed(1)} L ${coords[0].x.toFixed(1)} ${(pad.top + plotH).toFixed(1)} Z`;

  const gridTicks = [0, 0.5, 1].map(ratio => {
    const val = yMin + ratio * ySpan;
    const y = pad.top + plotH - ratio * plotH;
    return `<g>
      <line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${width - pad.right}" y2="${y.toFixed(1)}" stroke="#e6ece9" stroke-dasharray="3 3" />
      <text x="${pad.left - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="#55675f">${escapeHtml(formatShortNumber(val, metric))}</text>
    </g>`;
  }).join('');

  const xLabelStep = Math.max(1, Math.ceil(coords.length / 6));
  const xLabels = coords
    .filter((_, idx) => idx % xLabelStep === 0 || idx === coords.length - 1)
    .map(c => `<text x="${c.x.toFixed(1)}" y="${height - 6}" text-anchor="middle" font-size="11" fill="#55675f">${escapeHtml(c.label.slice(5))}</text>`)
    .join('');

  const circles = coords.map((c, idx) => `
    <circle class="chart-dot" data-idx="${idx}" cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="4" fill="#ffffff" stroke="${color}" stroke-width="2" />
    <circle class="chart-hit" data-idx="${idx}" cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="12" fill="transparent" style="cursor:pointer" />
  `).join('');

  container.innerHTML = `<svg class="svg-chart" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">
    <defs>
      <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="${color}" stop-opacity="0.22" />
        <stop offset="100%" stop-color="${color}" stop-opacity="0.01" />
      </linearGradient>
    </defs>
    ${gridTicks}
    <path d="${areaPath}" fill="url(#${gradId})" />
    <path d="${linePath}" fill="none" stroke="${color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
    ${xLabels}
    ${circles}
  </svg>`;

  container.querySelectorAll('.chart-hit').forEach(hit => {
    const idx = Number(hit.dataset.idx);
    const point = coords[idx];
    hit.addEventListener('mouseenter', event => {
      tooltip.innerHTML = point.tooltipHtml || `<strong>${escapeHtml(point.label)}</strong><br>${escapeHtml(LABELS[metric] || metric)}: ${escapeHtml(formatValue(point.value, metric))}`;
      tooltip.classList.remove('hidden');
      positionTooltip(event);
    });
    hit.addEventListener('mousemove', positionTooltip);
    hit.addEventListener('mouseleave', () => tooltip.classList.add('hidden'));
  });
}

function positionTooltip(event) {
  const x = Math.min(window.innerWidth - 220, event.clientX + 14);
  const y = Math.max(12, event.clientY - 46);
  tooltip.style.left = `${x}px`;
  tooltip.style.top = `${y}px`;
}

function renderOverviewTrend() {
  if (!overviewData) return;
  const host = document.querySelector('#overview-trend-chart');
  const points = overviewData.daily_trend.map(item => ({
    label: item.date,
    value: item[currentTrendMetric],
    tooltipHtml: `<strong>${escapeHtml(item.date)}</strong><br>有效 GMV: ${escapeHtml(formatValue(item.effective_gmv, 'effective_gmv'))}<br>超 7 天妥投率: ${item.late_delivery_rate.toFixed(2)}%<br>有效订单: ${item.order_count} 单`,
  }));
  renderSvgAreaChart(host, points, currentTrendMetric);
}

function renderOverviewAlerts(data) {
  const list = document.querySelector('#alerts-list');
  if (!data.alerts?.length) {
    list.innerHTML = '<p class="muted-note">近 7 天核心指标波动处于平稳区间，未检测到显著异常。</p>';
    return;
  }
  list.innerHTML = data.alerts.map(alert => `
    <button type="button" class="alert-item" data-alert-question="${escapeHtml(alert.suggested_question)}">
      <div class="alert-title"><span>${escapeHtml(alert.title)}</span><span>→</span></div>
      <div class="alert-detail">${escapeHtml(alert.detail)}</div>
      <span class="alert-action">点击运行环比归因分析</span>
    </button>
  `).join('');
  list.querySelectorAll('[data-alert-question]').forEach(btn => {
    btn.addEventListener('click', () => submitQuestion(btn.dataset.alertQuestion));
  });
}

async function loadOverview() {
  try {
    const response = await fetch('/overview');
    if (!response.ok) return;
    overviewData = await response.json();
    document.querySelector('#env-window').textContent = `基准日 ${overviewData.as_of_date} · 近 7 天窗口`;
    document.querySelector('#trend-window-label').textContent = `${overviewData.previous_window[0]} 至 ${overviewData.current_window[1]}（日度有效订单）`;
    renderOverviewKpis(overviewData);
    renderOverviewTrend();
    renderOverviewAlerts(overviewData);
  } catch {
    // Overview is supplementary; keep chat usable even if overview fails
  }
}

/* ---------- Turn Visualizations (Bar / Donut / Line / Table / Attribution) ---------- */
function resolveRowKeys(rows, dimension) {
  if (!rows?.length) return {labelKey: null, valueKey: null};
  const sample = rows[0];
  const keys = Object.keys(sample);
  const labelKey = (dimension && dimension !== 'none' && dimension in sample)
    ? dimension
    : keys.find(k => typeof sample[k] !== 'number' && !Number.isFinite(Number(sample[k]))) || null;
  if ('value' in sample && Number.isFinite(Number(sample.value))) {
    return {labelKey, valueKey: 'value'};
  }
  const numericKeys = keys.filter(k => k !== labelKey && Number.isFinite(Number(sample[k])));
  const preferred = numericKeys.filter(k => /rate|pct|gmv|aov|value|amount/i.test(k));
  const valueKey = preferred.length ? preferred[preferred.length - 1] : (numericKeys[numericKeys.length - 1] || null);
  return {labelKey, valueKey};
}

function buildBarViewHtml(rows, metric, dimension) {
  const {labelKey, valueKey} = resolveRowKeys(rows, dimension);
  if (!valueKey) return buildTableViewHtml(rows, metric, dimension);
  const values = rows.map(r => Number(r[valueKey])).filter(Number.isFinite);
  const maxValue = Math.max(...values.map(Math.abs), 1);
  const total = metric === 'effective_gmv' ? values.reduce((acc, v) => acc + v, 0) : 0;
  const isRate = metric === 'late_delivery_rate';

  return `<div class="bar-list">${rows.slice(0, 12).map((row, idx) => {
    const val = Number(row[valueKey]);
    const widthPct = Math.max(3, (Math.abs(val) / maxValue) * 100);
    const fillClass = isRate && val >= 35 ? 'bar-fill warn' : idx === 0 ? 'bar-fill top' : 'bar-fill';
    const shareHtml = total > 0 ? `<span class="bar-share">${(val / total * 100).toFixed(1)}%</span>` : '';
    const label = labelKey ? row[labelKey] : '总计';
    return `<div class="bar-row">
      <span class="bar-label" title="${escapeHtml(label)}">${escapeHtml(label)}</span>
      <span class="bar-track"><span class="${fillClass}" style="display:block;width:${widthPct.toFixed(1)}%"></span></span>
      <span class="bar-value">${escapeHtml(formatValue(val, metric))}${shareHtml}</span>
    </div>`;
  }).join('')}</div>`;
}

function buildDonutViewHtml(rows, metric, dimension) {
  const {labelKey, valueKey} = resolveRowKeys(rows, dimension);
  if (!valueKey) return buildTableViewHtml(rows, metric, dimension);
  const items = rows.slice(0, 8).map(r => ({label: String(labelKey ? r[labelKey] : '总计'), value: Math.max(0, Number(r[valueKey]) || 0)}));
  const total = items.reduce((s, item) => s + item.value, 0) || 1;
  const size = 176;
  const cx = size / 2;
  const cy = size / 2;
  const r = 64;
  const circumference = 2 * Math.PI * r;
  let offset = 0;

  const segments = items.map((item, idx) => {
    const frac = item.value / total;
    const len = frac * circumference;
    const seg = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${DONUT_COLORS[idx % DONUT_COLORS.length]}" stroke-width="22" stroke-dasharray="${len.toFixed(2)} ${(circumference - len).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 ${cx} ${cy})" />`;
    offset += len;
    return seg;
  }).join('');

  const legend = items.map((item, idx) => `
    <div class="donut-legend-row">
      <span class="donut-swatch" style="background:${DONUT_COLORS[idx % DONUT_COLORS.length]}"></span>
      <span>${escapeHtml(item.label)}</span>
      <strong>${escapeHtml(formatValue(item.value, metric))}</strong>
      <span class="muted-count">${(item.value / total * 100).toFixed(1)}%</span>
    </div>
  `).join('');

  return `<div class="donut-layout">
    <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
      <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="#edf1ef" stroke-width="22" />
      ${segments}
      <text x="${cx}" y="${cy - 4}" text-anchor="middle" font-size="11" fill="#55675f">合计</text>
      <text x="${cx}" y="${cy + 14}" text-anchor="middle" font-size="14" font-weight="700" fill="#11221b">${escapeHtml(formatShortNumber(total, metric))}</text>
    </svg>
    <div class="donut-legend">${legend}</div>
  </div>`;
}

function buildTableViewHtml(rows, metric, dimension) {
  const {labelKey, valueKey} = resolveRowKeys(rows, dimension);
  const allKeys = Object.keys(rows[0] || {});
  if (!valueKey || allKeys.length > 2) {
    return `<div class="result-table-wrap"><table class="result-table">
      <thead><tr>${allKeys.map(k => `<th class="${k !== labelKey ? 'num' : ''}">${escapeHtml(LABELS[k] || k)}</th>`).join('')}</tr></thead>
      <tbody>${rows.map(row => `<tr>${allKeys.map(k => {
        const raw = row[k];
        const isPrimary = k === valueKey;
        const display = isPrimary ? formatValue(raw, metric) : (typeof raw === 'number' ? raw.toLocaleString('en-US', {maximumFractionDigits: 2}) : raw);
        return `<td class="${k !== labelKey ? 'num' : ''}">${escapeHtml(display)}</td>`;
      }).join('')}</tr>`).join('')}</tbody>
    </table></div>`;
  }
  const values = rows.map(r => Number(r[valueKey])).filter(Number.isFinite);
  const total = metric === 'effective_gmv' ? values.reduce((a, b) => a + b, 0) : 0;
  const maxVal = Math.max(...values.map(Math.abs), 1);
  const dimHeader = LABELS[labelKey || dimension] || dimension;
  const metricHeader = LABELS[metric] || '数值';

  return `<div class="result-table-wrap"><table class="result-table">
    <thead><tr>
      <th>${escapeHtml(dimHeader)}</th>
      <th class="num">${escapeHtml(metricHeader)}</th>
      <th class="num">${total > 0 ? '占比' : '相对水平'}</th>
    </tr></thead>
    <tbody>${rows.map(row => {
      const val = Number(row[valueKey]);
      const label = labelKey ? row[labelKey] : '总计';
      const pct = total > 0 ? (val / total * 100) : (Math.abs(val) / maxVal * 100);
      return `<tr>
        <td>${escapeHtml(label)}</td>
        <td class="num">${escapeHtml(formatValue(val, metric))}</td>
        <td class="num"><span class="mini-share-track"><span class="mini-share-fill" style="width:${Math.max(2, pct).toFixed(1)}%"></span></span>${total > 0 ? `${pct.toFixed(1)}%` : `${pct.toFixed(0)}%`}</td>
      </tr>`;
    }).join('')}</tbody>
  </table></div>`;
}

function buildAttributionChartHtml(attr) {
  if (!attr?.members?.length) return '<p class="muted-note">无归因对比数据</p>';
  const isRate = attr.metric === 'late_delivery_rate';
  const maxDelta = Math.max(...attr.members.map(m => Math.abs(m.delta)), 0.01);
  const unitSuffix = isRate ? 'pp' : '';

  const rowsHtml = attr.members.slice(0, 8).map(item => {
    const isUp = item.delta >= 0;
    const widthPct = Math.max(4, (Math.abs(item.delta) / maxDelta) * 100);
    const barClass = isUp ? (isRate ? 'attr-fill-up' : 'attr-fill-up good') : 'attr-fill-down';
    const deltaClass = isUp ? (isRate ? 'attr-delta up' : 'attr-delta up good') : (isRate ? 'attr-delta down' : 'attr-delta down bad');
    const formattedDelta = isRate
      ? `${isUp ? '+' : ''}${item.delta.toFixed(2)}${unitSuffix}`
      : `${isUp ? '+' : ''}${formatValue(item.delta, attr.metric)}`;
    const prevCurr = `${formatValue(item.previous, attr.metric)} → ${formatValue(item.current, attr.metric)}`;
    return `<div class="attr-row" title="${escapeHtml(prevCurr)}">
      <span class="attr-member">${escapeHtml(item.member)}</span>
      <div class="attr-bars">
        <div class="attr-bar-pair">
          <div class="attr-track"><div class="${barClass}" style="width:${widthPct.toFixed(1)}%"></div></div>
        </div>
        <div class="muted-count" style="font-size:11.5px">${escapeHtml(prevCurr)}</div>
      </div>
      <div class="attr-nums">
        <span class="${deltaClass}">${escapeHtml(formattedDelta)}</span>
        <span class="attr-contrib">${(item.absolute_change_contribution * 100).toFixed(1)}%</span>
      </div>
    </div>`;
  }).join('');

  return `${rowsHtml}<div class="contribution-evidence">
    ${escapeHtml(attr.dimension_label)} · ${escapeHtml(LABELS[attr.metric] || attr.metric)}<br>
    ${escapeHtml(attr.window_labels.current)}：${escapeHtml(attr.evidence.current_window.join(' 至 '))} ｜ ${escapeHtml(attr.window_labels.previous)}：${escapeHtml(attr.evidence.previous_window.join(' 至 '))}<br>
    ${escapeHtml(attr.ranking)}
  </div>`;
}

function downloadCsv(turn) {
  const rows = turn.data.rows || [];
  if (!rows.length) return;
  const keys = Object.keys(rows[0]);
  const lines = [
    keys.join(','),
    ...rows.map(row => keys.map(k => `"${String(row[k] ?? '').replace(/"/g, '""')}"`).join(',')),
  ];
  const blob = new Blob(['\uFEFF' + lines.join('\n')], {type: 'text/csv;charset=utf-8;'});
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = `chatbi_${turn.data.metric}_${turn.data.dimension}.csv`;
  link.click();
  URL.revokeObjectURL(url);
  notify('已导出 CSV 文件');
}

function renderTurnVisualization(stageEl, turn, mode) {
  const {rows, metric, dimension} = turn.data;
  if (!rows?.length) {
    stageEl.innerHTML = '<p class="muted-note">查询完成，无匹配记录。</p>';
    return;
  }
  if (mode === 'line') {
    const {labelKey, valueKey} = resolveRowKeys(rows, dimension);
    if (!valueKey) {
      stageEl.innerHTML = buildTableViewHtml(rows, metric, dimension);
      return;
    }
    stageEl.innerHTML = '<div style="height:200px"></div>';
    const points = rows.map(r => ({
      label: String(labelKey ? r[labelKey] : ''),
      value: Number(r[valueKey]),
    }));
    renderSvgAreaChart(stageEl.firstElementChild, points, metric, {height: 200});
  } else if (mode === 'donut') {
    stageEl.innerHTML = buildDonutViewHtml(rows, metric, dimension);
  } else if (mode === 'table') {
    stageEl.innerHTML = buildTableViewHtml(rows, metric, dimension);
  } else {
    stageEl.innerHTML = buildBarViewHtml(rows, metric, dimension);
  }
}

function addUserMessage(question) {
  document.querySelector('#welcome-card')?.remove();
  const node = document.createElement('div');
  node.className = 'message user';
  node.innerHTML = `<div class="message-bubble">${escapeHtml(question)}</div>`;
  conversation.append(node);
  conversation.scrollTop = conversation.scrollHeight;
}

function renderAnswerTurn(turn) {
  const {data, question, id} = turn;
  const rows = data.rows || [];
  const hasMultiple = rows.length > 1;
  const isTimeSeries = data.dimension === 'pay_date';
  const canDonut = hasMultiple && data.metric === 'effective_gmv' && !isTimeSeries && rows.length <= 8;

  const modes = [];
  if (isTimeSeries) {
    modes.push({key: 'line', label: '趋势图'}, {key: 'table', label: '明细表'});
  } else if (hasMultiple) {
    modes.push({key: 'bar', label: '柱状图'});
    if (canDonut) modes.push({key: 'donut', label: '占比图'});
    modes.push({key: 'table', label: '明细表'});
  } else {
    modes.push({key: 'table', label: '结果表'});
  }
  const defaultMode = modes[0].key;

  const windowLabel = data.window_range?.length === 2 ? `${data.window_range[0]} 至 ${data.window_range[1]}` : `近 ${data.window_days || 7} 天`;
  const totalMs = (data.trace || []).reduce((sum, step) => sum + (Number(step.duration_ms) || 0), 0);
  const retryText = data.repair_rounds ? `自动修复 ${data.repair_rounds} 轮` : 'AST + EXPLAIN 一次通过';

  const wrapper = document.createElement('div');
  wrapper.className = 'message';
  wrapper.dataset.turnId = id;

  const toolbarHtml = rows.length ? `
    <div class="viz-toolbar">
      <div class="segmented" role="tablist">
        ${modes.map((m, idx) => `<button type="button" class="seg-btn ${idx === 0 ? 'active' : ''}" data-viz-mode="${m.key}">${m.label}</button>`).join('')}
      </div>
      <div class="viz-actions">
        <button type="button" class="text-btn" data-action="csv">导出 CSV</button>
        <button type="button" class="text-btn" data-action="inspect-attr">下钻归因</button>
      </div>
    </div>
  ` : '';

  const inlineAttrHtml = data.attribution ? `
    <div class="inline-attribution">
      <div class="inline-attribution-head">
        <span>自动环比归因（按${escapeHtml(data.attribution.dimension_label)}）</span>
        <span class="muted-count">${escapeHtml(data.attribution.window_labels.current)} 对比 ${escapeHtml(data.attribution.window_labels.previous)}</span>
      </div>
      ${buildAttributionChartHtml(data.attribution)}
    </div>
  ` : '';

  const followUpsHtml = data.follow_ups?.length ? `
    <div class="followups">
      ${data.follow_ups.map(q => `<button type="button" class="followup-btn" data-followup="${escapeHtml(q)}">${escapeHtml(q)}</button>`).join('')}
    </div>
  ` : '';

  wrapper.innerHTML = `
    <div class="message-header">
      <span>ChatBI · ${escapeHtml(LABELS[data.metric] || data.metric)} · ${escapeHtml(LABELS[data.dimension] || data.dimension)}</span>
      <span>${escapeHtml(windowLabel)}</span>
    </div>
    <article class="answer-card" data-card-id="${id}">
      <p class="answer-summary">${escapeHtml(data.answer)}</p>
      ${toolbarHtml}
      <div class="viz-stage"></div>
      ${inlineAttrHtml}
      <div class="answer-footer">
        <span>${escapeHtml(retryText)} · 耗时 ${totalMs.toFixed(1)} ms</span>
        <span>点击卡片在右侧查看完整链路</span>
      </div>
      ${followUpsHtml}
    </article>
  `;

  const card = wrapper.querySelector('.answer-card');
  const stage = wrapper.querySelector('.viz-stage');
  renderTurnVisualization(stage, turn, defaultMode);

  card.querySelectorAll('[data-viz-mode]').forEach(btn => {
    btn.addEventListener('click', event => {
      event.stopPropagation();
      card.querySelectorAll('[data-viz-mode]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      renderTurnVisualization(stage, turn, btn.dataset.vizMode);
    });
  });

  card.querySelector('[data-action="csv"]')?.addEventListener('click', event => {
    event.stopPropagation();
    downloadCsv(turn);
  });

  card.querySelector('[data-action="inspect-attr"]')?.addEventListener('click', event => {
    event.stopPropagation();
    selectTurn(id);
    switchInspectorTab('attribution');
    if (!turn.data.attribution) {
      runAttribution();
    }
  });

  card.querySelectorAll('[data-followup]').forEach(btn => {
    btn.addEventListener('click', event => {
      event.stopPropagation();
      submitQuestion(btn.dataset.followup);
    });
  });

  card.addEventListener('click', () => selectTurn(id));
  conversation.append(wrapper);
  conversation.scrollTop = conversation.scrollHeight;
}

/* ---------- Inspector Panel ---------- */
function switchInspectorTab(tabKey) {
  document.querySelectorAll('#inspector-tabs .seg-btn').forEach(btn => {
    const active = btn.dataset.tab === tabKey;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-selected', String(active));
  });
  ['pipeline', 'retrieval', 'attribution'].forEach(key => {
    document.querySelector(`#pane-${key}`).classList.toggle('hidden', key !== tabKey);
  });
}

function selectTurn(turnId) {
  const turn = turns.find(item => item.id === turnId);
  if (!turn) return;
  selectedTurnId = turnId;
  document.querySelectorAll('.answer-card').forEach(card => {
    card.classList.toggle('selected', card.dataset.cardId === turnId);
  });
  renderInspector(turn);
}

function renderInspector(turn) {
  const {data, question} = turn;
  inspectorEmpty.classList.add('hidden');
  inspectorContent.classList.remove('hidden');
  inspectorTurnLabel.textContent = question;
  latestSql = data.sql || '';

  const windowText = data.window_range?.length === 2 ? `${data.window_range[0]} 至 ${data.window_range[1]}` : `近 ${data.window_days || 7} 天`;
  document.querySelector('#insight-meta').innerHTML = `
    <span>指标 <strong>${escapeHtml(LABELS[data.metric] || data.metric)}</strong></span>
    <span>维度 <strong>${escapeHtml(LABELS[data.dimension] || data.dimension)}</strong></span>
    <span>意图 <strong>${escapeHtml(LABELS[data.intent] || data.intent)}</strong></span>
    <span>窗口 <strong>${escapeHtml(windowText)}</strong></span>
  `;

  const badge = document.querySelector('#repair-badge');
  badge.textContent = data.repair_rounds ? `自动修复 ${data.repair_rounds} 轮` : '一次通过';
  badge.classList.toggle('warning', Boolean(data.repair_rounds));

  const trace = data.trace || [];
  document.querySelector('#trace-list').innerHTML = trace.length
    ? trace.map(step => `
      <div class="trace-step">
        <span class="trace-dot ${escapeHtml(step.status)}"></span>
        <div>
          <div class="trace-label">${escapeHtml(step.label)}</div>
          <div class="trace-detail">${escapeHtml(step.detail)}</div>
        </div>
        <span class="trace-ms">${Number(step.duration_ms).toFixed(1)} ms</span>
      </div>
    `).join('')
    : '<p class="muted-note">无链路记录</p>';

  const repairInfo = document.querySelector('#repair-info');
  const repairLog = data.repair_log || [];
  if (repairLog.length) {
    repairInfo.classList.remove('hidden');
    repairInfo.textContent = repairLog.map(item => `第 ${item.round} 轮 · ${item.reason}`).join('\n');
  } else {
    repairInfo.classList.add('hidden');
  }

  document.querySelector('#sql-code').innerHTML = highlightSql(latestSql);
  document.querySelector('#sql-source').textContent = data.sql_source || '';
  const notesEl = document.querySelector('#safety-notes');
  notesEl.textContent = data.safety_notes?.length ? `安全改写：${data.safety_notes.join('；')}` : 'AST 校验通过：单条只读 SELECT，表名在白名单内。';

  const plans = data.explain || [];
  document.querySelector('#plan-count').textContent = `${plans.length} 步`;
  document.querySelector('#plan-list').innerHTML = plans.length
    ? plans.map(row => `<div class="plan-row">${escapeHtml(Object.values(row).join(' · '))}</div>`).join('')
    : '<p class="muted-note">无查询计划信息</p>';

  const hits = data.ranked_context || [];
  document.querySelector('#retrieval-count').textContent = `${hits.length} 条`;
  document.querySelector('#retrieval-list').innerHTML = hits.length
    ? hits.map(hit => {
      const pct = Math.min(100, Math.round((Number(hit.score) || 0) * 100));
      const kw = hit.matched_keywords?.length ? `<div class="retrieval-keywords">命中词：${escapeHtml(hit.matched_keywords.join('、'))}</div>` : '';
      return `<div class="retrieval-card">
        <div class="retrieval-top">
          <span>${escapeHtml(hit.title)}</span>
          <span class="retrieval-score">${escapeHtml(hit.kind)} · ${pct}%</span>
        </div>
        <div class="retrieval-bar"><div class="retrieval-bar-fill" style="width:${Math.max(8, pct)}%"></div></div>
        <div class="retrieval-text">${escapeHtml(hit.text)}</div>
        ${kw}
      </div>`;
    }).join('')
    : '<p class="muted-note">本次未召回知识条目</p>';

  const attrDim = ['site', 'channel', 'sku', 'platform', 'logistics_status'].includes(data.dimension)
    ? data.dimension
    : (data.attribution?.dimension || 'site');
  dimensionSelect.value = attrDim;

  const attrResultEl = document.querySelector('#attribution-result');
  if (data.attribution) {
    attrResultEl.innerHTML = buildAttributionChartHtml(data.attribution);
  } else {
    attrResultEl.innerHTML = '<p class="muted-note">选择维度并点击“运行归因”，查看近 7 天对比前 7 天的变化贡献。</p>';
  }
}

function showError(message) {
  const node = document.createElement('div');
  node.className = 'message';
  node.innerHTML = `<div class="error-bubble">${escapeHtml(message)}</div>`;
  conversation.append(node);
  conversation.scrollTop = conversation.scrollHeight;
}

async function submitQuestion(question) {
  const trimmed = question.trim();
  if (trimmed.length < 4) {
    questionInput.focus();
    notify('请输入至少 4 个字符的分析问题');
    return;
  }

  questionInput.value = '';
  questionInput.style.height = '28px';
  addUserMessage(trimmed);

  sendButton.disabled = true;
  sendButton.querySelector('span').textContent = '分析中';
  const loading = document.createElement('div');
  loading.className = 'loading-pulse';
  loading.textContent = '正在执行意图解析、知识召回、AST 安全校验、EXPLAIN 预检与 SQL 查询…';
  conversation.append(loading);
  conversation.scrollTop = conversation.scrollHeight;

  try {
    const response = await fetch('/ask', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question: trimmed}),
    });
    const data = await response.json();
    loading.remove();

    if (!response.ok) {
      const detail = data.detail;
      const reason = typeof detail === 'string' ? detail : detail?.answer || JSON.stringify(detail);
      showError(reason || `请求失败（HTTP ${response.status}）`);
      if (detail?.trace || detail?.repair_log) {
        const failedTurn = {
          id: `turn-${Date.now()}`,
          question: trimmed,
          data: {
            metric: 'effective_gmv',
            dimension: 'none',
            intent: 'query',
            repair_rounds: detail.repair_log?.length || 0,
            repair_log: detail.repair_log || [],
            trace: detail.trace || [],
            sql: '',
            explain: [],
            ranked_context: [],
          },
        };
        turns.push(failedTurn);
        renderInspector(failedTurn);
      }
      return;
    }

    const turn = {id: `turn-${Date.now()}`, question: trimmed, data};
    turns.push(turn);
    renderAnswerTurn(turn);
    selectTurn(turn.id);
    if (data.attribution) {
      switchInspectorTab('pipeline');
    }
  } catch (error) {
    loading.remove();
    showError(`无法连接问数服务：${error.message}`);
  } finally {
    sendButton.disabled = false;
    sendButton.querySelector('span').textContent = '发送分析';
    questionInput.focus();
  }
}

async function runAttribution() {
  const currentTurn = turns.find(item => item.id === selectedTurnId) || turns[turns.length - 1];
  const question = currentTurn?.question || '近7天有效GMV';
  const button = document.querySelector('#attribute-button');
  const result = document.querySelector('#attribution-result');
  button.disabled = true;
  button.textContent = '分析中';
  try {
    const params = new URLSearchParams({question, dimension: dimensionSelect.value});
    const response = await fetch(`/attribute?${params}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
    if (currentTurn) {
      currentTurn.data.attribution = data;
    }
    result.innerHTML = buildAttributionChartHtml(data);
  } catch (error) {
    result.innerHTML = `<div class="error-bubble">${escapeHtml(error.message)}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = '运行归因';
  }
}

/* ---------- Events & Init ---------- */
askForm.addEventListener('submit', event => {
  event.preventDefault();
  submitQuestion(questionInput.value);
});

questionInput.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    submitQuestion(questionInput.value);
  }
});

questionInput.addEventListener('input', () => {
  questionInput.style.height = '28px';
  questionInput.style.height = `${Math.min(questionInput.scrollHeight, 120)}px`;
});

document.querySelectorAll('[data-question]').forEach(button => {
  button.addEventListener('click', () => submitQuestion(button.dataset.question));
});

document.querySelectorAll('#trend-metric-tabs .seg-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('#trend-metric-tabs .seg-btn').forEach(b => {
      b.classList.remove('active');
      b.setAttribute('aria-selected', 'false');
    });
    btn.classList.add('active');
    btn.setAttribute('aria-selected', 'true');
    currentTrendMetric = btn.dataset.trendMetric;
    renderOverviewTrend();
  });
});

document.querySelectorAll('#inspector-tabs .seg-btn').forEach(btn => {
  btn.addEventListener('click', () => switchInspectorTab(btn.dataset.tab));
});

document.querySelector('#attribute-button').addEventListener('click', runAttribution);

document.querySelector('#copy-sql').addEventListener('click', async () => {
  if (!latestSql) return;
  try {
    await navigator.clipboard.writeText(latestSql);
    notify('SQL 已复制到剪贴板');
  } catch {
    notify('复制失败，请手动选中复制');
  }
});

document.querySelector('#toggle-overview').addEventListener('click', event => {
  const panel = document.querySelector('#overview-panel');
  const collapsed = panel.classList.toggle('hidden');
  event.currentTarget.textContent = collapsed ? '展开概览' : '收起概览';
  event.currentTarget.setAttribute('aria-expanded', String(!collapsed));
});

document.querySelector('#new-chat').addEventListener('click', () => {
  turns = [];
  selectedTurnId = null;
  latestSql = '';
  conversation.innerHTML = `
    <div class="welcome-state" id="welcome-card">
      <h2>直接输入经营问题，或点击下方快捷分析</h2>
      <p>支持有效 GMV、平均客单价、超 7 天妥投率、近 7/14/28 天趋势走势以及按站点/渠道/平台/SKU 环比归因。</p>
      <div class="quick-grid">
        <button type="button" class="quick-card" data-question="近7天各站点有效GMV">
          <strong>各站点有效 GMV 排行</strong>
          <span>查看 US / CA / UK / DE 销售结构与占比</span>
        </button>
        <button type="button" class="quick-card" data-question="近14天每日有效GMV走势">
          <strong>近 14 天 GMV 每日走势</strong>
          <span>按支付日期生成折线面积图与峰值摘要</span>
        </button>
        <button type="button" class="quick-card" data-question="为什么近7天妥投异常增加，按渠道归因">
          <strong>物流妥投异常自动归因</strong>
          <span>自动对比近 7 天与前 7 天各渠道变化贡献</span>
        </button>
      </div>
    </div>
  `;
  conversation.querySelectorAll('[data-question]').forEach(button => {
    button.addEventListener('click', () => submitQuestion(button.dataset.question));
  });
  inspectorContent.classList.add('hidden');
  inspectorEmpty.classList.remove('hidden');
  inspectorTurnLabel.textContent = '等待查询';
  questionInput.focus();
});

async function checkHealth() {
  const status = document.querySelector('#db-status');
  try {
    const response = await fetch('/health');
    const data = await response.json();
    if (!response.ok || data.status !== 'ok') throw new Error(data.reason || '数据服务不可用');
    status.innerHTML = `<i></i><span>${escapeHtml(data.database.toUpperCase())} · ${escapeHtml(data.orders)} 条订单</span>`;
  } catch (error) {
    status.classList.add('error');
    status.innerHTML = `<i></i><span>${escapeHtml(error.message)}</span>`;
  }
}

checkHealth();
loadOverview();
