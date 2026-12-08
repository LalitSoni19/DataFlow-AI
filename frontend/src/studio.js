import { studioApi } from './api.js';
import { icons } from './icons.js';
import { button, card, controls, esc, table } from './ui.js';
import { analyst } from './views/analyst.js';
import { explorer, pipelines } from './views/catalog.js';
import { openImport } from './views/import-dialog.js';
import { overview } from './views/overview.js';
import { showPrivacy } from './views/settings.js';
import { sqlWorkspace } from './views/sql.js';

// Existing standalone consumers also import the presentation helpers from this entry.
export { table } from './ui.js';
export { donut, line, trendSummary } from './charts.js';

const routes = {
  overview: ['Overview', 'Sales performance and warehouse activity'],
  explorer: ['Data Explorer', 'Inspect your analytical tables'],
  analyst: ['AI Analyst', 'Ask questions grounded in your warehouse'],
  sql: ['SQL Workspace', 'Query approved reporting fields'],
  pipelines: ['Pipelines', 'Follow ingestion and transformation runs'],
  quality: ['Data Quality', 'Review validation results and rejected records'],
  settings: ['Settings', 'Your workspace connection'],
};

function workspaceState() {
  return {
    sql: { sql: null, template: '', limit: 200, rows: null, running: false },
    analyst: { messages: [], working: false },
    metric: 'revenue',
  };
}

function shell(signOut) {
  const links = Object.entries(routes).map(
    ([id, [label]]) => `<a class="nav-item" href="#${id}">${icons[id]}${label}</a>`,
  );
  return `<div class="shell">
    <aside class="rail" id="navigation">
      <a class="brand" href="#overview" aria-label="DataFlow AI overview"><b class="mark" aria-hidden="true">D</b>DataFlow AI</a>
      ${button('closemenu', 'Close menu')}
      <nav aria-label="Workspace">${links.join('')}</nav>
      ${signOut ? button('signout', 'Sign out') : ''}
    </aside>
    <div class="content">
      <header class="toolbar"><div class="row">
        <button id="menu" class="button-secondary" aria-label="Open navigation" aria-controls="navigation" aria-expanded="false">☰</button>
        <div><h1></h1><p></p></div></div>
        <div class="actions"><span id="currencies"></span>${button('import', '＋ Import Data', true)}</div>
      </header>
      <main class="page" tabindex="-1"></main>
    </div>
  </div><dialog class="dialog"></dialog><div class="toast" role="status"></div>`;
}

export function mountStudio(root, options = {}) {
  const lifetime = new AbortController();
  const request = studioApi(options, lifetime.signal);
  let data = null;
  let state = workspaceState();
  let revision = 0;
  let loadError = '';
  let toastTimer;
  let loading = false;
  const { $, bind } = controls(root, notify);
  root.innerHTML = shell(options.signOut);

  function notify(message) {
    if (lifetime.signal.aborted) return;
    clearTimeout(toastTimer);
    $('.toast').textContent = message;
    toastTimer = setTimeout(() => {
      $('.toast').textContent = '';
    }, 5000);
  }

  async function refresh(currency = data?.currency) {
    const current = ++revision;
    loading = true;
    render();
    try {
      const next = await request('/api/studio/overview', { currency });
      if (current !== revision) return;
      if (next.currency !== data?.currency) state = workspaceState();
      data = next;
      loadError = '';
    } catch (error) {
      if (current !== revision || lifetime.signal.aborted) return;
      loadError = error.message;
    } finally {
      if (current === revision && !lifetime.signal.aborted) {
        loading = false;
        render();
      }
    }
  }

  async function reloadDataset() {
    state = workspaceState();
    data = null;
    await refresh('');
  }

  function menu(open) {
    $('.rail').classList.toggle('open', open);
    $('#menu').setAttribute('aria-expanded', String(open));
    $('.content').inert = open;
    if (open) $('#closemenu').focus();
  }
  function closeMenu() {
    menu(false);
    $('#menu').focus();
  }
  bind('menu', () => menu(true));
  bind('closemenu', closeMenu);
  if (options.signOut) bind('signout', options.signOut);
  bind('import', () =>
    openImport(
      $('dialog'),
      request,
      reloadDataset,
      () => {
        location.hash = 'overview';
      },
      notify,
    ),
  );
  const mobile = matchMedia('(max-width: 900px)');
  mobile.addEventListener('change', () => menu(false), { signal: lifetime.signal });
  root.onkeydown = (event) => {
    if (event.key === 'Escape' && $('.rail').classList.contains('open')) closeMenu();
  };
  $('.rail').onclick = (event) => {
    if (event.target.closest('a')) {
      menu(false);
      $('main').focus();
    }
  };
  window.addEventListener(
    'hashchange',
    () => {
      menu(false);
      render();
      $('main').focus({ preventScroll: true });
      window.scrollTo(0, 0);
    },
    { signal: lifetime.signal },
  );

  function render() {
    const hash = location.hash.slice(1);
    const id = Object.hasOwn(routes, hash) ? hash : 'overview';
    const [title, subtitle] = routes[id];
    $('.toolbar h1').textContent = title;
    $('.toolbar p').textContent = subtitle;
    for (const link of root.querySelectorAll('nav a')) {
      if (link.hash === '#' + id) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    const codes = data?.coverage ?? [];
    $('#currencies').innerHTML = codes.length
      ? `<select aria-label="Reporting currency">
      ${codes.map((row) => `<option>${esc(row.currency_code)}</option>`).join('')}</select>`
      : '';
    if (codes.length) {
      const select = $('#currencies select');
      select.value = data.currency;
      select.disabled = loading;
      select.onchange = () => refresh(select.value);
    }
    const page = document.createElement('div');
    $('.page').replaceChildren(page);
    state.sql.onResults = null;
    state.analyst.onMessages = null;
    if (loading) {
      page.innerHTML = card('Opening workspace', '<p role="status">Loading warehouse data…</p>');
      return;
    }
    if (loadError) {
      page.innerHTML = card(
        'Workspace unavailable',
        `<p role="alert">${esc(loadError)}</p>${button('retry', 'Reconnect')}`,
      );
      bind('retry', () => refresh());
      return;
    }
    const api = (path, options) => request(path, { ...options, currency: data.currency });
    if (id === 'settings') {
      page.innerHTML = card(
        'Workspace settings',
        `<p>Warehouse · ${esc(data.storage)}</p><p>AI and database credentials are managed on the server.</p>`,
      );
      showPrivacy(page, api, notify);
    } else if (!data.ready) {
      page.innerHTML = card(
        'Start your workspace',
        `<p>Import a sales export or build the sample warehouse to explore your first metrics.</p>
        <div class="row">${button('first-import', 'Import sales files', true)}${button('sample', 'Build sample warehouse')}</div>`,
      );
      bind('first-import', () => $('#import').click());
      bind('sample', async () => {
        await api('/api/studio/sample', { method: 'POST' });
        await reloadDataset();
      });
    } else {
      switch (id) {
        case 'overview':
          overview(page, data, state, api, notify);
          break;
        case 'analyst':
          analyst(page, state.analyst, api, notify);
          break;
        case 'sql':
          sqlWorkspace(page, data, state.sql, api, notify);
          break;
        case 'quality':
          page.innerHTML = card('Dataset validation', table(data.quality));
          break;
        case 'pipelines':
          pipelines(page, data, api, reloadDataset, notify);
          break;
        case 'explorer':
          explorer(page, data, (name) => {
            state.sql = { ...workspaceState().sql, sql: 'SELECT * FROM ' + name + ' LIMIT 20' };
            location.hash = 'sql';
          });
          break;
      }
    }
  }
  refresh();
  return () => {
    lifetime.abort();
    clearTimeout(toastTimer);
    state.sql.onResults = null;
    state.analyst.onMessages = null;
    root.onkeydown = null;
    root.replaceChildren();
  };
}
