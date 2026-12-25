import { type FormEvent, useCallback, useMemo, useState } from 'react';

import { createArenaApiClient } from '../api/arena-client.ts';
import { createAuthClient } from '../api/auth-client.ts';
import { PerpetualArena } from '../arena/PerpetualArena.tsx';

const ACCESS_TOKEN_STORAGE_KEY = 'deep_liquidity.access_token';

function resolveApiBaseUrl(): string {
  const env = import.meta.env as Record<string, string | undefined>;
  const host = typeof window !== 'undefined' ? window.location.hostname || '127.0.0.1' : '127.0.0.1';
  const httpScheme =
    typeof window !== 'undefined' && window.location.protocol === 'https:' ? 'https' : 'http';
  return (env.VITE_GAME_API_BASE_URL?.trim() || `${httpScheme}://${host}:8000`).replace(/\/$/, '');
}

function readStoredToken(): string | null {
  try {
    return window.sessionStorage.getItem(ACCESS_TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

function storeToken(token: string | null): void {
  try {
    if (token === null) {
      window.sessionStorage.removeItem(ACCESS_TOKEN_STORAGE_KEY);
    } else {
      window.sessionStorage.setItem(ACCESS_TOKEN_STORAGE_KEY, token);
    }
  } catch {
    // Ignore storage failures in restricted browser modes.
  }
}

export function AuthenticatedApp() {
  const apiBaseUrl = useMemo(() => resolveApiBaseUrl(), []);
  const authClient = useMemo(() => createAuthClient(apiBaseUrl), [apiBaseUrl]);
  const arenaClient = useMemo(() => createArenaApiClient(apiBaseUrl), [apiBaseUrl]);

  const [accessToken, setAccessToken] = useState<string | null>(() => readStoredToken());
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [symbol] = useState<string>('ETH-USDT');
  const [busy, setBusy] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleAuthSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setErrorMessage(null);
    try {
      if (authMode === 'register') {
        await authClient.register({ email, username, password });
      }
      const response = await authClient.login({ email, password });
      storeToken(response.access_token);
      setAccessToken(response.access_token);
      setAuthModalOpen(false);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Authentication failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleUnauthorized = useCallback(() => {
    storeToken(null);
    setAccessToken(null);
    setErrorMessage('Session expired — please sign in again.');
    setAuthModalOpen(true);
  }, []);

  const handleOpenLogin = useCallback(() => {
    setErrorMessage(null);
    setAuthModalOpen(true);
  }, []);

  const handleLogout = useCallback(() => {
    storeToken(null);
    setAccessToken(null);
    setErrorMessage(null);
  }, []);

  return (
    <div className="dl-runtime-shell">
      <PerpetualArena
        client={arenaClient}
        accessToken={accessToken}
        symbol={symbol}
        onUnauthorized={handleUnauthorized}
        onOpenLogin={handleOpenLogin}
        onLogout={handleLogout}
      />

      {authModalOpen && (
        <div
          className="dl-auth-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="DEEP LIQUIDITY Sign In"
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              setAuthModalOpen(false);
            }
          }}
        >
          <section className="dl-lobby-card">
            <header className="dl-lobby-header">
              <div className="dl-lobby-brand">
                <span className="brand-mark" aria-hidden="true" />
                <h1>DEEP//LIQUIDITY</h1>
              </div>
              <button
                type="button"
                className="dl-modal-close"
                aria-label="Close login modal"
                onClick={() => setAuthModalOpen(false)}
              >
                ✕
              </button>
            </header>

            <form className="dl-lobby-form" onSubmit={handleAuthSubmit}>
              <div className="dl-tab-row" role="tablist">
                <button
                  type="button"
                  role="tab"
                  aria-selected={authMode === 'login'}
                  className={authMode === 'login' ? 'dl-tab active' : 'dl-tab'}
                  onClick={() => setAuthMode('login')}
                >
                  LOGIN
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={authMode === 'register'}
                  className={authMode === 'register' ? 'dl-tab active' : 'dl-tab'}
                  onClick={() => setAuthMode('register')}
                >
                  REGISTER
                </button>
              </div>

              <label className="dl-field">
                <span>EMAIL</span>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="operator@pvxlabs.io"
                />
              </label>

              {authMode === 'register' && (
                <label className="dl-field">
                  <span>USERNAME</span>
                  <input
                    type="text"
                    required
                    minLength={3}
                    maxLength={32}
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="operator_01"
                  />
                </label>
              )}

              <label className="dl-field">
                <span>PASSWORD</span>
                <input
                  type="password"
                  required
                  minLength={12}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 12 characters"
                />
              </label>

              {errorMessage !== null && <p className="dl-error">{errorMessage}</p>}

              <button type="submit" className="dl-btn-primary" disabled={busy}>
                {busy ? 'AUTHENTICATING...' : authMode === 'login' ? 'ENTER ARENA' : 'CREATE & ENTER'}
              </button>
            </form>
          </section>
        </div>
      )}
    </div>
  );
}
