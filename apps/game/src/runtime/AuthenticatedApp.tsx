import { type FormEvent, useEffect, useMemo, useState } from 'react';

import { App } from '../App.tsx';
import { createAuthClient } from '../api/auth-client.ts';
import { createGameApiClient, type PublicRuntimeConfig } from '../api/game-client.ts';
import { createNakamaClient } from '../api/nakama-client.ts';
import { createPaperTradingClient } from '../api/paper-trading-client.ts';
import { PaperTradingPanel } from '../paper-trading/PaperTradingPanel.tsx';
import { RealtimeGameClient, type RealtimeSocket } from '../realtime/client.ts';
import type { AuthenticatedGameRuntime } from '../realtime/game-session-runtime.tsx';
import { resolveGameRoute } from '../routes/game-route.ts';

const ACCESS_TOKEN_STORAGE_KEY = 'deep_liquidity.access_token';
const SUPPORTED_SYMBOLS = ['BTC-USDT', 'ETH-USDT', 'SOL-USDT'] as const;

function resolveRuntimeConfig(): PublicRuntimeConfig {
  const env = import.meta.env as Record<string, string | undefined>;
  const host = typeof window !== 'undefined' ? window.location.hostname || '127.0.0.1' : '127.0.0.1';
  const httpScheme = typeof window !== 'undefined' && window.location.protocol === 'https:' ? 'https' : 'http';
  const wsScheme = httpScheme === 'https' ? 'wss' : 'ws';
  const apiBaseUrl = (env.VITE_GAME_API_BASE_URL?.trim() || `${httpScheme}://${host}:8000`).replace(/\/$/, '');
  const realtimeBaseUrl = (
    env.VITE_GAME_REALTIME_BASE_URL?.trim() || `${wsScheme}://${host}:8000`
  ).replace(/\/$/, '');
  return { apiBaseUrl, realtimeBaseUrl };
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
  const config = useMemo(() => resolveRuntimeConfig(), []);
  const authClient = useMemo(() => createAuthClient(config.apiBaseUrl), [config.apiBaseUrl]);
  const gameApiClient = useMemo(() => createGameApiClient(config), [config]);
  const paperTradingClient = useMemo(
    () => createPaperTradingClient(config.apiBaseUrl),
    [config.apiBaseUrl],
  );
  const nakamaClient = useMemo(
    () => createNakamaClient(config.apiBaseUrl),
    [config.apiBaseUrl],
  );

  const [accessToken, setAccessToken] = useState<string | null>(() => readStoredToken());
  const [pathname, setPathname] = useState<string>(() => window.location.pathname);
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [symbol, setSymbol] = useState<string>(SUPPORTED_SYMBOLS[0]);
  const [busy, setBusy] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [paperTradingOpen, setPaperTradingOpen] = useState(false);
  const [nakamaStatus, setNakamaStatus] = useState<{
    state: 'idle' | 'connecting' | 'linked' | 'disabled' | 'error';
    matchId: string | null;
    roomLabel: string | null;
  }>({ state: 'idle', matchId: null, roomLabel: null });

  const route = resolveGameRoute(pathname);

  const runtime = useMemo<AuthenticatedGameRuntime | undefined>(() => {
    if (accessToken === null) {
      return undefined;
    }
    const realtimeClient = new RealtimeGameClient(
      { realtimeBaseUrl: config.realtimeBaseUrl },
      (url: string): RealtimeSocket => {
        const separator = url.includes('?') ? '&' : '?';
        const ws = new WebSocket(`${url}${separator}access_token=${encodeURIComponent(accessToken)}`);
        return {
          get onopen() {
            return ws.onopen ? () => ws.onopen?.(new Event('open')) : null;
          },
          set onopen(handler) {
            ws.onopen = handler ? () => handler() : null;
          },
          get onmessage() {
            return ws.onmessage ? (ev: { readonly data: unknown }) => ws.onmessage?.(ev as MessageEvent) : null;
          },
          set onmessage(handler) {
            ws.onmessage = handler ? (ev) => handler({ data: ev.data }) : null;
          },
          get onerror() {
            return ws.onerror ? () => ws.onerror?.(new Event('error')) : null;
          },
          set onerror(handler) {
            ws.onerror = handler ? () => handler() : null;
          },
          get onclose() {
            return ws.onclose ? () => ws.onclose?.(new CloseEvent('close')) : null;
          },
          set onclose(handler) {
            ws.onclose = handler ? () => handler() : null;
          },
          send: (data: string) => ws.send(data),
          close: (code?: number, reason?: string) => ws.close(code, reason),
        };
      },
    );
    return {
      realtimeClient,
      gameApiClient,
      requestContext: { accessToken },
    };
  }, [accessToken, config.realtimeBaseUrl, gameApiClient]);


  useEffect(() => {
    if (route.kind !== 'session' || accessToken === null) {
      setNakamaStatus({ state: 'idle', matchId: null, roomLabel: null });
      return;
    }
    let cancelled = false;
    setNakamaStatus({ state: 'connecting', matchId: null, roomLabel: null });
    const context = { accessToken };
    void (async () => {
      try {
        const grant = await nakamaClient.exchangeSession(context);
        if (cancelled) {
          return;
        }
        if (grant === null) {
          setNakamaStatus({ state: 'disabled', matchId: null, roomLabel: null });
          return;
        }
        const binding = await nakamaClient.getMatchBinding(route.sessionId, context);
        if (cancelled) {
          return;
        }
        setNakamaStatus({
          state: 'linked',
          matchId: binding?.match_id ?? null,
          roomLabel: binding?.room_label ?? null,
        });
      } catch {
        if (!cancelled) {
          setNakamaStatus({ state: 'error', matchId: null, roomLabel: null });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [accessToken, nakamaClient, route.kind, route.kind === 'session' ? route.sessionId : '']);

  const navigate = (nextPath: string) => {
    window.history.pushState({}, '', nextPath);
    setPathname(nextPath);
  };

  const handleAuthSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setErrorMessage(null);
    try {
      if (authMode === 'register') {
        await authClient.register({ email, username, password });
      }
      const tokens = await authClient.login({ email, password });
      storeToken(tokens.access_token);
      setAccessToken(tokens.access_token);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Authentication failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleCreateSession = async () => {
    if (accessToken === null) {
      return;
    }
    setBusy(true);
    setErrorMessage(null);
    try {
      const created = await gameApiClient.createSession(
        { symbol, mode: 'BREACH' },
        { accessToken },
      );
      navigate(`/game/${created.session_id}`);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Failed to start game session.');
    } finally {
      setBusy(false);
    }
  };

  const handleLogout = async () => {
    const token = accessToken;
    storeToken(null);
    setAccessToken(null);
    setPaperTradingOpen(false);
    navigate('/');
    if (token !== null) {
      try {
        await nakamaClient.revokeSession({ accessToken: token });
      } catch {
        // Best-effort Nakama transport revocation.
      }
      try {
        await authClient.logout(token);
      } catch {
        // Local session already cleared.
      }
    }
  };

  if (route.kind === 'session' && runtime !== undefined) {
    return (
      <div className="dl-runtime-wrapper">
        <div className="dl-runtime-bar">
          <div className="dl-runtime-status-group">
            <span className="dl-runtime-badge">LIVE // BITGET PERP</span>
            <span
              className={`dl-nakama-badge dl-nakama-${nakamaStatus.state}`}
              title={
                nakamaStatus.matchId
                  ? `Nakama Match: ${nakamaStatus.matchId}${nakamaStatus.roomLabel ? ` (${nakamaStatus.roomLabel})` : ''}`
                  : 'Nakama transport status'
              }
            >
              {nakamaStatus.state === 'linked'
                ? nakamaStatus.matchId
                  ? `NAKAMA // ${nakamaStatus.matchId.slice(0, 8)}`
                  : 'NAKAMA // LINKED'
                : nakamaStatus.state === 'connecting'
                  ? 'NAKAMA // LINKING'
                  : nakamaStatus.state === 'disabled'
                    ? 'NAKAMA // STANDBY'
                    : nakamaStatus.state === 'error'
                      ? 'NAKAMA // OFFLINE'
                      : 'NAKAMA // IDLE'}
            </span>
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
            <button type="button" className="dl-btn-ghost" onClick={() => navigate('/')}>
              LOBBY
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
              requestContext={runtime.requestContext}
              defaultSymbol={symbol}
              onClose={() => setPaperTradingOpen(false)}
            />
          </div>
        )}
        <App runtime={runtime} />
      </div>
    );
  }

  return (
    <main className="dl-lobby">
      <section className="dl-lobby-card" aria-label="DEEP LIQUIDITY Access Terminal">
        <header className="dl-lobby-header">
          <p className="dl-lobby-eyebrow">SERVER-AUTHORITATIVE TERMINAL</p>
          <h1>DEEP//LIQUIDITY</h1>
        </header>

        {accessToken === null ? (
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
              {busy ? 'AUTHENTICATING...' : authMode === 'login' ? 'AUTHENTICATE' : 'CREATE & ENTER'}
            </button>
          </form>
        ) : (
          <div className="dl-lobby-form">
            <label className="dl-field">
              <span>PERPETUAL FUTURES FEED (HOT PERP)</span>
              <select value={symbol} onChange={(e) => setSymbol(e.target.value)}>
                {SUPPORTED_SYMBOLS.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
            </label>

            {errorMessage !== null && <p className="dl-error">{errorMessage}</p>}

            <button
              type="button"
              className="dl-btn-primary"
              disabled={busy}
              onClick={handleCreateSession}
            >
              {busy ? 'DEPLOYING SESSION...' : `LAUNCH ${symbol} BREACH`}
            </button>
            <button
              type="button"
              className={paperTradingOpen ? 'dl-btn-ghost dl-btn-active' : 'dl-btn-ghost'}
              aria-expanded={paperTradingOpen}
              onClick={() => setPaperTradingOpen((open) => !open)}
            >
              {paperTradingOpen ? 'HIDE PAPER TRADING' : 'OPEN PAPER TRADING'}
            </button>
            <button type="button" className="dl-btn-ghost" onClick={handleLogout}>
              LOGOUT
            </button>
          </div>
        )}
      </section>
      {accessToken !== null && paperTradingOpen && (
        <div className="dl-pt-lobby-dock">
          <PaperTradingPanel
            client={paperTradingClient}
            requestContext={{ accessToken }}
            defaultSymbol={symbol}
            onClose={() => setPaperTradingOpen(false)}
          />
        </div>
      )}
    </main>
  );
}
