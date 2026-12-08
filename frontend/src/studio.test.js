import test from 'node:test';
import assert from 'node:assert/strict';
import { table, csv } from './ui.js';
import { line, donut } from './charts.js';

test('results escape source fields and distinguish missing from zero', () => {
  const html = table([{ '<field>': '<script>', missing: null, zero: 0 }]);
  assert.ok(html.includes('&lt;field&gt;'));
  assert.ok(html.includes('&lt;script&gt;'));
  assert.ok(html.includes('<td>—</td>'));
  assert.ok(html.includes('<td>0</td>'));
});
test('trend uses observed values including negative amounts and a single data point', () => {
  for (const values of [[-2, 0, 4], [0], [1]]) {
    const html = line(values.map((value, i) => ({ value, label: 'M' + i })));
    assert.ok(html.includes('chart-main-line'));
    assert.ok(!/NaN|Infinity/.test(html));
    assert.equal((html.match(/<circle /g) || []).length, values.length);
  }
});
test('donut segments and labels track actual counts', () => {
  assert.ok(donut([]).includes('unavailable'));
  const html = donut([
    { category: 'Books', orders: 3 },
    { category: 'Home', orders: 1 },
  ]);
  assert.ok(html.includes('75 25'));
  assert.ok(html.includes('25 75'));
  assert.ok(html.includes('Books · 3'));
});

test('CSV exports keep negative numbers numeric and quote text fields', () => {
  assert.equal(
    csv([{ amount: -3, code: '=1+2', name: 'A, "B"' }]),
    '"amount","code","name"\r\n"-3","\'=1+2","A, ""B"""',
  );
});
