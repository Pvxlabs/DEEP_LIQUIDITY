import { type FormEvent, useCallback, useMemo, useState } from 'react';

import { createArenaApiClient } from '../api/arena-client.ts';
import { createAuthClient } from '../api/auth-client.ts';
import { createPaperTradingClient } from '../api/paper-trading-client.ts';
import { PerpetualArena } from '../arena/PerpetualArena.tsx';
import { PaperTradingPanel } from '../paper-trading/PaperTradingPanel.tsx';

const ACCESS_TOKEN_STORAGE_KEY = 'deep_liquidity.access_token';
const SUPPORTED_SYMBOLS = ['ETH-USDT', 'BTC-USDT', 'SOL-USDT'] as const;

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
  const paperTradingClient = useMemo(() => createPaperTradingClient(apiBaseUrl), [apiBaseUrl]);

  const [accessToken, setAccessToken] = useState<string | null>(() => readStoredToken());
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [symbol, setSymbol] = useState<string>('ETH-USDT');
  const [paperTradingOpen, setPaperTradingOpen] = useState(false);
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
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Authentication failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleLogout = useCallback(() => {
    storeToken(null);
    setAccessToken(null);
    setPaperTradingOpen(false);
    setErrorMessage(null);
  }, []);

  const handleUnauthorized = useCallback(() => {
    storeToken(null);
    setAccessToken(null);
    setPaperTradingOpen(false);
    setErrorMessage('Session expired — please sign in again.');
  }, []);

  if (accessToken !== null) {
    return (
      <div className="dl-runtime-shell">
        <div className="dl-runtime-bar">
          <div className="dl-runtime-status-group">
            <span className="dl-runtime-status">LIVE // BITGET PERP · 100x / 200x</span>
            <label className="dl-symbol-picker" aria-label="Perpetual Contract Symbol">
              <select
                className="dl-symbol-select"
                value={symbol}
                onChange={(e) => setSymbol(e.target.value)}
              >
                {SUPPORTED_SYMBOLS.map((item) => (
                  <option key={item} value={item}>
                    {item} PERP
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="dl-runtime-actions">
            <button
              type="button"
              className={paperTradingOpen ? 'dl-btn-ghost dl-btn-active' : 'dl-btn-ghost'}
              aria-expanded={paperTradingOpen}
              onClick={() => setPaperTradingOpen((open) => !open)}
            >
              PAPER TRADING
            </button>
            <button type="button" className="dl-btn-ghost" onClick={handleLogout}>
              LOGOUT
            </button>
          </div>
        </div>
        {paperTradingOpen && (
          <div className="dl-pt-dock">
            <PaperTradingPanel
              client={paperTradingClient}
              requestContext={{ accessToken }}
              defaultSymbol={symbol}
              onClose={() => setPaperTradingOpen(false)}
            />
          </div>
        )}
        <PerpetualArena
          client={arenaClient}
          accessToken={accessToken}
          symbol={symbol}
          onUnauthorized={handleUnauthorized}
        />
      </div>
    );
  }

  return (
    <main className="dl-lobby">
      <section className="dl-lobby-card" aria-label="DEEP LIQUIDITY Access Terminal">
        <header className="dl-lobby-header">
          <p className="dl-lobby-eyebrow">60s MAX HOLD · 1–10 USDT · 100x / 200x PERP ARENA</p>
          <h1>DEEP//LIQUIDITY</h1>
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
    </main>
  );
}
