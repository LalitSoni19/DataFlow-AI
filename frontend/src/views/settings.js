import { button, card, controls } from '../ui.js';

export async function showPrivacy(page, api, notify) {
  const { $, bind } = controls(page, notify);

  try {
    const access = await api('/api/privacy/capabilities');
    if (!page.isConnected || !access.manage_customers) return;
    page.insertAdjacentHTML(
      'beforeend',
      card(
        'Customer privacy',
        '<label>Customer ID <input id="customer-id" type="password" autocomplete="off"></label><p><label><input id="authorize" type="checkbox"> I am authorized to permanently anonymize this customer.</label></p>' +
          button('privacy-status', 'Check status') +
          ' ' +
          button('privacy-erase', 'Anonymize customer') +
          '<p role="status" id="privacy-result"></p>',
      ),
    );

    for (const erase of [false, true])
      bind(erase ? 'privacy-erase' : 'privacy-status', async () => {
        const customer = $('#customer-id').value.trim();
        if (!customer) throw Error('Enter a customer ID.');
        if (erase && !$('#authorize').checked)
          throw Error('Confirm authorization before anonymizing.');
        const reply = await api(
          '/api/privacy/customers/' +
            encodeURIComponent(customer) +
            (erase ? '/delete' : '/status'),
          erase ? { method: 'POST' } : {},
        );
        if (!page.isConnected) return;
        $('#privacy-result').textContent =
          erase || reply.is_anonymized
            ? 'Customer anonymized.'
            : 'Customer has active personal data.';
        $('#authorize').checked = false;
      });
  } catch (e) {
    if (page.isConnected) notify(e.message);
  }
}
