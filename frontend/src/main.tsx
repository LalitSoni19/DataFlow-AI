import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { mountStudio } from './studio.js';
import { identity, token } from './identity';

function Studio() {
  const container = useRef<HTMLDivElement>(null);
  const [state, setState] = useState('loading');
  const [error, setError] = useState('');
  useEffect(() => {
    async function checkSession() {
      if (!identity) {
        setState('unconfigured');
        return;
      }
      const params = new URLSearchParams(location.search);
      if (params.has('state') && (params.has('code') || params.has('error'))) {
        await identity.signinRedirectCallback();
        history.replaceState({}, '', location.pathname);
      }
      const user = await identity.getUser();
      setState(user && !user.expired ? 'ready' : 'signed-out');
    }
    checkSession().catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    if (state !== 'ready' || !container.current) return;
    return mountStudio(container.current, {
      apiBase: import.meta.env.VITE_API_BASE_URL || '',
      accessToken: token,
      signOut: () => identity!.signoutRedirect(),
    });
  }, [state]);
  if (error)
    return (
      <main className="auth card" role="alert">
        {error}
      </main>
    );
  if (state === 'unconfigured')
    return (
      <main className="auth card">
        <h1>DataFlow AI</h1>
        <p>Configure the hosted identity provider, or run the isolated local studio preview.</p>
      </main>
    );
  if (state !== 'ready')
    return (
      <main className="auth card">
        <h1>DataFlow AI</h1>
        {state === 'loading' ? (
          <p>Opening workspace…</p>
        ) : (
          <button
            className="button-primary"
            onClick={() => identity?.signinRedirect().catch((e) => setError(e.message))}
          >
            Sign in to your workspace
          </button>
        )}
      </main>
    );
  return <div ref={container} />;
}
createRoot(document.getElementById('root')!).render(<Studio />);
