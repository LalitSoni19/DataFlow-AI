import { button, card, controls, download, esc, fmt, table } from '../ui.js';
import { donut, line, trendSummary } from '../charts.js';

function series(data, metric) {
  return data.trend.map((row) => ({ label: row.year_month, value: row[metric] }));
}

function kpiCards(data) {
  const { kpis, currency, runs } = data;
  const metrics = [
    [`Revenue · ${currency}`, kpis.total_revenue, 'revenue'],
    ['Orders', kpis.total_orders, 'orders'],
    ['Active customers', kpis.active_customers],
    ['Acceptance (%)', runs[0]?.quality_score],
  ];
  const cards = metrics.map(([label, value, metric]) => {
    const amount = fmt(value);
    const spark = metric ? line(series(data, metric), true) : '';
    return `<section class="card"><span class="muted">${esc(label)}</span>
      <div class="number${amount.length > 10 ? ' long-value' : ''}">${amount}</div>${spark}</section>`;
  });
  return `<div class="grid kpis">${cards.join('')}</div>`;
}

function reportingBasis(data) {
  const group = data.coverage.find((row) => row.currency_code === data.currency);
  if (!group) return '';
  return `<p class="report-basis">${esc(data.currency)} · ${fmt(group.recognized)} of ${fmt(group.received)} rows meet the sales status rule (completed, paid, fulfilled or delivered). Revenue sums available amounts in this currency.</p>`;
}

export function overview(page, data, state, api, notify) {
  const { $, bind, on } = controls(page, notify);
  const { categories, months, trend } = data;
  const report = months.length
    ? `<div class="row"><select id="month" aria-label="Report month">
    ${months.map((month) => `<option>${esc(month)}</option>`).join('')}</select>
    ${button('report', 'Download monthly report')}</div>`
    : '<p class="empty">No dated sales to report.</p>';
  page.innerHTML =
    kpiCards(data) +
    reportingBasis(data) +
    `
    <div class="grid pair">
      ${card('Monthly trend', '<div class="actions">' + button('revenue', 'Revenue') + button('orders', 'Orders') + '</div><div id="trend"></div>')}
      ${card('Orders by category', donut(categories))}
    </div>` +
    card('Recent pipeline executions', table(data.runs.slice(0, 5))) +
    card('Top products', table(data.products)) +
    card('Monthly reports', report);

  function updateTrend(metric) {
    state.metric = metric;
    for (const key of ['revenue', 'orders'])
      $('#' + key).setAttribute('aria-pressed', String(key === metric));
    const period =
      trend.length > 1
        ? `<small>${esc(trend[0].year_month)} — ${esc(trend.at(-1).year_month)}</small>`
        : '';
    $('#trend').innerHTML =
      line(series(data, metric), false, metric === 'orders' ? 'orders' : data.currency) +
      period +
      trendSummary(trend, metric, data.currency);
    const detail = $('.trend-detail');
    const latest = page.querySelector('.trend-point:last-child')?.getAttribute('aria-label') ?? '';
    if (detail) detail.textContent = latest;
    for (const point of page.querySelectorAll('.trend-point')) {
      const show = () => {
        detail.textContent = point.getAttribute('aria-label');
      };
      const clear = () => {
        detail.textContent = latest;
      };
      for (const event of ['pointerenter', 'focus', 'click']) on(point, event, show);
      for (const event of ['pointerleave', 'blur']) on(point, event, clear);
    }
  }
  updateTrend(state.metric);
  for (const key of ['orders', 'revenue']) bind(key, () => updateTrend(key));

  const total = categories.reduce((sum, row) => sum + Number(row.orders || 0), 0);
  function highlight(index) {
    $('#donut-value').textContent = fmt(index == null ? total : categories[index].orders);
    for (const slice of page.querySelectorAll('.donut-slice')) {
      slice.classList.toggle('dimmed', index != null && slice.dataset.segment !== index);
    }
  }
  for (const item of page.querySelectorAll('[data-segment]')) {
    for (const event of ['mouseenter', 'focus'])
      on(item, event, () => highlight(item.dataset.segment));
    for (const event of ['mouseleave', 'blur']) on(item, event, () => highlight(null));
  }
  if (months.length)
    bind('report', async () => {
      const month = $('#month').value;
      const report = await api('/api/reports/monthly?month=' + encodeURIComponent(month));
      download('sales-' + month + '.md', report, 'text/markdown');
    });
}
