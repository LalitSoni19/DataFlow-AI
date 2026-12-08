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

    function customerPath() {
      const id = $('#customer-id').value.trim();
      if (!id) throw Error('Enter a customer ID.');
      return '/api/privacy/customers/' + encodeURIComponent(id);
    }

    function showStatus(anonymized) {
      if (!page.isConnected) return;
      $('#privacy-result').textContent = anonymized
        ? 'Customer anonymized.'
        : 'Customer has active personal data.';
      $('#authorize').checked = false;
    }

    bind('privacy-status', async () => {
      const status = await api(customerPath() + '/status');
      showStatus(status.is_anonymized);
    });
    bind('privacy-erase', async () => {
      const path = customerPath();
      if (!$('#authorize').checked) throw Error('Confirm authorization before anonymizing.');
      await api(path + '/delete', { method: 'POST' });
      showStatus(true);
    });
  } catch (e) {
    if (page.isConnected) notify(e.message);
  }
}
