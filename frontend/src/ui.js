const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });

export function esc(value) {
  return String(value ?? '—').replace(/[&<>"']/g, (character) => entities[character]);
}

export function fmt(value) {
  return value == null ? '—' : numberFormat.format(value);
}

export function button(id, label, primary = false) {
  return `<button type="button" id="${id}" class="${primary ? 'button-primary' : 'button-secondary'}">${esc(label)}</button>`;
}

export function card(title, content) {
  return `<section class="card"><header><h2>${esc(title)}</h2></header>${content}</section>`;
}

export function table(rows, empty = 'No results available.') {
  if (!rows?.length) return `<p class="empty">${esc(empty)}</p>`;
  const columns = Object.keys(rows[0]);
  const headings = columns.map((key) => `<th scope="col">${esc(key.replaceAll('_', ' '))}</th>`);
  const body = rows.map((row) => {
    const cells = columns.map((key) => `<td>${esc(row[key])}</td>`);
    return `<tr>${cells.join('')}</tr>`;
  });
  return `<div class="scroll"><table><thead><tr>${headings.join('')}</tr></thead><tbody>${body.join('')}</tbody></table></div>`;
}

export function download(name, content, type) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function csv(rows) {
  const columns = Object.keys(rows[0] ?? {});
  const quote = (value) => {
    let text = String(value ?? '');
    if (typeof value === 'string' && /^(?:\s*[=+@-]|[\t\r\n])/.test(text)) text = "'" + text;
    return '"' + text.replaceAll('"', '""') + '"';
  };
  return [columns, ...rows.map((row) => columns.map((key) => row[key]))]
    .map((row) => row.map(quote).join(','))
    .join('\r\n');
}

// Each view owns its DOM nodes. Replacing the view also releases its listeners.
export function controls(root, notify) {
  const $ = (selector) => root.querySelector(selector);
  const on = (element, event, listener) => element.addEventListener(event, listener);
  function bind(id, action) {
    const element = $('#' + id);
    on(element, 'click', async () => {
      if (element.disabled) return;
      element.disabled = true;
      try {
        await action();
      } catch (error) {
        notify(error.message);
      } finally {
        element.disabled = false;
      }
    });
  }
  return { $, on, bind };
}
