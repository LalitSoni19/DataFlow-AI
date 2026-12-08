import { button, card, controls, csv, download, esc, table } from '../ui.js';

export function sqlWorkspace(page, data, state, api, notify) {
  const { $, bind } = controls(page, notify);
  const options = Object.keys(data.templates).map((name) => `<option>${esc(name)}</option>`);
  const limits = [50, 100, 200, 500, 1000].map((n) => `<option>${n}</option>`);
  const initial =
    'SELECT * FROM ' + (data.tables[0]?.table || 'analytics.fact_sales') + ' LIMIT 10';
  page.innerHTML =
    card(
      'Interactive SQL scratchpad',
      `
    <div class="row"><label>Query template <select id="template"><option value="">Custom query</option>${options.join('')}</select></label>
    <label>Maximum rows <select id="row-limit">${limits.join('')}</select></label></div>
    <label for="query">Approved analytical SQL</label><textarea id="query">${esc(state.sql ?? initial)}</textarea>
    <div class="row">${button('run', 'Run query', true)}${button('export', 'Download results')}</div>`,
    ) + card('Results', '<div id="results" aria-live="polite"></div>');

  function showResults() {
    $('#results').innerHTML = state.running
      ? '<p role="status">Running query…</p>'
      : table(
          state.rows,
          state.rows ? 'The query returned no rows.' : 'Run a query to see results.',
        );
    $('#run').disabled = state.running;
    $('#export').disabled = !state.rows?.length;
  }
  showResults();
  $('#row-limit').value = String(state.limit);
  $('#row-limit').onchange = (event) => {
    state.limit = Number(event.target.value);
  };
  $('#template').value = state.template;
  $('#template').onchange = (event) => {
    state.template = event.target.value;
    if (state.template) $('#query').value = state.sql = data.templates[state.template];
  };
  $('#query').oninput = (event) => {
    state.sql = event.target.value;
    $('#template').value = state.template = '';
  };
  bind('run', async () => {
    state.sql = $('#query').value;
    state.rows = null;
    state.running = true;
    showResults();
    try {
      const result = await api('/api/studio/query', {
        json: { sql: state.sql, limit: state.limit },
      });
      state.rows = result.rows;
    } finally {
      state.running = false;
      state.onResults?.();
    }
  });
  state.onResults = showResults;
  bind('export', () => download('results.csv', csv(state.rows), 'text/csv'));
}
