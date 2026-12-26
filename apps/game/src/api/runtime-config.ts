export type PublicEnvMap = Record<string, string | undefined>;

function readEnv(environment?: PublicEnvMap): PublicEnvMap {
  if (environment !== undefined) {
    return environment;
  }
  return import.meta.env as unknown as PublicEnvMap;
}

export function normalizeApiBaseUrl(raw: string | undefined | null): string {
  const trimmed = (raw ?? '').trim();
  if (trimmed === '' || trimmed === '/') {
    return '';
  }
  return trimmed.replace(/\/+$/, '');
}

function pickConfiguredBase(environment: PublicEnvMap, keys: readonly string[]): string {
  for (const key of keys) {
    const normalized = normalizeApiBaseUrl(environment[key]);
    if (normalized.length > 0) {
      return normalized;
    }
  }
  return '';
}

/**
 * Resolve the REST API base.
 *
 * Blank or "/" means same-origin, so fetches target `/api/...` and `/auth/...`
 * directly on the page origin. Explicit origins remain supported for split
 * development servers.
 */
export function resolveApiBaseUrl(environment?: PublicEnvMap): string {
  const env = readEnv(environment);
  return pickConfiguredBase(env, ['VITE_GAME_API_BASE_URL', 'VITE_API_BASE_URL']);
}

function toWebSocketBase(raw: string): string {
  return raw.replace(/^https:/i, 'wss:').replace(/^http:/i, 'ws:').replace(/\/+$/, '');
}

function sameOriginRealtimeBase(pathSuffix = ''): string {
  if (typeof window === 'undefined' || !window.location || !window.location.host) {
    return '';
  }
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
  return `${scheme}://${window.location.host}${pathSuffix}`;
}

/**
 * Resolve the WebSocket origin for realtime streams.
 *
 * When unset (or "/"), derive `wss://<host>` on HTTPS pages (automatic `ws://`
 * fallback on HTTP pages) so production never emits mixed-content or cross-origin
 * WebSocket URLs.
 */
export function resolveRealtimeBaseUrl(apiBaseUrl?: string, environment?: PublicEnvMap): string {
  const env = readEnv(environment);
  const apiBase =
    apiBaseUrl !== undefined ? normalizeApiBaseUrl(apiBaseUrl) : resolveApiBaseUrl(env);
  const explicit = pickConfiguredBase(env, [
    'VITE_GAME_REALTIME_BASE_URL',
    'VITE_REALTIME_BASE_URL',
  ]);

  if (explicit.length > 0) {
    if (/^(wss?|https?):\/\//i.test(explicit)) {
      return toWebSocketBase(explicit);
    }
    const suffix = explicit.startsWith('/') ? explicit : `/${explicit}`;
    return sameOriginRealtimeBase(suffix) || explicit;
  }

  if (/^(wss?|https?):\/\//i.test(apiBase)) {
    return toWebSocketBase(apiBase);
  }
  if (apiBase.startsWith('/')) {
    return sameOriginRealtimeBase(apiBase) || apiBase;
  }
  return sameOriginRealtimeBase('');
}

/** Human-visible API origin used by SDK snippets in the settings modal. */
export function resolvePublicApiUrl(apiBaseUrl?: string): string {
  const base =
    apiBaseUrl !== undefined ? normalizeApiBaseUrl(apiBaseUrl) : resolveApiBaseUrl();
  if (/^https?:\/\//i.test(base)) {
    return base;
  }
  if (typeof window !== 'undefined' && window.location) {
    const origin = window.location.origin;
    if (origin && origin !== 'null') {
      return `${origin}${base.startsWith('/') ? base : ''}`;
    }
  }
  return base || 'http://127.0.0.1:8000';
}
