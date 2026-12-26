import { resolveRealtimeBaseUrl } from '../api/runtime-config.ts';
import type { ActionIntent } from '../engine/action-intent.ts';
import type { GameState } from '../state/game-state.ts';
import {
  createActionIntentMessage,
  parseRealtimeServerMessage,
  projectStateUpdate,
  type BossEventMessage,
  type MarketStateMessage,
  type RealtimeControlMessage,
  type RealtimeErrorMessage,
  type StateUpdateMessage,
} from './contracts.ts';

export type RealtimeConnectionState =
  | 'CONNECTING'
  | 'CONNECTED'
  | 'RECONNECTING'
  | 'DISCONNECTED';

export interface RealtimeSocketMessageEvent {
  readonly data: unknown;
}

export interface RealtimeSocketCloseEvent {
  readonly code: number;
  readonly reason: string;
}

export interface RealtimeSocket {
  onopen: (() => void) | null;
  onmessage: ((event: RealtimeSocketMessageEvent) => void) | null;
  onerror: (() => void) | null;
  onclose: ((event: RealtimeSocketCloseEvent) => void) | null;
  send(data: string): void;
  close(code?: number, reason?: string): void;
}

export type RealtimeSocketFactory = (url: string) => RealtimeSocket;

export interface RealtimeGameClientConfig {
  readonly realtimeBaseUrl: string;
  readonly reconnectInitialDelayMs?: number;
  readonly reconnectMaximumDelayMs?: number;
}

export interface RealtimeConnectionHandlers {
  readonly onConnectionState?: (state: RealtimeConnectionState) => void;
  readonly onStateProjection?: (projection: StateUpdateMessage) => void;
  readonly onStateUpdate?: (state: GameState) => void;
  readonly onBossEvent?: (event: BossEventMessage) => void;
  readonly onMarketState?: (state: MarketStateMessage) => void;
  readonly onStaleState?: (state: StateUpdateMessage) => void;
  readonly onRevisionGap?: (expectedRevision: number, receivedRevision: number) => void;
  readonly onError?: (message: string) => void;
}

export interface RealtimeConnection {
  disconnect(): void;
}

export interface ActionIntentSender {
  send(sessionId: string, intent: ActionIntent): Promise<void>;
}

export function createGameStreamUrl(realtimeBaseUrl: string, sessionId: string): string {
  const raw = realtimeBaseUrl.trim().replace(/\/$/, '');
  const base = raw.length === 0 || raw === '/' ? resolveRealtimeBaseUrl() : raw;
  if (base.length === 0) {
    throw new Error('Realtime base URL is required.');
  }
  const normalizedBase = base.replace(/^http:/i, 'ws:').replace(/^https:/i, 'wss:');
  if (!/^wss?:\/\//i.test(normalizedBase)) {
    throw new Error('Realtime base URL must use ws, wss, http, or https.');
  }
  return `${normalizedBase}/api/v1/game/${sessionId}/stream`;
}

export function createBrowserRealtimeSocketFactory(): RealtimeSocketFactory {
  return (url) => new WebSocket(url) as unknown as RealtimeSocket;
}

export function createGameRealtimeClient(
  config: RealtimeGameClientConfig,
  socketFactory: RealtimeSocketFactory = createBrowserRealtimeSocketFactory(),
): RealtimeGameClient {
  return new RealtimeGameClient(config, socketFactory);
}

export class RealtimeGameClient {
  private readonly reconnectInitialDelayMs: number;
  private readonly reconnectMaximumDelayMs: number;

  constructor(
    private readonly config: RealtimeGameClientConfig,
    private readonly socketFactory: RealtimeSocketFactory,
  ) {
    this.reconnectInitialDelayMs = config.reconnectInitialDelayMs ?? 250;
    this.reconnectMaximumDelayMs = config.reconnectMaximumDelayMs ?? 5_000;
  }

  connect(sessionId: string, handlers: RealtimeConnectionHandlers): RealtimeConnection {
    return new ManagedRealtimeConnection(
      createGameStreamUrl(this.config.realtimeBaseUrl, sessionId),
      sessionId,
      this.socketFactory,
      handlers,
      this.reconnectInitialDelayMs,
      this.reconnectMaximumDelayMs,
    );
  }
}

class ManagedRealtimeConnection implements RealtimeConnection {
  private socket: RealtimeSocket | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private reconnectAttempt = 0;
  private lastStateRevision = 0;
  private readonly receivedEventIds = new Set<string>();
  private disconnected = false;
  private subscriptionSent = false;

  constructor(
    private readonly url: string,
    private readonly sessionId: string,
    private readonly socketFactory: RealtimeSocketFactory,
    private readonly handlers: RealtimeConnectionHandlers,
    private readonly reconnectInitialDelayMs: number,
    private readonly reconnectMaximumDelayMs: number,
  ) {
    this.open('CONNECTING');
  }

  disconnect(): void {
    this.disconnected = true;
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.socket?.close(1000, 'Client disconnected.');
    this.socket = null;
    this.handlers.onConnectionState?.('DISCONNECTED');
  }

  private open(connectionState: RealtimeConnectionState): void {
    this.handlers.onConnectionState?.(connectionState);
    this.subscriptionSent = false;
    const socket = this.socketFactory(this.url);
    this.socket = socket;
    socket.onopen = () => {
      if (this.disconnected || socket !== this.socket) {
        return;
      }
      this.reconnectAttempt = 0;
      this.handlers.onConnectionState?.('CONNECTED');
      this.sendControlMessage({ type: 'AUTHENTICATE' });
    };
    socket.onmessage = (event) => this.handleMessage(socket, event.data);
    socket.onerror = () => this.handlers.onError?.('Realtime connection error.');
    socket.onclose = () => this.handleClose(socket);
  }

  private handleMessage(socket: RealtimeSocket, value: unknown): void {
    if (this.disconnected || socket !== this.socket) {
      return;
    }
    let message;
    try {
      message = parseRealtimeServerMessage(parseSocketPayload(value));
    } catch (error) {
      this.handlers.onError?.(error instanceof Error ? error.message : 'Invalid realtime message.');
      this.disconnected = true;
      socket.close(1008, 'Invalid realtime message.');
      return;
    }

    if (message.type === 'AUTHENTICATED') {
      if (!this.subscriptionSent) {
        this.subscriptionSent = true;
        this.sendControlMessage({ type: 'SUBSCRIBE_SESSION', session_id: this.sessionId });
      }
      return;
    }
    if (message.type === 'ERROR') {
      this.handleServerError(message);
      return;
    }
    if (message.session_id !== this.sessionId) {
      this.handlers.onError?.('Realtime message session does not match the subscription.');
      this.disconnected = true;
      socket.close(1008, 'Session mismatch.');
      return;
    }
    if (message.type === 'STATE_UPDATE') {
      this.handleStateUpdate(message);
      return;
    }
    if (message.type === 'BOSS_EVENT') {
      if (!this.receivedEventIds.has(message.event_id)) {
        this.receivedEventIds.add(message.event_id);
        this.handlers.onBossEvent?.(message);
      }
      return;
    }
    this.handlers.onMarketState?.(message);
  }

  private handleStateUpdate(message: StateUpdateMessage): void {
    if (message.revision <= this.lastStateRevision) {
      this.handlers.onStaleState?.(message);
      return;
    }
    if (this.lastStateRevision > 0 && message.revision > this.lastStateRevision + 1) {
      this.handlers.onRevisionGap?.(this.lastStateRevision + 1, message.revision);
    }
    this.lastStateRevision = message.revision;
    this.handlers.onStateProjection?.(message);
    this.handlers.onStateUpdate?.(projectStateUpdate(message));
  }

  private handleServerError(message: RealtimeErrorMessage): void {
    this.handlers.onError?.(`${message.code}: ${message.message}`);
  }

  private handleClose(socket: RealtimeSocket): void {
    if (socket !== this.socket || this.disconnected) {
      return;
    }
    this.socket = null;
    const delay = Math.min(
      this.reconnectInitialDelayMs * 2 ** this.reconnectAttempt,
      this.reconnectMaximumDelayMs,
    );
    this.reconnectAttempt += 1;
    this.handlers.onConnectionState?.('RECONNECTING');
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      if (!this.disconnected) {
        this.open('RECONNECTING');
      }
    }, delay);
  }

  private sendControlMessage(message: RealtimeControlMessage): void {
    if (this.socket === null || this.disconnected) {
      return;
    }
    this.socket.send(JSON.stringify(message));
  }
}

export function createRestActionIntentSender(
  submit: (message: ReturnType<typeof createActionIntentMessage>) => Promise<unknown>,
): ActionIntentSender {
  return {
    async send(sessionId, intent): Promise<void> {
      await submit(createActionIntentMessage(sessionId, intent.type));
    },
  };
}

function parseSocketPayload(value: unknown): unknown {
  if (typeof value === 'string') {
    return JSON.parse(value) as unknown;
  }
  if (typeof value === 'object' && value !== null) {
    return value;
  }
  throw new Error('Realtime socket payload must be JSON text or an object.');
}
