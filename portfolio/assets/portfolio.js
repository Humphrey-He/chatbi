const byId = id => document.getElementById(id);
const form = byId('question-form');
const questionInput = byId('question-input');
const runButton = byId('run-button');
const runState = byId('run-state');
let latestSql = '';
let currentQuestion = '';
let currentRunData = null;
let isRunning = false;
const apiBase = '/chatbi';

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
}

function label(value) {
  return ({effective_gmv:'有效 GMV',late_delivery_rate:'超 7 天妥投率',aov:'平均客单价',site:'站点',channel:'渠道',sku:'SKU',platform:'平台',pay_date:'日期',none:'总体',logistics_status:'物流状态',query:'指标问数',attribution:'异常归因'})[value] || value || '—';
}

function inclusiveWindow(range) {
  if (!Array.isArray(range) || range.length !== 2) return '';
  const [start, exclusiveEnd] = range;
  const lastDay = new Date(`${exclusiveEnd}T00:00:00.000Z`);
  lastDay.setUTCDate(lastDay.getUTCDate() - 1);
  return `${start} 至 ${lastDay.toISOString().slice(0, 10)}`;
}

function renderAttributionEvidence(attribution) {
  const target = byId('attribution-query');
  const template = attribution?.evidence?.query_template;
  if (!template) {
    target.hidden = true;
    return;
  }
  target.hidden = false;
  byId('attribution-sql-output').textContent = template;
  const current = inclusiveWindow(attribution.evidence.current_window);
  const previous = inclusiveWindow(attribution.evidence.previous_window);
  byId('attribution-window-output').textContent = `近期（${attribution.window_labels?.current || '近期'}）：${current}。前期（${attribution.window_labels?.previous || '前期'}）：${previous}。SQL 使用左闭右开区间，所示日期均包含起止日。`;
}

function setStatus(text, state = '') {
  runState.className = `run-state ${state}`;
  runState.querySelector('span').textContent = text;
}

function renderTable(target, rows, options = {}) {
  if (!rows?.length) {
    target.className = 'table-wrap empty';
    target.textContent = options.empty || '没有返回行';
    return;
  }
  const columns = Object.keys(rows[0]);
  target.className = 'table-wrap';
  target.innerHTML = `<table class="data-table"><thead><tr>${columns.map(key => `<th>${escapeHtml(key)}</th>`).join('')}</tr></thead><tbody>${rows.map(row => `<tr>${columns.map(key => `<td>${escapeHtml(typeof row[key] === 'number' ? Number(row[key]).toLocaleString('en-US',{maximumFractionDigits:2}) : row[key])}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
}

function renderRetrieval(data) {
  const groups = data.retrieval || {};
  const hits = Object.entries(groups).flatMap(([kind, items]) => (items || []).map(item => ({...item, sourceKind:kind})));
  const target = byId('retrieval-output');
  byId('retrieval-count').textContent = `${hits.length} 条`;
  target.className = hits.length ? 'compact-list' : 'compact-list empty';
  target.innerHTML = hits.length ? hits.map(hit => `<article class="retrieval-item"><div class="retrieval-item-top"><span>${escapeHtml(hit.title || label(hit.sourceKind))}</span><span>${escapeHtml(label(hit.sourceKind))} · ${Math.round((Number(hit.score)||0)*100)}%</span></div><p>${escapeHtml(hit.text)}</p><small>命中词：${escapeHtml((hit.matched_keywords || []).join('、') || '无')}</small></article>`).join('') : '本次没有召回条目';
}

function renderTrace(data) {
  const trace = [...(data.trace || [])];
  const attribution = data.attribution;
  if (attribution?.evidence) {
    trace.push({
      label: '维度归因查询',
      detail: `${label(attribution.dimension)}；近期 ${inclusiveWindow(attribution.evidence.current_window)}，前期 ${inclusiveWindow(attribution.evidence.previous_window)}；按各成员绝对变化占比排序。`,
      evidenceOnly: true,
    });
  }
  const target = byId('trace-output');
  target.className = trace.length ? 'trace-list' : 'trace-list empty';
  target.innerHTML = trace.length ? trace.map(step => `<div class="trace-item"><i></i><div><strong>${escapeHtml(step.label)}</strong><p>${escapeHtml(step.detail)}</p></div>${step.evidenceOnly ? '<small>查询依据</small>' : `<small>${Number(step.duration_ms || 0).toFixed(1)} ms</small>`}</div>`).join('') : '没有执行轨迹';
  const repairs = data.repair_log || [];
  byId('repair-output').textContent = repairs.length ? repairs.map(item => `第 ${item.round} 轮 · ${item.reason}`).join('\n') : '无自动修复记录';
}

function renderAttribution(data) {
  const attr = data.attribution || (Array.isArray(data.members) ? data : null);
  if (!attr) {
    byId('attribution-output').className = 'table-wrap empty';
    byId('attribution-output').textContent = '本次问答未返回归因结果，可在上方切换维度加载对比。';
    renderAttributionEvidence(null);
    return;
  }
  const members = attr.members || [];
  const max = Math.max(...members.map(item => Number(item.absolute_change_contribution) || 0), 0.01);
  const target = byId('attribution-output');
  target.className = 'table-wrap';
  target.innerHTML = `<table class="data-table"><thead><tr><th>${escapeHtml(attr.dimension_label || '维度成员')}</th><th>近期</th><th>前期</th><th>变化</th><th>变化贡献</th></tr></thead><tbody>${members.map(item => `<tr><td>${escapeHtml(item.member)}</td><td>${escapeHtml(item.current)}</td><td>${escapeHtml(item.previous)}</td><td>${escapeHtml(item.delta)}</td><td><span class="contrib-bar"><i style="width:${Math.max(3,Number(item.absolute_change_contribution)*100/max)}%"></i></span>${(Number(item.absolute_change_contribution)*100).toFixed(1)}%</td></tr>`).join('')}</tbody></table>`;
  const evidence = attr.evidence || {};
  byId('ranking-note').textContent = `${attr.window_labels?.current || '近期'} ${inclusiveWindow(evidence.current_window)}；${attr.window_labels?.previous || '前期'} ${inclusiveWindow(evidence.previous_window)}。按各成员变化绝对值占全部成员变化绝对值总和的比例降序排列，只描述数据变化，不推断因果关系。`;
  renderAttributionEvidence(attr);
}

function renderResult(data, question) {
  currentRunData = data;
  const lead = data.attribution?.members?.[0];
  if (lead) {
    const direction = Number(lead.delta) >= 0 ? '上升' : '下降';
    const amount = data.attribution.unit === 'pct'
      ? `${Math.abs(Number(lead.delta)).toFixed(2)} 个百分点`
      : `$${Math.abs(Number(lead.delta)).toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2})}`;
    byId('result-title').textContent = `按${label(data.dimension)}看，${lead.member}的${label(data.metric)}变化幅度最大（${direction} ${amount}）`;
  } else {
    byId('result-title').textContent = (data.answer || '查询已完成').split('。')[0];
  }
  const displayQuestion = String(question || '').replace(/[？?。.!！]+$/, '');
  byId('answer').textContent = `本次问题：${displayQuestion}。分析维度：${label(data.dimension)}。`;
  const range = data.window_range?.length === 2 ? `${data.window_range[0]} 至 ${data.window_range[1]}` : `最近 ${data.window_days || 7} 天`;
  byId('facts').innerHTML = `<div><small>分析内容</small><b>${escapeHtml(label(data.metric))} · ${escapeHtml(label(data.dimension))}</b></div><div><small>数据范围</small><b>${escapeHtml(range)}</b></div><div><small>数据依据</small><b>${(data.rows || []).length} 个结果 · 可展开核对</b></div>`;
  latestSql = data.sql || '';
  byId('sql-output').textContent = latestSql || '没有 SQL 输出';
  byId('copy-sql').disabled = !latestSql;
  const planCount = (data.explain || []).length;
  const safety = data.safety_notes?.length ? data.safety_notes.join('；') : 'AST 只读检查通过';
  byId('safety-output').textContent = `安全检查：${safety}。执行前查询计划检查通过，共 ${planCount} 步。`;
  const rows = data.rows || [];
  byId('row-count').textContent = `${rows.length} 行`;
  renderTable(byId('rows-output'), rows, {empty:'查询完成，没有返回行'});
  renderRetrieval(data);
  renderTrace(data);
  byId('ranking-note').textContent = '';
  renderAttribution(data);
  byId('dimension-select').value = ['none','site','channel','sku','platform','logistics_status','pay_date'].includes(data.dimension) ? data.dimension : 'none';
  if (!data.attribution && data.dimension === 'pay_date') {
    byId('attribution-output').className = 'table-wrap empty';
    byId('attribution-output').textContent = '当前结果按日期展示趋势。选择一个业务维度后，可重新运行完整分析并比较变化。';
    byId('ranking-note').textContent = '';
  } else if (!data.attribution && data.dimension === 'none') {
    byId('attribution-output').className = 'table-wrap empty';
    byId('attribution-output').textContent = '当前结果为总体汇总。选择站点、渠道、SKU、平台或物流状态后，可重新运行完整分析。';
    byId('ranking-note').textContent = '';
  }
}

async function loadAttribution() {
  if (!currentQuestion) return;
  const dimension = byId('dimension-select').value;
  const target = byId('attribution-output');
  target.className = 'table-wrap empty';
  target.textContent = '正在查询维度证据…';
  try {
    const url = `${apiBase}/attribute?question=${encodeURIComponent(currentQuestion)}&dimension=${encodeURIComponent(dimension)}`;
    const response = await fetch(url);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
    renderAttribution(data);
    if (currentRunData) {
      currentRunData.attribution = data;
      renderTrace(currentRunData);
    }
  } catch (error) {
    target.className = 'table-wrap empty';
    target.textContent = `归因查询失败：${error.message}`;
  }
}

async function runQuestion(question, dimensionOverride = null) {
  const trimmed = question.trim();
  if (trimmed.length < 4 || isRunning) return;
  isRunning = true;
  currentQuestion = trimmed;
  questionInput.value = trimmed;
  runButton.disabled = true;
  document.querySelectorAll('.preset').forEach(button => button.disabled = true);
  byId('dimension-select').disabled = true;
  runButton.innerHTML = '查询中…';
  setStatus('执行中');
  byId('result-title').textContent = '正在分析问题…';
  byId('answer').textContent = `本次问题：${trimmed}`;
  try {
    const requestBody = {question:trimmed};
    if (dimensionOverride) requestBody.dimension_override = dimensionOverride;
    const response = await fetch(`${apiBase}/ask`, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(requestBody)});
    const data = await response.json();
    if (!response.ok) {
      const reason = typeof data.detail === 'string' ? data.detail : data.detail?.answer || JSON.stringify(data.detail);
      throw new Error(reason || `HTTP ${response.status}`);
    }
    renderResult(data, trimmed);
    setStatus('查询完成', 'ok');
    if (!data.attribution && ['site','channel','sku','platform','logistics_status'].includes(data.dimension)) await loadAttribution();
  } catch (error) {
    setStatus('查询失败', 'error');
    byId('result-title').textContent = '本次分析未能完成';
    byId('answer').textContent = error.message;
  } finally {
    isRunning = false;
    runButton.disabled = false;
    document.querySelectorAll('.preset').forEach(button => button.disabled = false);
    byId('dimension-select').disabled = false;
    runButton.innerHTML = '查看分析结果 <span>↗</span>';
  }
}

document.querySelectorAll('.preset').forEach(button => button.addEventListener('click', () => {
  if (isRunning) return;
  document.querySelectorAll('.preset').forEach(item => item.classList.toggle('active', item === button));
  runQuestion(button.dataset.question);
}));
form.addEventListener('submit', event => { event.preventDefault(); runQuestion(questionInput.value); });
byId('dimension-select').addEventListener('change', () => {
  if (currentQuestion) runQuestion(currentQuestion, byId('dimension-select').value);
});
byId('copy-sql').addEventListener('click', async () => {
  if (!latestSql) return;
  try { await navigator.clipboard.writeText(latestSql); byId('copy-sql').textContent = '已复制'; window.setTimeout(() => byId('copy-sql').textContent = '复制 SQL', 1400); }
  catch { byId('copy-sql').textContent = '复制失败'; }
});
