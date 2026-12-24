import type { AuthenticatedRequestContext } from './game-client.ts';

const NAKAMA_PREFIX = '/api/v1/realtime/nakama';

export interface NakamaSessionGrant {
  readonly deep_user_id: string;
  readonly deep_session_id: string;
  readonly nakama_user_id: string;
  readonly nakama_session_id: string;
  readonly scoped_token: string;
  readonly issued_at: string;
  readonly expires_at: string;
  readonly replaces_deep_auth: false;
  readonly transport_base_url: string | null;
}

export interface NakamaSessionRevokeResult {
  readonly deep_session_id: string;
  readonly revoked_count: number;
  readonly revoked: boolean;
}

export interface NakamaMatchBinding {
  readonly deep_session_id: string;
  readonly match_id: string;
  readonly room_label: string;
  readonly bound_at: string;
}

export interface NakamaApiClient {
  exchangeSession(context: AuthenticatedRequestContext): Promise<NakamaSessionGrant | null>;
  getMatchBinding(
    gameSessionId: string,
    context: AuthenticatedRequestContext,
  ): Promise<NakamaMatchBinding | null>;
  revokeSession(context: AuthenticatedRequestContext): Promise<NakamaSessionRevokeResult | null>;
}

async function extractErrorDetail(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === 'string' && body.detail.trim().length > 0) {
      return body.detail;
    }
  } catch {
    // Fallback to HTTP status text.
  }
  return `Nakama transport request failed (${response.status}).`;
}

export function createNakamaClient(
  apiBaseUrl: string,
  fetchImpl: typeof fetch = fetch,
): NakamaApiClient {
  const baseUrl = apiBaseUrl.replace(/\/$/, '');

  const buildHeaders = (context: AuthenticatedRequestContext): HeadersInit => ({
    Authorization: `Bearer ${context.accessToken}`,
  });

  return {
    async exchangeSession(context) {
      const response = await fetchImpl(`${baseUrl}${NAKAMA_PREFIX}/session`, {
        method: 'POST',
        headers: buildHeaders(context),
      });
      if (response.status === 503) {
        return null;
      }
      if (!response.ok) {
        throw new Error(await extractErrorDetail(response));
      }
      return (await response.json()) as NakamaSessionGrant;
    },

    async getMatchBinding(gameSessionId, context) {
      const response = await fetchImpl(
        `${baseUrl}${NAKAMA_PREFIX}/sessions/${encodeURIComponent(gameSessionId)}/binding`,
        {
          method: 'GET',
          headers: buildHeaders(context),
        },
      );
      if (response.status === 404 || response.status === 503) {
        return null;
      }
      if (!response.ok) {
        throw new Error(await extractErrorDetail(response));
      }
      return (await response.json()) as NakamaMatchBinding;
    },

    async revokeSession(context) {
      const response = await fetchImpl(`${baseUrl}${NAKAMA_PREFIX}/session`, {
        method: 'DELETE',
        headers: buildHeaders(context),
      });
      if (response.status === 503) {
        return null;
      }
      if (!response.ok) {
        throw new Error(await extractErrorDetail(response));
      }
      return (await response.json()) as NakamaSessionRevokeResult;
    },
  };
}
