import { type FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { createArenaApiClient } from '../api/arena-client.ts';
import { createAuthClient } from '../api/auth-client.ts';
import { PerpetualArena } from '../arena/PerpetualArena.tsx';

const ACCESS_TOKEN_STORAGE_KEY = 'deep_liquidity.access_token';
const REFRESH_TOKEN_STORAGE_KEY = 'deep_liquidity.refresh_token';
const ACCESS_EXPIRES_AT_STORAGE_KEY = 'deep_liquidity.access_expires_at';
const USER_EMAIL_STORAGE_KEY = 'sniped.user_email';
const PROACTIVE_REFRESH_LEAD_MS = 90_000;

interface StoredSession {
  readonly accessToken: string | null;
  readonly refreshToken: string | null;
  readonly expiresAtMs: number | null;
  readonly userEmail: string | null;
}

function resolveApiBaseUrl(): string {
  const env = import.meta.env as Record<string, string | undefined>;
  const host = typeof window !== 'undefined' ? window.location.hostname || '127.0.0.1' : '127.0.0.1';
  const httpScheme =
    typeof window !== 'undefined' && window.location.protocol === 'https:' ? 'https' : 'http';
  return (env.VITE_GAME_API_BASE_URL?.trim() || `${httpScheme}://${host}:8000`).replace(/\/$/, '');
}

function readStoredSession(): StoredSession {
  try {
    const accessToken =
      window.localStorage.getItem(ACCESS_TOKEN_STORAGE_KEY) ??
      window.sessionStorage.getItem(ACCESS_TOKEN_STORAGE_KEY);
    const refreshToken = window.localStorage.getItem(REFRESH_TOKEN_STORAGE_KEY);
    const rawExp = window.localStorage.getItem(ACCESS_EXPIRES_AT_STORAGE_KEY);
    const parsedExp = rawExp ? Number(rawExp) : NaN;
    const expiresAtMs = Number.isFinite(parsedExp) ? parsedExp : null;
    const userEmail = window.localStorage.getItem(USER_EMAIL_STORAGE_KEY);
    return { accessToken, refreshToken, expiresAtMs, userEmail };
  } catch {
    return { accessToken: null, refreshToken: null, expiresAtMs: null, userEmail: null };
  }
}

function persistSession(
  accessToken: string | null,
  refreshToken: string | null,
  expiresAtMs: number | null,
): void {
  try {
    if (accessToken === null) {
      window.localStorage.removeItem(ACCESS_TOKEN_STORAGE_KEY);
      window.sessionStorage.removeItem(ACCESS_TOKEN_STORAGE_KEY);
    } else {
      window.localStorage.setItem(ACCESS_TOKEN_STORAGE_KEY, accessToken);
      window.sessionStorage.removeItem(ACCESS_TOKEN_STORAGE_KEY);
    }
    if (refreshToken === null) {
      window.localStorage.removeItem(REFRESH_TOKEN_STORAGE_KEY);
    } else {
      window.localStorage.setItem(REFRESH_TOKEN_STORAGE_KEY, refreshToken);
    }
    if (expiresAtMs === null) {
      window.localStorage.removeItem(ACCESS_EXPIRES_AT_STORAGE_KEY);
    } else {
      window.localStorage.setItem(ACCESS_EXPIRES_AT_STORAGE_KEY, String(expiresAtMs));
    }
  } catch {
    // Ignore storage failures in restricted browser modes.
  }
}

export function AuthenticatedApp() {
  const apiBaseUrl = useMemo(() => resolveApiBaseUrl(), []);
  const authClient = useMemo(() => createAuthClient(apiBaseUrl), [apiBaseUrl]);
  const arenaClient = useMemo(() => createArenaApiClient(apiBaseUrl), [apiBaseUrl]);

  const initialSession = useMemo(() => readStoredSession(), []);
  const [accessToken, setAccessToken] = useState<string | null>(initialSession.accessToken);
  const [refreshToken, setRefreshToken] = useState<string | null>(initialSession.refreshToken);
  const [expiresAtMs, setExpiresAtMs] = useState<number | null>(initialSession.expiresAtMs);
  const [userEmail, setUserEmail] = useState<string | null>(initialSession.userEmail);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [symbol, setSymbol] = useState<string>('ETH-USDT');
  const [busy, setBusy] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const refreshTokenRef = useRef<string | null>(refreshToken);
  refreshTokenRef.current = refreshToken;
  const refreshInFlightRef = useRef<Promise<boolean> | null>(null);

  const applySessionTokens = useCallback(
    (tokens: { readonly access_token: string; readonly refresh_token: string; readonly expires_in: number }) => {
      const nextExpiresAt = Date.now() + Math.max(60, tokens.expires_in) * 1000;
      persistSession(tokens.access_token, tokens.refresh_token, nextExpiresAt);
      setAccessToken(tokens.access_token);
      setRefreshToken(tokens.refresh_token);
      setExpiresAtMs(nextExpiresAt);
    },
    [],
  );

  const clearSession = useCallback(() => {
    persistSession(null, null, null);
    try {
      window.localStorage.removeItem(USER_EMAIL_STORAGE_KEY);
    } catch {
      // ignore storage errors
    }
    setAccessToken(null);
    setRefreshToken(null);
    setExpiresAtMs(null);
    setUserEmail(null);
  }, []);

  const attemptSilentRefresh = useCallback(async (): Promise<boolean> => {
    const activeRefresh = refreshTokenRef.current;
    if (!activeRefresh) {
      return false;
    }
    if (refreshInFlightRef.current) {
      return refreshInFlightRef.current;
    }
    const task = authClient
      .refresh(activeRefresh)
      .then((rotated) => {
        applySessionTokens(rotated);
        return true;
      })
      .catch(() => false)
      .finally(() => {
        refreshInFlightRef.current = null;
      });
    refreshInFlightRef.current = task;
    return task;
  }, [applySessionTokens, authClient]);

  // Proactively rotate access token 90s before expiry so play sessions never drop
  useEffect(() => {
    if (!accessToken || !refreshToken) {
      return;
    }
    const targetMs = expiresAtMs ?? Date.now() + 10 * 60 * 1000;
    const delayMs = Math.max(1_000, targetMs - Date.now() - PROACTIVE_REFRESH_LEAD_MS);
    const timer = window.setTimeout(() => {
      void attemptSilentRefresh();
    }, delayMs);
    return () => {
      window.clearTimeout(timer);
    };
  }, [accessToken, refreshToken, expiresAtMs, attemptSilentRefresh]);

  const handleAuthSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setErrorMessage(null);
    try {
      if (authMode === 'register') {
        await authClient.register({ email, username, password });
      }
      const response = await authClient.login({ email, password });
      applySessionTokens(response);
      const normalizedEmail = email.trim();
      setUserEmail(normalizedEmail || null);
      try {
        if (normalizedEmail) {
          window.localStorage.setItem(USER_EMAIL_STORAGE_KEY, normalizedEmail);
        }
      } catch {
        // ignore storage errors
      }
      setAuthModalOpen(false);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Authentication failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleUnauthorized = useCallback(() => {
    void attemptSilentRefresh().then((ok) => {
      if (ok) {
        return;
      }
      clearSession();
      setErrorMessage('Session expired — please sign in again.');
      setAuthModalOpen(true);
    });
  }, [attemptSilentRefresh, clearSession]);

  const handleOpenLogin = useCallback(() => {
    setErrorMessage(null);
    setAuthModalOpen(true);
  }, []);

  const handleLogout = useCallback(() => {
    clearSession();
    setErrorMessage(null);
  }, [clearSession]);

  return (
    <div className="dl-runtime-shell">
      <PerpetualArena
        client={arenaClient}
        accessToken={accessToken}
        userEmail={userEmail}
        symbol={symbol}
        onSelectSymbol={setSymbol}
        onUnauthorized={handleUnauthorized}
        onOpenLogin={handleOpenLogin}
        onLogout={handleLogout}
      />

      {authModalOpen && (
        <div
          className="dl-auth-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="SNIPED Sign In"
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
                <h1>SNIPED</h1>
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
