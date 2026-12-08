import { button, card, controls, csv, download, esc, table } from '../ui.js';
import { answerChart } from '../charts.js';

const prompts = ['What is total revenue?', 'Show top products', 'Show monthly revenue'];

function messageHtml(message, index) {
  const question = message.role === 'You';
  const parameters = message.parameters?.length
    ? `<p>Parameters: ${esc(JSON.stringify(message.parameters))}</p>`
    : '';
  const trace = message.sql
    ? `<details><summary>Generated SQL</summary><pre>${esc(message.sql)}</pre>
    ${parameters}<button class="button-secondary" data-copy="${index}">Copy SQL</button></details>`
    : '';
  let results = '';
  if (message.rows?.length) {
    const first = message.rows[0];
    const chart =
      'customer_rank' in first || 'currency_code' in first ? '' : answerChart(message.rows);
    results =
      chart +
      table(message.rows) +
      `<button class="button-secondary" data-answer="${index}">Download answer CSV</button>`;
  }
  return `<article class="message ${question ? 'question' : 'answer'}">
    <span class="eyebrow">${esc(message.role)}</span><p class="message-text">${esc(message.text)}</p>
    ${trace}${results}${message.source ? `<small>${esc(message.source)}</small>` : ''}</article>`;
}

export function analyst(page, state, api, notify) {
  const { $, bind } = controls(page, notify);
  page.innerHTML = card(
    'AI Analyst',
    `
    ${button('reset', 'New chat')}<div id="messages" aria-live="polite"></div>
    <div class="chips">${prompts.map((q) => `<button class="button-secondary" data-prompt>${q}</button>`).join('')}</div>
    <form id="ask"><textarea id="question" required minlength="3" maxlength="1000" placeholder="Ask about your sales data" aria-label="Question"></textarea>
    <button class="button-primary">Ask your data</button></form>`,
  );

  function update() {
    $('#messages').innerHTML = state.messages.map(messageHtml).join('');
    $('#ask button').textContent = state.working ? 'Analyzing…' : 'Ask your data';
    for (const el of page.querySelectorAll('#ask button, #reset, [data-prompt]'))
      el.disabled = state.working;
  }
  state.onMessages = update;
  update();
  bind('reset', () => {
    state.messages = [];
    $('#question').value = '';
    update();
    $('#question').focus();
  });
  $('#messages').onclick = async (event) => {
    const target = event.target.closest('button');
    if (!target) return;
    if (target.hasAttribute('data-answer')) {
      download('answer.csv', csv(state.messages[target.dataset.answer].rows), 'text/csv');
    } else if (target.hasAttribute('data-copy')) {
      try {
        await navigator.clipboard.writeText(state.messages[target.dataset.copy].sql);
        notify('SQL copied.');
      } catch {
        notify('Select the SQL above to copy it.');
      }
    }
  };
  for (const chip of page.querySelectorAll('[data-prompt]')) {
    chip.onclick = () => {
      $('#question').value = chip.textContent;
      $('#ask').requestSubmit();
    };
  }
  $('#ask').onsubmit = async (event) => {
    event.preventDefault();
    const question = $('#question').value.trim();
    if (state.working || question.length < 3) return;
    state.working = true;
    state.messages.push({ role: 'You', text: question });
    $('#question').value = '';
    update();
    try {
      const reply = await api('/api/ask', { json: { question } });
      state.messages.push({
        role: 'DataFlow AI',
        text: reply.answer,
        sql: reply.sql,
        parameters: reply.parameters,
        rows: reply.rows,
        source: [reply.provider, ...(reply.source_documents || []), reply.warning]
          .filter(Boolean)
          .join(' · '),
      });
    } catch (error) {
      state.messages.push({ role: 'DataFlow AI', text: error.message });
    } finally {
      state.working = false;
      state.onMessages?.();
    }
  };
}
