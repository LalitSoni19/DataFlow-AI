import { button, esc, fmt, controls } from '../ui.js';

function fileForm(files, dialog) {
  const form = new FormData();
  for (const file of files) form.append('files', file);
  const mapping = {};
  for (const input of dialog.querySelectorAll('[data-role]')) {
    if (input.value.trim()) mapping[input.dataset.role] = input.value.trim();
  }
  if (Object.keys(mapping).length) form.append('mapping', JSON.stringify(mapping));
  return form;
}

function reviewHtml(result) {
  const { model, rows, files, rejected, mapping, notes, revenue_source } = result;
  const mapped = Object.entries(mapping || {}).map(
    ([field, column]) => `<div><dt>${esc(field)}</dt><dd>${esc(column)}</dd></div>`,
  );
  const count = rows == null ? `${fmt(files)} source files` : `${fmt(rows)} rows reviewed`;
  const summary = `<h3>${esc(model)}</h3><p>${count}${rejected == null ? '' : ' · ' + fmt(rejected) + ' rejected'}</p>`;
  if (model !== 'Sales export') return summary;
  const basis = revenue_source
    ? `Revenue uses populated values from ${esc(revenue_source)}.`
    : 'Revenue uses available amounts or derives them from quantity and unit price.';
  return (
    summary +
    (mapped.length ? `<dl class="import-mapping">${mapped.join('')}</dl>` : '') +
    `<p>${basis} Amounts stay in their source currency.</p>` +
    (notes || []).map((note) => `<p class="notice">${esc(note)}</p>`).join('')
  );
}

const mappingFields = {
  revenue: 'Net amount per row',
  currency: 'Currency',
  sales_date: 'Sales date',
  status: 'Order status',
  order_id: 'Order ID',
  quantity: 'Quantity',
  unit_price: 'Unit price',
};

export function openImport(dialog, api, onPublished, onDone, notify) {
  const { $, on, bind } = controls(dialog, notify);
  dialog.innerHTML = `
  <header class="import-header"><h2 id="import-title">Import data</h2>${button('dismiss', 'Close')}</header>
  <div class="import-body">
   <div id="import-source">
    <fieldset class="source-switch"><legend>Data source</legend>
     <label><input type="radio" name="source" value="files" checked>Upload files</label>
     <label><input type="radio" name="source" value="remote">HTTPS source</label>
    </fieldset>
    <div id="file-panel">
     <label class="drop"><strong>Drop your sales exports here</strong>
      <small>CSV, TSV, XLSX, JSON, JSONL or Parquet</small>
      <input id="files" type="file" multiple accept=".csv,.tsv,.xlsx,.json,.jsonl,.parquet">
     </label>
     <ul id="file-list" aria-label="Selected files"></ul>
     <details class="column-options"><summary>Customize column mapping</summary>
      <p>Enter a header from your file to override detection. Leave other fields blank.</p>
      <div>${Object.entries(mappingFields)
        .map(
          ([role, label]) => `<label>${label}<input data-role="${role}" maxlength="128"></label>`,
        )
        .join('')}</div>
     </details>
    </div>
    <div id="remote-panel" hidden>
     <label>Source URL<input id="remote-url" type="url" placeholder="https://" required></label>
     <label>Bearer token (optional)<input id="remote-token" type="password" autocomplete="off"></label>
    </div>
   </div>
   <div id="review" aria-live="polite"></div>
  </div>
  <footer class="import-actions">${button('back', 'Change source')}${button('reviewfiles', 'Preview import', true)}${button('publish', 'Publish reviewed files', true)}${button('done', 'View updated dashboard', true)}</footer>`;
  dialog.setAttribute('aria-labelledby', 'import-title');
  const source = $('#import-source'),
    review = $('#review'),
    fileInput = $('#files');
  let files = [],
    ticket = '';
  const remote = () => dialog.querySelector('input[name=source]:checked').value === 'remote';
  function stage(name) {
    source.hidden = name !== 'source';
    for (const [id, visible] of Object.entries({
      back: name === 'review',
      reviewfiles: name === 'source',
      publish: name === 'review',
      done: name === 'done',
    }))
      $('#' + id).hidden = !visible;
    $('#import-title').textContent = {
      source: 'Import data',
      reading: 'Previewing import',
      review: 'Review import',
      publishing: 'Publishing import',
      done: 'Import complete',
    }[name];
    dialog.scrollTop = 0;
  }
  function selectFiles(selection) {
    files = Array.from(selection);
    $('#file-list').innerHTML = files.map((f) => '<li>' + esc(f.name) + '</li>').join('');
    review.replaceChildren();
  }
  function sourceStage() {
    stage('source');
    ticket = '';
    review.replaceChildren();
    $('#file-panel').hidden = remote();
    $('#remote-panel').hidden = !remote();
  }
  const active = () => dialog.open && review.isConnected;
  sourceStage();
  dialog.showModal();
  dialog.addEventListener('close', () => dialog.replaceChildren(), { once: true });
  bind('dismiss', () => dialog.close());
  bind('back', () => {
    sourceStage();
    dialog.querySelector('input[name=source]:checked').focus();
  });
  dialog.querySelectorAll('[name=source]').forEach((el) => on(el, 'change', sourceStage));
  on(fileInput, 'change', () => selectFiles(fileInput.files));
  const drop = $('.drop');
  on(drop, 'dragover', (e) => {
    e.preventDefault();
    drop.classList.add('over');
  });
  on(drop, 'dragleave', () => drop.classList.remove('over'));
  on(drop, 'drop', (e) => {
    e.preventDefault();
    drop.classList.remove('over');
    selectFiles(e.dataTransfer.files);
  });
  bind('reviewfiles', async () => {
    const url = $('#remote-url');
    if (remote() && !url.reportValidity()) return;
    if (!remote() && !files.length) {
      review.textContent = 'Choose at least one file to preview.';
      fileInput.focus();
      return;
    }
    stage('reading');
    review.innerHTML =
      '<p>Reading your source…</p><progress aria-label="Reading source"></progress>';
    try {
      const result = remote()
        ? await api('/api/studio/preview-url', {
            json: { url: url.value.trim(), token: $('#remote-token').value || null },
          })
        : await api('/api/studio/preview', { method: 'POST', body: fileForm(files, dialog) });
      if (!active()) return;
      ticket = result.ticket;
      review.innerHTML = reviewHtml(result);
      stage('review');
      $('#publish').focus({ preventScroll: true });
    } catch (err) {
      if (active()) {
        sourceStage();
        review.textContent = err.message;
      }
    }
  });
  bind('publish', async () => {
    stage('publishing');
    review.innerHTML =
      '<p>Writing reviewed data to the warehouse…</p><progress aria-label="Publishing import"></progress>';
    let result;
    try {
      result = await api('/api/studio/publish/' + ticket, { method: 'POST' });
    } catch (err) {
      if (active()) {
        sourceStage();
        review.textContent = err.message;
      }
      return;
    }

    if (active()) {
      stage('done');
      review.innerHTML =
        '<h3 class="success">Warehouse updated</h3><p>' +
        fmt(result.accepted) +
        ' accepted rows</p>';
      $('#done').focus();
    }
    await onPublished();
  });
  bind('done', () => {
    dialog.close();
    onDone();
  });
}
