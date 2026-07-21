import { afterEach, describe, expect, it, vi } from 'vitest';

import { createActionIntentMessage, parseRealtimeServerMessage } from '../realtime/contracts.ts';
import {
  createGameRealtimeClient,
  createRestActionIntentSender,
  type RealtimeSocket,
  type RealtimeSocketFactory,
} from '../realtime/client.ts';

const SESSION_ID = 'd87c0e4a-4fb9-4b50-af39-c88e680f06d1';
const EVENT_ID = 'a209acfb-9c48-41c3-a5c0-c9af67d8fd88';

class MockSocket implements RealtimeSocket {
  onopen: (() => void) | null = null;
  onmessage: ((event: { readonly data: unknown }) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: ((event: { readonly code: number; readonly reason: string }) => void) | null = null;
  readonly sent: string[] = [];

  send(data: string): void {
    this.sent.push(data);
  }

  close(code = 1000, reason = ''): void {
    this.onclose?.({ code, reason });
  }

  open(): void {
    this.onopen?.();
  }

  receive(payload: unknown): void {
    this.onmessage?.({ data: JSON.stringify(payload) });
  }

  closeFromServer(code = 1006, reason = 'network interruption'): void {
    this.onclose?.({ code, reason });
  }
}

function createSocketFactory(): { readonly factory: RealtimeSocketFactory; readonly sockets: MockSocket[] } {
  const sockets: MockSocket[] = [];
  return {
    factory: () => {
      const socket = new MockSocket();
      sockets.push(socket);
      return socket;
    },
    sockets,
  };
}

const stateUpdate = (revision: number) => ({
  type: 'STATE_UPDATE',
  session_id: SESSION_ID,
  revision,
  state: {
    player_hp: 100,
    boss_hp: 88,
    battle_state: 'ACTIVE',
    status: 'RUNNING',
  },
});

afterEach(() => {
  vi.useRealTimers();
});

describe('Realtime contracts', () => {
  it('strictly parses server state and rejects unknown fields', () => {
    expect(parseRealtimeServerMessage(stateUpdate(4))).toEqual(stateUpdate(4));
    expect(() => parseRealtimeServerMessage({ ...stateUpdate(4), invented: true })).toThrow(
      'unsupported fields',
    );
  });

  it('creates an explicit action intent envelope for the REST action sender', () => {
    expect(createActionIntentMessage(SESSION_ID, 'ASCEND')).toEqual({
      type: 'ACTION_INTENT',
      session_id: SESSION_ID,
      action_type: 'ASCEND',
    });
  });
});

describe('RealtimeGameClient', () => {
  it('connects, authenticates, subscribes, and rejects stale state revisions', () => {
    const { factory, sockets } = createSocketFactory();
    const stateRevisions: number[] = [];
    const projectionRevisions: number[] = [];
    const staleRevisions: number[] = [];
    const revisionGaps: [number, number][] = [];
    const client = createGameRealtimeClient({ realtimeBaseUrl: 'ws://game.example.test' }, factory);
    const connection = client.connect(SESSION_ID, {
      onStateUpdate: (state) => stateRevisions.push(state.revision),
      onStateProjection: (projection) => projectionRevisions.push(projection.revision),
      onStaleState: (state) => staleRevisions.push(state.revision),
      onRevisionGap: (expected, received) => revisionGaps.push([expected, received]),
    });

    expect(sockets).toHaveLength(1);
    sockets[0].open();
    expect(sockets[0].sent).toEqual(['{"type":"AUTHENTICATE"}']);

    sockets[0].receive({ type: 'AUTHENTICATED' });
    expect(sockets[0].sent).toEqual([
      '{"type":"AUTHENTICATE"}',
      `{"type":"SUBSCRIBE_SESSION","session_id":"${SESSION_ID}"}`,
    ]);

    sockets[0].receive(stateUpdate(4));
    sockets[0].receive(stateUpdate(3));
    sockets[0].receive(stateUpdate(6));

    expect(stateRevisions).toEqual([4, 6]);
    expect(projectionRevisions).toEqual([4, 6]);
    expect(staleRevisions).toEqual([3]);
    expect(revisionGaps).toEqual([[5, 6]]);
    connection.disconnect();
  });

  it('reconnects and resubscribes without inventing a state projection', () => {
    vi.useFakeTimers();
    const { factory, sockets } = createSocketFactory();
    const connection = createGameRealtimeClient(
      { realtimeBaseUrl: 'ws://game.example.test', reconnectInitialDelayMs: 50 },
      factory,
    ).connect(SESSION_ID, {});

    sockets[0].open();
    sockets[0].receive({ type: 'AUTHENTICATED' });
    sockets[0].closeFromServer();
    vi.advanceTimersByTime(50);

    expect(sockets).toHaveLength(2);
    expect(sockets[1].sent).toEqual([]);
    sockets[1].open();
    sockets[1].receive({ type: 'AUTHENTICATED' });
    expect(sockets[1].sent).toEqual([
      '{"type":"AUTHENTICATE"}',
      `{"type":"SUBSCRIBE_SESSION","session_id":"${SESSION_ID}"}`,
    ]);
    connection.disconnect();
  });

  it('forwards action intent envelopes through the REST action sender', async () => {
    const submissions: unknown[] = [];
    const sender = createRestActionIntentSender(async (message) => {
      submissions.push(message);
    });

    await sender.send(SESSION_ID, { type: 'PROTOCOL' });

    expect(submissions).toEqual([
      { type: 'ACTION_INTENT', session_id: SESSION_ID, action_type: 'PROTOCOL' },
    ]);
  });

  it('deduplicates immutable Boss events by event identity', () => {
    const { factory, sockets } = createSocketFactory();
    const received: string[] = [];
    const connection = createGameRealtimeClient({ realtimeBaseUrl: 'ws://game.example.test' }, factory).connect(
      SESSION_ID,
      { onBossEvent: (event) => received.push(event.event_id) },
    );

    sockets[0].open();
    sockets[0].receive({ type: 'AUTHENTICATED' });
    const bossEvent = {
      type: 'BOSS_EVENT',
      event_id: EVENT_ID,
      session_id: SESSION_ID,
      event_type: 'LIQUIDITY_SPIKE',
      severity: 'MEDIUM',
      tick_number: 4,
      state_revision: 5,
      timestamp: '2026-07-21T09:00:00Z',
      metadata: { boss_state: 'WARNING' },
    };
    sockets[0].receive(bossEvent);
    sockets[0].receive(bossEvent);

    expect(received).toEqual([EVENT_ID]);
    connection.disconnect();
  });
});
