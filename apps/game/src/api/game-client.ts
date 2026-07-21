import type { ActionIntent } from '../engine/action-intent.ts';
import type {
  GameSessionStatus,
  ServerBattleState,
  ServerSessionState,
} from '../state/game-state.ts';

export interface PublicRuntimeConfig {
  readonly apiBaseUrl: string;
  readonly realtimeBaseUrl: string;
}

export interface AuthenticatedRequestContext {
  readonly accessToken: string;
}

export interface CreateSessionRequest {
  readonly symbol: string;
  readonly mode: string;
}

export interface CreatedSession extends ServerSessionState {
  readonly symbol: string;
  readonly mode: string;
  readonly start_time: string;
}

export interface SessionStateResponse extends ServerSessionState {
  readonly end_time: string | null;
  readonly result: Record<string, unknown> | null;
}

export interface BattleStateResponse extends ServerBattleState {
  readonly state: 'INITIALIZING' | 'ACTIVE' | 'FINISHED';
}

export interface ActionResponse {
  readonly event_id: string;
  readonly state_revision: number;
}

export interface GameApiClient {
  createSession(
    request: CreateSessionRequest,
    context: AuthenticatedRequestContext,
  ): Promise<CreatedSession>;
  getSession(sessionId: string, context: AuthenticatedRequestContext): Promise<SessionStateResponse>;
  getBattleState(
    sessionId: string,
    context: AuthenticatedRequestContext,
  ): Promise<BattleStateResponse>;
  submitAction(
    sessionId: string,
    intent: ActionIntent,
    context: AuthenticatedRequestContext,
  ): Promise<ActionResponse>;
}

export function readPublicRuntimeConfig(environment: Record<string, string | undefined>): PublicRuntimeConfig {
  const apiBaseUrl = environment.VITE_GAME_API_BASE_URL?.trim();
  const realtimeBaseUrl = environment.VITE_GAME_REALTIME_BASE_URL?.trim();
  if (apiBaseUrl === undefined || apiBaseUrl.length === 0) {
    throw new Error('VITE_GAME_API_BASE_URL is required.');
  }
  if (realtimeBaseUrl === undefined || realtimeBaseUrl.length === 0) {
    throw new Error('VITE_GAME_REALTIME_BASE_URL is required.');
  }
  return {
    apiBaseUrl: apiBaseUrl.replace(/\/$/, ''),
    realtimeBaseUrl: realtimeBaseUrl.replace(/\/$/, ''),
  };
}

export function createGameApiClient(
  config: PublicRuntimeConfig,
  fetchImplementation: typeof fetch = fetch,
): GameApiClient {
  const request = async <T>(
    path: string,
    context: AuthenticatedRequestContext,
    init: RequestInit = {},
  ): Promise<T> => {
    const response = await fetchImplementation(`${config.apiBaseUrl}${path}`, {
      ...init,
      headers: {
        Authorization: `Bearer ${context.accessToken}`,
        'Content-Type': 'application/json',
        ...init.headers,
      },
    });
    if (!response.ok) {
      throw new Error(`Game API request failed with status ${response.status}.`);
    }
    return (await response.json()) as T;
  };

  return {
    createSession: (payload, context) =>
      request<CreatedSession>('/api/v1/game/session', context, {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    getSession: (sessionId, context) =>
      request<SessionStateResponse>(`/api/v1/game/session/${sessionId}`, context),
    getBattleState: (sessionId, context) =>
      request<BattleStateResponse>(`/api/v1/game/session/${sessionId}/state`, context),
    submitAction: (sessionId, intent, context) =>
      request<ActionResponse>('/api/v1/game/action', context, {
        method: 'POST',
        body: JSON.stringify({ session_id: sessionId, action_type: intent.type }),
      }),
  };
}

export type { GameSessionStatus };
