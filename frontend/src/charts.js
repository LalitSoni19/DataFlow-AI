import { esc, fmt } from './ui.js';

const palette = ['#38bdf8', '#5683fa', '#ac8dec', '#d97757', '#efb250', '#45b89b'];
const reported = (value) => value != null && value !== '' && Number.isFinite(Number(value));

export function line(values, mini = false, unit = '') {
  if (!values.length) return mini ? '' : '<p class="empty">No dated records.</p>';
  const series = values.filter((point) => reported(point.value));
  if (mini && series.length < 2) return '';
  if (!series.length) return '<p class="empty">No reported values for this metric.</p>';

  const amounts = series.map((point) => Number(point.value));
  const low = Math.min(0, ...amounts);
  const high = Math.max(0, ...amounts);
  const range = high - low || 1;
  const xs = amounts.map((_, i) =>
    amounts.length === 1 ? 240 : 10 + (i * 460) / (amounts.length - 1),
  );
  const ys = amounts.map((amount) => 140 - ((amount - low) / range) * 125);
  const path = xs.map((x, i) => `${i === 0 ? 'M' : 'L'}${x} ${ys[i]}`).join(' ');
  const points = xs.map((x, i) => {
    const dot = `<circle cx="${x}" cy="${ys[i]}" r="4" fill="#38bdf8"/>`;
    if (mini) return dot;
    const left = i === 0 ? 0 : (xs[i - 1] + x) / 2;
    const right = i === xs.length - 1 ? 480 : (x + xs[i + 1]) / 2;
    const detail = esc(`${series[i].label} · ${fmt(amounts[i])} ${unit}`);
    return `<g class="trend-point" tabindex="0" aria-label="${detail}">${dot}
      <rect x="${left}" width="${right - left}" height="155" fill="transparent"/></g>`;
  });
  const grid = mini
    ? ''
    : '<path d="M10 15H470 M10 77.5H470 M10 140H470" fill="none" stroke="#343d45" stroke-dasharray="3 5"/>';
  const plot = `<svg ${mini ? 'aria-hidden="true"' : 'role="group" aria-label="Monthly trend"'} class="${mini ? 'spark' : 'chart'}" viewBox="0 0 480 155">
    ${grid}<path d="${path} L${xs.at(-1)} 150 L${xs[0]} 150Z" fill="#38bdf81a"/>
    <path d="${path}" fill="none" stroke="#38bdf8" stroke-width="3" class="chart-main-line"/>${points.join('')}</svg>`;
  return mini
    ? plot
    : `<div class="trend-plot${series.length === 1 ? ' single-month' : ''}">${plot}<output class="trend-detail"></output></div>`;
}

export function trendSummary(rows, metric, currency) {
  const months = rows.filter((row) => row.year_month && reported(row[metric]));
  if (!months.length) return '';
  const values = months.map((row) => Number(row[metric]));
  const peak = Math.max(...values);
  const leaders = months.filter((row) => Number(row[metric]) === peak);
  const mean = values.reduce((sum, value) => sum + value, 0) / months.length;
  const unit = metric === 'orders' ? 'orders' : esc(currency);
  const monthLabel =
    leaders.length === 1 ? esc(leaders[0].year_month) : `Tied across ${leaders.length} months`;
  return `<dl class="trend-summary">
    <div><dt>Peak monthly ${esc(metric)}</dt><dd>${fmt(peak)} ${unit}<small>${monthLabel}</small></dd></div>
    <div><dt>Monthly average</dt><dd>${fmt(mean)} ${unit}<small>${months.length} reported ${months.length === 1 ? 'month' : 'months'}</small></dd></div></dl>`;
}

export function donut(rows) {
  const total = rows.reduce((sum, row) => sum + Number(row.orders || 0), 0);
  if (!total) return '<p class="empty">Order counts unavailable.</p>';
  let offset = 0;
  const slices = [];
  const legend = [];
  for (const [index, row] of rows.entries()) {
    const percent = (100 * row.orders) / total;
    const color = palette[index % palette.length];
    const label = esc(row.category);
    const count = fmt(row.orders);
    slices.push(`<circle data-segment="${index}" class="donut-slice" cx="60" cy="60" r="43" pathLength="100" fill="none"
      stroke="${color}" stroke-width="12" stroke-dasharray="${percent} ${100 - percent}" stroke-dashoffset="${-offset}"
      transform="rotate(-90 60 60)"><title>${label} · ${count}</title></circle>`);
    legend.push(`<button data-segment="${index}"><span style="color:${color}" aria-hidden="true">●</span>
      <span>${label}</span><strong>${count}</strong></button>`);
    offset += percent;
  }
  return `<div class="category-chart"><svg role="img" aria-label="Orders by category" class="donut" viewBox="0 0 120 120">
    ${slices.join('')}<text id="donut-value" x="60" y="64" text-anchor="middle" fill="white" font-size="12">${fmt(total)}</text>
    </svg><div class="legend">${legend.join('')}</div></div>`;
}

export function answerChart(rows) {
  const sample = rows[0] || {};
  const label = Object.keys(sample).find((key) => typeof sample[key] === 'string');
  const value = Object.keys(sample).find((key) => typeof sample[key] === 'number');
  if (!label || !value || rows.length < 2) return '';
  const shown = rows.slice(0, 8);
  const max = Math.max(1, ...shown.map((row) => Math.abs(Number(row[value]) || 0)));
  const bars = shown.map(
    (row) => `<div class="chart-row"><span>${esc(row[label])}</span>
    <div class="bar"><i style="width:${(100 * Math.abs(Number(row[value]) || 0)) / max}%"></i></div><span>${fmt(row[value])}</span></div>`,
  );
  return `<div class="answer-chart"><small>${esc(value.replaceAll('_', ' '))}</small>${bars.join('')}</div>`;
}
