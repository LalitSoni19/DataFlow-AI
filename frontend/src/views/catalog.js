import { button, card, controls, esc, table } from '../ui.js';

export function explorer(page, data, openTable) {
  page.innerHTML = card(
    'Lakehouse catalog',
    `<ul class="catalog">${data.tables
      .map(
        (item) => `
    <li><button class="button-secondary" data-table="${esc(item.table)}">${esc(item.table)}</button>
    <span>${esc(item.description)}</span></li>`,
      )
      .join('')}</ul>`,
  );
  for (const item of page.querySelectorAll('[data-table]'))
    item.onclick = () => openTable(item.dataset.table);
}

export function pipelines(page, data, api, onRestored, notify) {
  const { $, bind } = controls(page, notify);
  const history = data.history.map(
    (id, index) => `<option value="${esc(id)}">Import ${data.history.length - index}</option>`,
  );
  page.innerHTML =
    card(
      'Medallion flow',
      '<ol class="layers"><li>Bronze · Raw</li><li>Silver · Staging</li><li>Gold · Analytics</li></ol>',
    ) +
    card('Pipeline runs', table(data.runs)) +
    card(
      'Restore an import',
      history.length
        ? `<div class="row"><select id="history" aria-label="Previous import">${history.join('')}</select>
      ${button('restore', 'Restore as new version')}</div>`
        : '<p class="empty">No archived imports.</p>',
    );
  if (history.length)
    bind('restore', async () => {
      await api('/api/studio/restore/' + encodeURIComponent($('#history').value), {
        method: 'POST',
      });
      await onRestored();
      notify('Restored as a new version.');
    });
}
