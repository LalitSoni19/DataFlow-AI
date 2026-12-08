import { UserManager, WebStorageStateStore } from 'oidc-client-ts';

const issuer = import.meta.env.VITE_OIDC_ISSUER;
const clientId = import.meta.env.VITE_OIDC_CLIENT_ID;
export const identity =
  issuer && clientId
    ? new UserManager({
        authority: issuer,
        client_id: clientId,
        redirect_uri: window.location.origin + window.location.pathname,
        post_logout_redirect_uri: window.location.origin + window.location.pathname,
        response_type: 'code',
        scope: import.meta.env.VITE_OIDC_SCOPE || 'openid profile',
        userStore: new WebStorageStateStore({ store: window.sessionStorage }),
        extraQueryParams: import.meta.env.VITE_OIDC_AUDIENCE
          ? { audience: import.meta.env.VITE_OIDC_AUDIENCE }
          : {},
      })
    : null;

export async function token() {
  const user = await identity?.getUser();
  if (!user || user.expired) throw new Error('Your session expired. Sign in again.');
  return user.access_token;
}
