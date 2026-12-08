export function studioApi({ apiBase = '', accessToken }, signal) {
  return async function request(path, { currency, json, ...options } = {}) {
    const url = new URL(apiBase.replace(/\/$/, '') + path, location.origin);
    if (currency) url.searchParams.set('currency', currency);
    const headers = new Headers(options.headers);
    if (accessToken) headers.set('Authorization', 'Bearer ' + (await accessToken()));
    if (json !== undefined) {
      headers.set('Content-Type', 'application/json');
      options.body = JSON.stringify(json);
      options.method = 'POST';
    }
    const response = await fetch(url, { ...options, headers, signal, cache: 'no-store' });
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new Error(
        typeof body?.detail === 'string' ? body.detail : `Request failed (${response.status}).`,
      );
    }
    return response.headers.get('content-type')?.includes('json')
      ? response.json()
      : response.text();
  };
}
