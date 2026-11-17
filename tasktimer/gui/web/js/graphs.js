// Graph page: hours worked and expected payment per day / week / month
// (stacked bars per task, drawn as inline SVG), and payment per task.
//
// The summary counts the default range (last 7 days / last 4 weeks / all
// 12 months) until the user clicks columns in a chart: then it counts the
// selected periods. Clicking anywhere else returns to the default.

let currentPage = 'tracker';
let graphPeriod = 'day';
let graphTimer = null;
let lastGraphData = null;
let selectedPeriods = new Set();   // period keys, e.g. "2026-11-12"; empty = default range

// 8 task colours + slate for "Other tasks" (index from the server: stable per task)
const PALETTE = ['#3b82f6', '#10b981', '#f59e0b', '#ef4444', '#a855f7', '#06b6d4', '#ec4899', '#84cc16', '#64748b'];
const PERIOD_WORDS = {                       // unit, plural, default range
  day: ['day', 'days', 'last 7 days'],
  week: ['week', 'weeks', 'last 4 weeks'],
  month: ['month', 'months', 'last 12 months']
};

function showPage(page) {
  currentPage = page;
  document.getElementById('trackerPage').style.display = page === 'tracker' ? '' : 'none';
  document.getElementById('graphsPage').style.display = page === 'graphs' ? '' : 'none';
  document.getElementById('tabTracker').classList.toggle('active', page === 'tracker');
  document.getElementById('tabGraphs').classList.toggle('active', page === 'graphs');
  if (graphTimer) {
    clearInterval(graphTimer);
    graphTimer = null;
  }
  if (page === 'graphs') {
    loadGraphs();
    graphTimer = setInterval(() => { if (state.is_running) loadGraphs(); }, 5000);
  }
}

function setGraphPeriod(period) {
  graphPeriod = period;
  selectedPeriods.clear();
  document.querySelectorAll('.seg-btn').forEach(b => b.classList.toggle('active', b.dataset.period === period));
  loadGraphs();
}

function loadGraphs() {
  callApi('get_graph_data', graphPeriod).then(data => {
    if (data && data.success) renderGraphs(data);
  }).catch(() => {});
}

function formatHours(h) {
  return `${(Math.round(h * 10) / 10).toFixed(1)} h`;
}

function formatMoney(v) {
  return Number(v || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function shortLabel(key, period) {
  if (period === 'day') {
    const d = new Date(key + 'T00:00:00');
    return `${d.toLocaleDateString(undefined, { weekday: 'short' })} ${key.slice(8)}`;
  }
  if (period === 'week') return key.slice(5);       // "W46"
  const d = new Date(key + '-01T00:00:00');
  return d.toLocaleDateString(undefined, { month: 'short', year: '2-digit' });
}

function renderGraphs(data) {
  lastGraphData = data;
  // forget selected periods that are no longer shown (e.g. after midnight)
  selectedPeriods = new Set([...selectedPeriods].filter(key => data.labels.includes(key)));
  const unit = PERIOD_WORDS[data.period][0];
  document.getElementById('allTimePayment').textContent = formatMoney(data.all_time.payment);
  document.getElementById('hoursChartTitle').textContent = `Hours worked per ${unit}`;
  document.getElementById('paymentChartTitle').textContent = `Expected payment per ${unit}`;
  renderSelection();
  renderPayTable(data.tasks);
}

// The periods counted in the summary: the user's selection, or the default range.
function countedPeriods(data) {
  return selectedPeriods.size ? [...selectedPeriods] : data.default_selected;
}

function periodTotals(data, keys) {
  const totals = { hours: 0, payment: 0 };
  keys.forEach(key => {
    const i = data.labels.indexOf(key);
    if (i < 0) return;
    data.series.forEach(s => {
      totals.hours += s.hours[i];
      totals.payment += s.payment[i];
    });
  });
  return totals;
}

// Summary numbers, labels and chart highlighting for the current selection.
function renderSelection() {
  const data = lastGraphData;
  if (!data) return;
  const [unit, plural, defaultText] = PERIOD_WORDS[data.period];
  const custom = selectedPeriods.size > 0;
  const counted = countedPeriods(data);
  const totals = custom ? periodTotals(data, counted) : data.default_totals;
  const what = custom ? `${counted.length} ${counted.length === 1 ? unit : plural} selected` : defaultText;
  ['rangeLabel', 'rangePaymentLabel'].forEach(id => {
    const el = document.getElementById(id);
    el.textContent = what;
    el.classList.toggle('custom', custom);
  });
  document.getElementById('rangeHours').textContent = formatHours(totals.hours);
  document.getElementById('rangePayment').textContent = formatMoney(totals.payment);
  document.getElementById('selectionHint').textContent = custom
    ? `Click more ${plural} to add or remove them \u00b7 click anywhere else to go back to the ${defaultText}`
    : `Click a ${unit} in the charts to count only the ${plural} you pick`;
  const countedSet = new Set(counted);
  renderStackedBars('hoursChart', data, 'hours', v => String(Math.round(v * 10) / 10), countedSet, custom);
  renderStackedBars('paymentChart', data, 'payment', v => Number.isInteger(v) ? String(v) : formatMoney(v), countedSet, custom);
}

// Click on a chart column: the first click starts a selection, later clicks add/remove.
function togglePeriod(event, key) {
  event.stopPropagation();   // not a click "elsewhere"
  if (selectedPeriods.has(key)) selectedPeriods.delete(key);
  else selectedPeriods.add(key);
  renderSelection();
}

function clearPeriodSelection() {
  if (!selectedPeriods.size) return;
  selectedPeriods.clear();
  renderSelection();
}

// Any click on the graph page that is not on a chart column resets the selection.
document.addEventListener('click', () => {
  if (currentPage === 'graphs') clearPeriodSelection();
});

// A round step (1, 2, 2.5 or 5 x 10^n) giving about 4 grid lines above the tallest bar.
function niceStep(maxValue) {
  const raw = maxValue / 4;
  const exp = Math.pow(10, Math.floor(Math.log10(raw)));
  const f = raw / exp;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * exp;
}

function renderStackedBars(containerId, data, key, fmt, counted, custom) {
  const el = document.getElementById(containerId);
  const n = data.labels.length;
  const totals = data.labels.map((_, i) => data.series.reduce((sum, s) => sum + s[key][i], 0));
  const maxTotal = Math.max(0, ...totals);
  if (maxTotal <= 0) {
    el.innerHTML = `<div class="chart-empty">Nothing recorded in this range yet.</div>`;
    return;
  }
  const W = 900, H = 250, left = 56, right = 12, top = 16, bottom = 34;
  const plotW = W - left - right, plotH = H - top - bottom;
  const step = niceStep(maxTotal);
  const ticks = Math.ceil(maxTotal / step);
  const yMax = step * ticks;
  const slot = plotW / n, barW = Math.min(46, slot * 0.62);
  const y = v => top + plotH - (v / yMax) * plotH;

  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${containerId}">`;
  for (let t = 0; t <= ticks; t++) {
    const v = step * t;
    svg += `<line class="grid-line" x1="${left}" x2="${W - right}" y1="${y(v)}" y2="${y(v)}"/>`;
    svg += `<text class="axis-label" x="${left - 8}" y="${y(v) + 4}" text-anchor="end">${fmt(v)}</text>`;
  }
  data.labels.forEach((label, i) => {
    const x = left + slot * i + (slot - barW) / 2;
    const isCounted = counted.has(label);
    // column background: shows what is counted; the whole column is clickable
    svg += `<rect class="period-slot${isCounted ? (custom ? ' selected' : ' counted') : ''}" `
         + `x="${left + slot * i + 1}" y="${top}" width="${slot - 2}" height="${plotH}" rx="4" `
         + `onclick="togglePeriod(event, '${label}')"><title>${escapeHtml(label)}: click to select</title></rect>`;
    svg += `<g class="period-bars${custom && !isCounted ? ' dimmed' : ''}" pointer-events="none">`;
    let base = 0;
    data.series.forEach((s, si) => {
      const v = s[key][i];
      if (v <= 0) return;
      const y0 = y(base), y1 = y(base + v);
      svg += `<rect x="${x}" y="${y1}" width="${barW}" height="${Math.max(1, y0 - y1)}" rx="2" fill="${PALETTE[s.color % PALETTE.length]}">`
           + `<title>${escapeHtml(s.label)} \u2014 ${escapeHtml(label)}: ${fmt(v)}</title></rect>`;
      base += v;
    });
    if (totals[i] > 0) {
      svg += `<text class="bar-total" x="${x + barW / 2}" y="${y(totals[i]) - 4}" text-anchor="middle">${fmt(totals[i])}</text>`;
    }
    svg += '</g>';
    svg += `<text class="axis-label${isCounted ? ' counted' : ''}" x="${left + slot * i + slot / 2}" y="${H - 12}" `
         + `text-anchor="middle" pointer-events="none">${escapeHtml(shortLabel(label, data.period))}</text>`;
  });
  svg += '</svg>';
  // same colour per task in both charts; list only tasks with a value in this chart
  const legend = data.series.map((s, si) => s[key].some(v => v > 0)
    ? `<span class="legend-item"><span class="legend-swatch" style="background:${PALETTE[s.color % PALETTE.length]}"></span>${escapeHtml(s.label)}</span>`
    : ''
  ).join('');
  el.innerHTML = svg + `<div class="legend">${legend}</div>`;
}

function renderPayTable(tasks) {
  const body = document.getElementById('payTableBody');
  if (!tasks.length) {
    body.innerHTML = '<tr><td colspan="6" style="text-align:center; color: var(--text-muted); padding: 16px;">No tasks yet.</td></tr>';
    return;
  }
  body.innerHTML = tasks.map(t => {
    const menu = t.id ? ` data-task-id="${t.id}" oncontextmenu="openTaskMenu(event, '${t.id}')"` : '';
    const tag = t.status === 'ENDED' ? 'tag-ended' : 'tag-active';
    return `
      <tr${menu}>
        <td><strong>${escapeHtml(t.label)}</strong></td>
        <td><span class="status-tag ${tag}">${t.status}</span></td>
        <td>${escapeHtml(t.pay_text)}</td>
        <td class="num-cell">${formatHours(t.hours)}</td>
        <td class="num-cell">${formatHours(t.payable_hours)}</td>
        <td class="num-cell"><strong>${formatMoney(t.payment)}</strong></td>
      </tr>`;
  }).join('');
}
