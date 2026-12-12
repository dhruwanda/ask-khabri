'use client';

import { useCallback, useEffect, useState } from 'react';
import { ArrowRight } from 'lucide-react';

const guestKey = 'ask-khabri-guest';

export async function api(path, { body, method, signal, username } = {}) {
  const headers = new Headers();
  if (body !== undefined) headers.set('Content-Type', 'application/json');
  if (username) headers.set('X-Khabri-Profile', username);
  const response = await fetch('/api/' + path, {
    method, signal, cache: 'no-store',
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 204) return null;
  const result = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(typeof result?.detail === 'string' ? result.detail : 'Something went wrong. Try again.');
    error.status = response.status;
    throw error;
  }
  return result;
}

export function Session({ children }) {
  const [profile, setProfile] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [signup, setSignup] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    async function restore() {
      try {
        const wasGuest = window.sessionStorage.getItem(guestKey);
        setProfile(await api(wasGuest ? 'session?guest=true' : 'session', { signal: controller.signal }));
      } catch (problem) {
        if (problem.name !== 'AbortError') setError(problem.message);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    restore();
    return () => controller.abort();
  }, []);

  async function enter(credentials) {
    setBusy(true);
    setError('');
    try {
      const active = credentials
        ? await api('session', { method: 'POST', body: credentials })
        : await api('session?guest=true');
      if (credentials) window.sessionStorage.removeItem(guestKey);
      else window.sessionStorage.setItem(guestKey, '1');
      setProfile(active);
    } catch (problem) {
      setError(problem.message);
    } finally {
      setBusy(false);
    }
  }

  const leave = useCallback(async (expired = false) => {
    if (!expired && !window.sessionStorage.getItem(guestKey)) await api('session', { method: 'DELETE' });
    window.sessionStorage.removeItem(guestKey);
    setProfile(null);
    setSignup(false);
    setError(expired ? 'Your session ended. Sign in again to continue.' : '');
  }, []);

  function showForm(createAccount) {
    setError('');
    setSignup(createAccount);
  }

  function signupAsGuest() {
    window.sessionStorage.removeItem(guestKey);
    setProfile(null);
    showForm(true);
  }

  if (profile) return children(profile, leave, signupAsGuest);
  return (
    <main className="stage">
      <section className="app-frame" aria-label="ask Khabri">
        <header className="app-header landing-header">
          <span className="wordmark"><em>ask</em> Khabri</span>
          <p className="landing-tagline">Your personal AI news agent for contextual, personalised and credible news consumption and evidence backed fact-checking.</p>
        </header>
        <div className="scroll-region auth-region">
          <div className="content auth-content">
            {loading ? <p role="status">Opening Khabri…</p> : (
              <form className="sign-in" key={String(signup)} onSubmit={(event) => {
                event.preventDefault();
                const values = new FormData(event.currentTarget);
                enter({ username: values.get('username'), password: values.get('password'), signup });
              }}>
                <div className="auth-heading">
                  <h1 className="compact-title">{signup ? 'Sign up' : 'Sign in'}</h1>
                  <div className="compact-actions">
                    <button className="compact-action" type="button" onClick={() => showForm(!signup)} disabled={busy}
                      aria-label={signup ? 'Back to sign in' : undefined}>
                      {signup ? 'Sign in' : 'Sign up'}
                    </button>
                    <button className="compact-action" type="button" onClick={() => enter(null)} disabled={busy}>
                      Continue as guest
                    </button>
                  </div>
                </div>
                <div className="auth-fields">
                  <label htmlFor="username">Username</label>
                  <input id="username" name="username" autoComplete="username" autoCapitalize="none" spellCheck={false}
                    minLength={signup ? 3 : 1} maxLength={signup ? 40 : 64} required />
                  <label htmlFor="password">Password</label>
                  <input id="password" name="password" type="password"
                    autoComplete={signup ? 'new-password' : 'current-password'}
                    aria-describedby={signup ? 'password-hint' : undefined}
                    maxLength={1024} required />
                  <button className="compact-action auth-submit" type="submit" disabled={busy}
                    aria-label={signup ? 'Create account' : 'Sign in'}>
                    <ArrowRight size={16} aria-hidden="true" />
                  </button>
                  {signup && <p id="password-hint" className="auth-hint">At least 8 characters.</p>}
                </div>
                {error && <p className="action-error" role="alert">{error}</p>}
              </form>
            )}
          </div>
        </div>
      </section>
    </main>
  );
}
